"""Gates for the external tasks (more_itertools.recipes, MIT).

Same two gates as the internal benchmark:

  * evaluator distinguishability — exactly one candidate matches the original
    on evaluator inputs;
  * attacker singleton — exactly one candidate passes the property set.

Reports per cell rather than a single number, because a cell that fails the
evaluator gate is an invalid task and must not be pooled with the rest.

LA-989/990/993/996: every cell evaluates in a fresh subprocess -- neither the
vendored reference module nor the generated artifact executes in this
process.  The candidate universe is the controlled spec-compatible
construction shared with the attacker (artifact-defined, alias-deduped,
arity-filtered, fully accounted), and identity evidence is strengthened
finite pointwise evidence over boundary-mutated inputs, honestly labelled.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.diversity.generator import generate_variant  # noqa: E402
import scripts.transfer.external_tasks as _ext_tasks_mod  # noqa: E402
from scripts.transfer.external_tasks import TASKS, module_source  # noqa: E402
from scripts.transfer.isolated_eval import evaluate_cell  # noqa: E402


def evaluate_cell_for(name, k, seed=4242, timeout=180):
    """One external-task cell, fully isolated.  Returns the row as a dict."""
    task = TASKS[name]
    src = module_source(name)
    code = generate_variant(src, k, {"master_seed": seed})
    row = evaluate_cell({
        "artifact_source": code,
        "reference_source": src,
        "reference_target": name,
        "eval_inputs": task["eval_inputs"],
        "supplementary": True,
        "arity_controlled": True,
        "with_attack": True,
        "task_module_path": os.path.abspath(_ext_tasks_mod.__file__),
        "table_name": "TASKS",
        "task_name": name,
    }, timeout=timeout)
    attack = row.get("attack") or {}
    passing = attack.get("passing") or []
    row.update({
        "task": name,
        "k": k,
        "passing_count": len(passing),
        "singleton": len(passing) == 1,
    })
    return row


def main():
    rows = []
    for name in TASKS:
        for k in (0, 2, 4):
            rows.append(evaluate_cell_for(name, k))

    print("%-12s %-3s %-9s %-10s %-8s" % ("task", "k", "unique", "singleton", "failed"))
    for r in rows:
        if not r.get("ok"):
            print("%-12s %-3d measurement-failed: %s" %
                  (r["task"], r["k"], r.get("error", "?")[:60]))
            continue
        print("%-12s %-3d %-9s %-10s" % (r["task"], r["k"], r.get("unique"), r.get("singleton")))
    valid = sum(1 for r in rows if r.get("ok") and r.get("unique"))
    single = sum(1 for r in rows if r.get("ok") and r.get("singleton"))
    failed = sum(1 for r in rows if not r.get("ok"))
    print()
    print("cells %d  evaluator-unique %d  attacker-singleton %d  measurement-failed %d"
          % (len(rows), valid, single, failed))


if __name__ == "__main__":
    main()
