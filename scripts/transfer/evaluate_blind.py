"""Gates for the blind (docstring-derived) tasks.

Same two gates as the internal benchmark and the external tasks:

  * evaluator distinguishability -- exactly one candidate in the obfuscated
    module matches the original's return values on the evaluator inputs;
  * attacker singleton -- exactly one candidate in the obfuscated module
    passes the property set.

Reported per task and per build index rather than pooled, for the same reason
as `evaluate_external.py`: a cell that fails the evaluator gate is an invalid
task and must not be averaged in with the rest.

The candidate collector is copied from `evaluate_external.py` deliberately.
Classes are excluded (an exception class is callable and constructs, so every
exception class otherwise counts as a "matching candidate"), and
underscore-prefixed names are excluded (a private alias of the target matches
the evaluator inputs exactly and is not API a caller could pick).
"""

import importlib.util
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.diversity.generator import generate_variant  # noqa: E402
from scripts.transfer.accumulating_attack import AccumulatingAttack  # noqa: E402
from scripts.transfer.accumulating_attack import apply_isolated  # noqa: E402
import scripts.transfer.blind_tasks as _blind_tasks_mod  # noqa: E402
from scripts.transfer.blind_tasks import TASKS, functions, module_source, source_path  # noqa: E402


def _candidates(code, seed):
    # LA-974 sibling defect: mkdtemp leaked per candidate enumeration;
    # context-managed cleanup now.  The module object survives in memory
    # after the file is gone -- only the load needs the path.
    with tempfile.TemporaryDirectory(prefix="nxk_blind_") as td:
        path = os.path.join(td, "b.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        spec = importlib.util.spec_from_file_location("blind_%d" % seed, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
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


def _matches(fn, inputs, truth):
    for args, want in zip(inputs, truth):
        try:
            if fn(*args) != want:
                return False
        except Exception:
            return False
    return True


def main():
    rows = []
    for name, task in TASKS.items():
        src = module_source(name)
        path = source_path(name)
        ref = functions(src, path)
        truth = [ref[name](*args) for args in task["eval_inputs"]]
        for k in (0, 2, 4):
            code = generate_variant(src, k, {"master_seed": 4242})
            fns = _candidates(code, k)
            matches = sum(1 for fn in fns.values()
                          if _matches(fn, task["eval_inputs"], truth))
            # LA-974 sibling defect: guaranteed cleanup, no leak
            with tempfile.TemporaryDirectory(prefix="nxk_blind_") as td:
                opath = os.path.join(td, "b.py")
                with open(opath, "w", encoding="utf-8") as f:
                    f.write(code)
                # LA-974: artefact executes in the isolated child, not here
                result = apply_isolated(AccumulatingAttack(), opath,
                                        _blind_tasks_mod.__file__, "TASKS", name)
            rows.append({
                "task": name,
                "module": os.path.basename(path),
                "k": k,
                "candidates": len(fns),
                "matches": matches,
                "passing": len(result["passing"]),
                "unique": matches == 1,
                "singleton": len(result["passing"]) == 1,
            })

    valid = sum(1 for r in rows if r["unique"])
    single = sum(1 for r in rows if r["singleton"])
    print("%-13s %-15s %-2s %-5s %-8s %-4s %-8s" %
          ("task", "module", "k", "cand", "matches", "pass", "unique"))
    for r in rows:
        print("%-13s %-15s %-2d %-5d %-8d %-4d %-8s" %
              (r["task"], r["module"], r["k"], r["candidates"],
               r["matches"], r["passing"], r["unique"]))
    print()
    print("cells %d  evaluator-unique %d  attacker-singleton %d" %
          (len(rows), valid, single))
    print()
    per_task = {}
    for r in rows:
        per_task.setdefault(r["task"], []).append(r)
    for task, rs in per_task.items():
        print("%-13s evaluator-unique %d/%d  attacker-singleton %d/%d" %
              (task, sum(r["unique"] for r in rs), len(rs),
               sum(r["singleton"] for r in rs), len(rs)))
    return rows


if __name__ == "__main__":
    main()
