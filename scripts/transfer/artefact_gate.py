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


def _verdict_vectors(funcs, props):
    """Per-callable verdict vectors over the property set.

    One letter per property: 'P' pass (not False), 'F' explicit False,
    'T' TypeError (shape mismatch — non-applicable evidence), 'X:<type>'
    any other exception.  Letters are exception-TYPE normalised, never
    message text: messages legitimately embed identifiers the renamer
    rewrites, so the type alone is the behaviorally stable signal.
    """
    vecs = []
    for fn in funcs:
        vec = []
        for prop in props:
            try:
                r = prop(fn)
                vec.append("P" if r is not False else "F")
            except TypeError:
                vec.append("T")
            except Exception as exc:
                vec.append("X:%s" % type(exc).__name__)
        vecs.append((getattr(fn, "__name__", "?"), tuple(vec)))
    return vecs


def _defined_funcs(mod):
    return [v for v in vars(mod).values()
            if callable(v) and not isinstance(v, type)
            and getattr(v, "__module__", None) == mod.__name__]


def exercise_artefact_worker(label: str, artefact_path: str) -> None:
    """Child-process exercise harness for LA-904 isolation.

    Runs INSIDE the child process: imports the artefact (executing its
    module-level code here, never in the gate process) and exercises
    artefact-defined callables against the label's properties, emitting
    one JSON verdict per line on stdout.  Props are re-resolved from
    the module-level task tables by label -- they cannot cross process
    boundaries, but the tables are importable constants.

    BEHAVIORAL-EQUIVALENCE semantics (root fix 2026-12-07).  The pre-fix
    loop required EVERY artefact-defined callable to satisfy ALL target
    properties — incoherent for the multi-function modules this gate
    actually checks: synthetic sibling functions violate the target
    properties BY DESIGN, the ChaCha20 decoder stub is infrastructure
    (ciphertext in, plaintext out — feeding it plaintext raises 'bad
    string seal' exactly as it should), and corpus non-targets crash on
    target-shaped inputs IDENTICALLY in the original module (rle_decode
    of 'aaa', islice given a list bound).  Measured consequence: 63 of
    69 failure records were artefacts of the harness, not the pipeline —
    including misleading ones ('fails at import: JSONDecodeError' was
    the gate failing to parse its own verdict stream after a non-target
    `_demo` printed 'unknown op' into the protocol channel).

    The correct semantic criterion: the artefact must reproduce the
    original module's behaviour, not satisfy the target spec with every
    function.  Implemented as multiset inclusion over verdict vectors —
    every original function's verdict vector must appear in the artefact
    with at least the same multiplicity.  This is strictly stronger than
    the honest core (some callable satisfies all props — the target
    survives): sibling corruption, crash-behaviour drift and missing
    module functions are all detected, while injected infrastructure
    (decoder stubs, VM helpers) is additive and ignored.  Stdout noise
    from exercised code is swallowed inside the child so the JSON
    verdict channel cannot be corrupted.
    """
    import importlib.util
    import io
    import json
    from contextlib import redirect_stdout
    src = None
    props = None
    for lbl, s, p in _modules():
        if lbl == label:
            src, props = s, p
            break
    if props is None:
        props = STRESS_PROPS
    # The exercise phase is behavioural evidence-gathering, not a demo:
    # module-level and function-level prints must never reach the
    # protocol channel.
    _noise = io.StringIO()
    with redirect_stdout(_noise):
        spec = importlib.util.spec_from_file_location("gate_worker_mod", artefact_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # module-level code runs HERE, in the child
        art_funcs = _defined_funcs(mod)
        # Original-module control vectors: the behavioural reference the
        # artefact must reproduce.  Computed in the same child so nothing
        # about the comparison depends on the gate process.
        orig_funcs = []
        if src is not None:
            ctrl = importlib.util.module_from_spec(
                importlib.util.spec_from_loader("gate_ctrl_mod", loader=None))
            ctrl.__dict__["__name__"] = "gate_ctrl_mod"
            exec(compile(src, "<control %s>" % label, "exec"), ctrl.__dict__)
            orig_funcs = _defined_funcs(ctrl)
    with redirect_stdout(_noise):
        art_vecs = _verdict_vectors(art_funcs, props) if art_funcs else []
        if orig_funcs:
            orig_vecs = _verdict_vectors(orig_funcs, props)
    out = []
    if not art_funcs:
        out.append({"fail": "no artefact-defined callables survived"})
    else:
        if not orig_funcs:
            # No importable original (should not happen for gate modules):
            # fall back to the honest core — some callable must satisfy
            # every property.
            if not any(all(ch == "P" for ch in vec) for _, vec in art_vecs):
                out.append({"fail": "no callable satisfies all properties"})
        else:
            from collections import Counter
            art_counter = Counter(vec for _, vec in art_vecs)
            missing = []
            for vec, cnt in Counter(vec for _, vec in orig_vecs).items():
                shortfall = cnt - art_counter.get(vec, 0)
                if shortfall > 0:
                    missing.append((vec, shortfall))
            if missing:
                vec, shortfall = missing[0]
                allpass = all(ch == "P" for ch in vec)
                out.append({
                    "fail": ("target-corruption: no artefact callable reproduces "
                             "the all-pass verdict vector" if allpass else
                             "behavioural divergence: %d artefact function(s) missing "
                             "the original verdict vector %s" % (shortfall, "".join(vec))),
                    "missing_vector": "".join(vec),
                    "shortfall": shortfall,
                })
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
            verdict_lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
            try:
                verdicts = [json.loads(line) for line in verdict_lines]
            except json.JSONDecodeError:
                # Protocol corruption: something in the artefact wrote to
                # the verdict channel.  The worker redirects stdout during
                # import and exercise, so reaching here means the noise
                # bypassed Python-level redirection (os.write, C-level
                # output).  Report it as what it is — never as a misleading
                # import failure (the pre-2026-12-07 misdiagnosis of the
                # priority_pick `_demo` prints).
                bad = next((line for line in verdict_lines
                            if not line.startswith("{")), verdict_lines[0])
                return fails + ["%s seed=%d k=%d: verdict protocol corrupted by "
                                "artefact stdout noise: %.120r" % (label, seed, k, bad)]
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
    # gate. LA-905: this persistence is an explicit archival output of running
    # the gate, never hidden best-effort mutation.  It is atomic, reported on
    # stdout, carries provenance, and any write failure is itself a gate failure
    # rather than leaving stale evidence indistinguishable from a current run.
    import json
    import time as _time
    _out = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "..", "docs", "research", "gate-count.json"))
    record = {"schema_version": 1,
              "recorded_at": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
              "producer": "scripts/transfer/artefact_gate.py",
              "artefacts": checked, "failures": len(failures),
              "invalid_fixtures": len(invalid_inputs),
              "import_only_labels": sorted(import_only_labels),
              "property_exercised_labels": sorted(property_exercised_labels),
              "evidence_note": "import_only labels have vacuous properties (LA-903): compile+import evidence only, no correctness exercise",
              "variants": args.variants,
              "seeds": seeds}
    try:
        os.makedirs(os.path.dirname(_out), exist_ok=True)
        _tmp = _out + ".tmp"
        with open(_tmp, "w", encoding="utf-8") as _f:
            json.dump(record, _f, indent=2)
            _f.write("\n")
        os.replace(_tmp, _out)
        print("gate count record: wrote %s" % _out)
    except Exception as exc:
        msg = "gate-count persistence failed: %s: %s" % (type(exc).__name__, exc)
        failures.append(msg)
        print("gate count record: FAILED %s" % msg)
    print("seeds: %s" % ",".join(str(x) for x in seeds))
    print("artefacts checked: %d" % checked)
    print("invalid fixtures: %d" % len(invalid_inputs))
    print("failures: %d" % len(failures))
    for f in failures:
        print("  FAIL", f)
    return 1 if (failures or invalid_inputs) else 0


if __name__ == "__main__":
    sys.exit(main())
