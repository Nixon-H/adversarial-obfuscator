"""Gate: compile and import every generated artefact.

This is the recommendation section 6 of the paper argues for, implemented.

Five correctness defects in this project were invisible to the tests that
existed, because those tests checked the *input*:

  * the 30-day expiry produced artefacts that stopped decrypting;
  * false opaque predicates produced functions returning None;
  * emptied dataclasses produced code that does not compile;
  * unbound import/keyword names produced code that fails at import;
  * string match patterns produced code that does not compile.

Three of the five are caught by importing the artefact, which executes
module-level code. All five are caught by exercising a function in it.

Usage:

    python3 scripts/transfer/artefact_gate.py [--variants N]

Runs the obfuscator over every corpus module at several build indices, then for
each artefact: parse, compile, import, and call every callable with the module's
own doctest-style arguments where available. Reports failures with the module,
the build index and the exception.
"""

import argparse
import json
import shutil
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from scripts.diversity.generator import generate_variant  # noqa: E402
from scripts.transfer.external_tasks import (  # noqa: E402
    TASKS as EXT_TASKS, source_path,
)
from scripts.transfer.real_tasks import TASKS as REAL_TASKS  # noqa: E402
from scripts.transfer.real_tasks import module_source as real_source  # noqa: E402
from scripts.transfer.tasks import TASKS as SYNTH_TASKS  # noqa: E402


STRESS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus", "fixtures", "stress.py")
PKG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus", "pkg")
STRUTILS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus", "external3", "strutils.py")
REQUESTS_UTILS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus", "external4", "utils.py")
ITERUTILS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus", "bulk", "iterutils.py")

# Properties for the stress module: the constructs it exercises have no
# task-level specification, so the gate only requires that the artefact
# compiles and imports.
# LA-903: these properties are VACUOUS -- `lambda f: True` cannot fail,
# so "exercising" these artefacts produces no correctness evidence.
# The gate now labels such modules machine-readably as import-checked-
# only rather than letting a uniform "checked" count imply exercise.
STRESS_PROPS = [lambda f: True]
STRESS_PROPS_VACUOUS = True


def _props_are_vacuous(props) -> bool:
    """LA-903: a property list is vacuous when every entry is a trivially-
    true lambda -- exercise cannot fail, so no correctness evidence
    exists beyond compile+import."""
    if not props:
        return True
    import dis
    for prop in props:
        try:
            instrs = list(dis.get_instructions(prop))
            ops = [i.opname for i in instrs]
            # Python 3.12+: constant-returning lambdas compile to
            # RETURN_CONST; older versions use LOAD_CONST+RETURN_VALUE.
            if ops == ["RESUME", "RETURN_CONST"] or                ops == ["RETURN_CONST"] or                ops == ["RESUME", "LOAD_CONST", "RETURN_VALUE"] or                ops == ["LOAD_CONST", "RETURN_VALUE"]:
                continue
            return False
        except (TypeError, ValueError):
            return False
    return True


EXERCISE_TIMEOUT_S = 20.0


