"""Gates for the external tasks (more_itertools.recipes, MIT).

Same two gates as the internal benchmark:

  * evaluator distinguishability — exactly one candidate matches the original
    on evaluator inputs;
  * attacker singleton — exactly one candidate passes the property set.

Reports per cell rather than a single number, because a cell that fails the
evaluator gate is an invalid task and must not be pooled with the rest.
"""

import importlib.util
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.diversity.generator import generate_variant  # noqa: E402
from scripts.transfer.accumulating_attack import AccumulatingAttack  # noqa: E402
from scripts.transfer.accumulating_attack import apply_isolated  # noqa: E402
import scripts.transfer.external_tasks as _ext_tasks_mod  # noqa: E402
from scripts.transfer.external_tasks import TASKS, functions, module_source, source_path  # noqa: E402


def _candidates(code, seed):
    with tempfile.TemporaryDirectory(prefix="nxk_ext_") as td:
        path = os.path.join(td, "b.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        spec = importlib.util.spec_from_file_location("ext_%d" % seed, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    # Exclude CLASSES. `IndexError([1, 2], [3, 4])` constructs successfully and
    # returns an exception instance, which compared equal to nothing but also did
    # not raise -- so every exception class in an obfuscated module counted as a
    # candidate that "matched" the target's evaluator inputs, and the uniqueness
    # gate reported false duplicates. A function is what the task asks for.
    # LA-994: align with the attacker's universe -- every FunctionType
    # binding counts regardless of underscore renaming.  Aliases of one
    # implementation dedup to a single candidate keyed by the PUBLIC name
    # when one exists (alphabetical order would otherwise keep the
    # underscore alias and drop the public one).
    import types as _t
    by_impl = {}
    for n in dir(mod):
        v = getattr(mod, n)
        if isinstance(v, _t.FunctionType) and not n.startswith("__"):
            by_impl.setdefault(id(v.__code__), []).append((n, v))
    out = {}
    for bindings in by_impl.values():
        names = sorted(n for n, _ in bindings)
        canon = next((n for n in names if not n.startswith("_")), names[0])
        out[canon] = dict(bindings)[canon]
    return out


def main():
    ref = None
    rows = []
    for name, task in TASKS.items():
        src = module_source(name)
        path = source_path(name)
        ref = functions(src, path)
        truth = [ref[name](*args) for args in task["eval_inputs"]]
        for k in (0, 2, 4):
            code = generate_variant(src, k, {"master_seed": 4242})
            fns = _candidates(code, k)
            matches = 0
            for fn in fns.values():
                ok = True
                for args, want in zip(task["eval_inputs"], truth):
                    try:
                        if fn(*args) != want:
                            ok = False
                            break
                    except Exception:
                        ok = False
                        break
                if ok:
                    matches += 1
            with tempfile.TemporaryDirectory(prefix="nxk_ext_") as td:
                path = os.path.join(td, "b.py")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(code)
                # LA-974: artefact executes in the isolated child, not here
                passing = len(apply_isolated(
                    AccumulatingAttack(), path,
                    _ext_tasks_mod.__file__, "TASKS", name)["passing"])
            rows.append({"task": name, "k": k, "unique": matches == 1,
                         "singleton": passing == 1})

    valid = sum(1 for r in rows if r["unique"])
    single = sum(1 for r in rows if r["singleton"])
    print("%-12s %-3s %-9s %-10s" % ("task", "k", "unique", "singleton"))
    for r in rows:
        print("%-12s %-3d %-9s %-10s" % (r["task"], r["k"], r["unique"], r["singleton"]))
    print()
    print("cells %d  evaluator-unique %d  attacker-singleton %d" % (len(rows), valid, single))


if __name__ == "__main__":
    main()