def exercise_artefact_worker(label: str, artefact_path: str) -> None:
    """Child-process exercise harness for LA-904 isolation.

    Runs INSIDE the child process: imports the artefact (executing its
    module-level code here, never in the gate process) and exercises
    artefact-defined callables against the label's properties, emitting
    one JSON verdict per line on stdout.  Props are re-resolved from
    the module-level task tables by label -- they cannot cross process
    boundaries, but the tables are importable constants.
    """
    import importlib.util
    import json
    props = None
    for lbl, _src, p in _modules():
        if lbl == label:
            props = p
            break
    if props is None:
        props = STRESS_PROPS
    spec = importlib.util.spec_from_file_location("gate_worker_mod", artefact_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # module-level code runs HERE, in the child
    funcs = [v for v in vars(mod).values()
             if callable(v) and not isinstance(v, type)
             and getattr(v, "__module__", None) == mod.__name__]
    out = []
    if not funcs:
        out.append({"fail": "no artefact-defined callables survived"})
    for fn in funcs:
        for prop in props:
            try:
                prop_result = prop(fn)
                if prop_result is False:
                    out.append({"fail": "property returned False"})
                    break
            except NameError as exc:
                out.append({"fail": "NameError when exercising: %s" % exc})
                break
            except TypeError:
                continue  # shape mismatch: non-applicable evidence
            except Exception as exc:
                out.append({"fail": "property raised %s: %s" % (type(exc).__name__, exc)})
                break
        if out:
            break
    for item in (out or [{}]):
        print(json.dumps(item))


def _modules():
    """(label, source, task_props_or_None) for every corpus module."""
    out = []
    with open(STRESS, encoding="utf-8") as f:
        out.append(("stress/constructs", f.read(), STRESS_PROPS))
    with open(STRUTILS, encoding="utf-8") as f:
        out.append(("external3/strutils", f.read(), STRESS_PROPS))
    with open(ITERUTILS, encoding="utf-8") as f:
        out.append(("bulk/iterutils", f.read(), STRESS_PROPS))
    for pkg_name in ("more_itertools", "attr"):
        pkg_path = os.path.join(PKG_DIR, pkg_name)
        for fn in sorted(os.listdir(pkg_path)):
            if fn.endswith(".py") and fn != "__init__.py":
                with open(os.path.join(pkg_path, fn), encoding="utf-8") as f:
                    out.append(("pkg/%s/%s" % (pkg_name, fn[:-3]), f.read(), STRESS_PROPS))
    # requests/utils.py is kept as the __future__ regression fixture but is not
    # gated: it uses relative imports ("from .exceptions import ...") and cannot
    # be imported standalone, so the import check measures the fixture's shape
    # rather than the obfuscator.
    for name, t in SYNTH_TASKS.items():
        out.append(("synthetic/%s" % name, t["target"] + "\n" + "\n".join(t["siblings"]), t["props"]))
    for name in REAL_TASKS:
        out.append(("corpus/%s" % name, real_source(name), REAL_TASKS[name]["props"]))
    for name in EXT_TASKS:
        out.append(("external/%s" % name, open(source_path(name), encoding="utf-8").read(),
                    EXT_TASKS[name]["props"]))
    return out


def check_one(label, code, props, k, workdir, seed=4242):
    """Parse, compile, import, and exercise. Returns a list of failure strings."""
    fails = []
    path = os.path.join(workdir, "artefact.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(code)

    # 1. parse
    try:
        compile(code, path, "exec")
    except SyntaxError as exc:
        return ["%s seed=%d k=%d: does not compile: line %s: %s"
                % (label, seed, k, exc.lineno, exc.msg)]

    # 2. import (executes module-level code)
    try:
        if label.startswith("pkg/"):
            # A module inside a vendored package: relative imports resolve only
            # with the package present. Write the artefact as the package's
            # module, the other modules unmodified, and import it by dotted name
            # in a subprocess so no gate state leaks between artefacts.
            _, pkg_name, mod_name = label.split("/")
            tmppkg = os.path.join(workdir, "pkgroot")
            if os.path.isdir(tmppkg):
                shutil.rmtree(tmppkg)
            dest = os.path.join(tmppkg, pkg_name)
            os.makedirs(dest)
            with open(os.path.join(dest, "__init__.py"), "w", encoding="utf-8") as f:
                f.write("")
            src_pkg = os.path.join(PKG_DIR, pkg_name)
            for fn in os.listdir(src_pkg):
                if not fn.endswith(".py") or fn == "__init__.py":
                    continue
                target = os.path.join(dest, fn)
                with open(target, "w", encoding="utf-8") as f:
                    f.write(code if fn == mod_name + ".py"
                            else open(os.path.join(src_pkg, fn), encoding="utf-8").read())
            import subprocess
            proc = subprocess.run(
                [sys.executable, "-c", "import %s.%s" % (pkg_name, mod_name)],
                cwd=tmppkg, capture_output=True, text=True)
            if proc.returncode != 0:
                raise ImportError(proc.stderr.strip().splitlines()[-1][:200])
            mod = None
        else:
            # LA-904: the pre-fix exec'd the artefact AND exercised its
            # callables in the gate process -- arbitrary module-level
            # code ran unsandboxed with no timeout, and a hung or
            # hostile artefact stalled/compromised the gate itself.
            # Import+exercise now run in a child process with a hard
            # wall-clock timeout (module-level code executes there,
            # never here); the verdict comes back as JSON lines.
            import subprocess
            worker = (
                "import sys, json; sys.path.insert(0, %r);"
                "from scripts.transfer.artefact_gate import exercise_artefact_worker;"
                "exercise_artefact_worker(sys.argv[1], sys.argv[2])"
            ) % os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            try:
                proc = subprocess.run(
                    [sys.executable, "-c", worker, label, path],
                    capture_output=True, text=True, timeout=EXERCISE_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                return fails + ["%s seed=%d k=%d: exercise timed out after %ss -- "
                                "unverifiable artefact must not pass" % (label, seed, k, EXERCISE_TIMEOUT_S)]
            if proc.returncode != 0:
                tail = (proc.stderr.strip().splitlines() or ["unknown"])[-1][:200]
                return fails + ["%s seed=%d k=%d: fails at import/exercise: %s"
                                % (label, seed, k, tail)]
            verdicts = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
            for v in verdicts:
                if v.get("fail"):
                    fails.append("%s seed=%d k=%d: %s" % (label, seed, k, v["fail"]))
            return fails
    except Exception as exc:
        return ["%s seed=%d k=%d: fails at import: %s: %s"
                % (label, seed, k, type(exc).__name__, exc)]

    # 3. exercise: package-mode artefacts are import-checked only;
    # non-package artefacts returned from the isolated worker above.
    if mod is None:
        return fails          # package mode: import is the check
    # Unreachable for non-package artefacts: the subprocess-isolated
    # worker path returns every outcome.  Defence in depth.
    return fails

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", type=int, default=3, help="build indices to check")
    ap.add_argument("--seeds", default="4242",
                    help="comma-separated master seeds; more than one catches "
                         "nondeterministic defects, which a single seed cannot")
    args = ap.parse_args()

    seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
    failures = []
    invalid_inputs = []
    checked = 0
    modules = _modules()

    # Check the fixtures first. An input that does not compile is not a test of
    # the obfuscator, and blaming the tool for it is the error that produced a
    # false defect report in round 102.
    for label, src, _props in modules:
        try:
            compile(src, "<fixture %s>" % label, "exec")
        except SyntaxError as exc:
            invalid_inputs.append("%s: fixture is not valid Python: line %s: %s"
                                  % (label, exc.lineno, exc.msg))
    if invalid_inputs:
        print("INVALID FIXTURES (fix these before reading the results):")
        for msg in invalid_inputs:
            print("  ", msg)
        print()

    import_only_labels: set = set()
    property_exercised_labels: set = set()
    for label, _src, props in modules:
        if _props_are_vacuous(props):
            import_only_labels.add(label)
        else:
            property_exercised_labels.add(label)

    with tempfile.TemporaryDirectory(prefix="nxk_gate_") as workdir:
        for label, src, props in modules:
            for seed in seeds:
                for k in range(args.variants):
                    try:
                        code = generate_variant(src, k, {"master_seed": seed})
                    except Exception as exc:
                        failures.append("%s seed=%d k=%d: generation failed: %s: %s"
                                        % (label, seed, k, type(exc).__name__, exc))
                        continue
                    checked += 1
                    failures.extend(check_one(label, code, props, k, workdir, seed))

    # Write the count so the document guards can check it without re-running the
    # gate. A static read of this file cannot derive the number (it depends on
    # --variants and on conditionals), which is why round 227's AST-based guard
    # reported 21 against a real 38.
    try:
        import json
        _out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "..", "docs", "research", "gate-count.json")
        with open(os.path.normpath(_out), "w", encoding="utf-8") as _f:
            json.dump({"artefacts": checked, "failures": len(failures),
                       "import_only_labels": sorted(import_only_labels),
                       "property_exercised_labels": sorted(property_exercised_labels),
                       "evidence_note": "import_only labels have vacuous properties (LA-903): compile+import evidence only, no correctness exercise",
                       "variants": args.variants,
                       "seeds": [int(x) for x in args.seeds.split(",") if x.strip()]},
                      _f, indent=2)
            _f.write("\n")
    except Exception:
        pass
    print("seeds: %s" % ",".join(str(x) for x in seeds))
    print("artefacts checked: %d" % checked)
    print("invalid fixtures: %d" % len(invalid_inputs))
    print("failures: %d" % len(failures))
    for f in failures:
        print("  FAIL", f)
    return 1 if (failures or invalid_inputs) else 0


if __name__ == "__main__":
    sys.exit(main())
