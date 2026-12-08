"""Evaluate the spec attacker with identity and scoring kept apart.

Rounds 14-15 could not attribute nine zero-hit cells because one number mixed
two different questions:

  * WHICH candidate is the target?  Only the evaluator can answer, because
    only the evaluator has the original function.
  * WHAT did the attacker conclude?  That is the property set's verdict.

Scoring the attacker by "how many candidates passed" conflates them: a
candidate can pass for the wrong reason (a sibling that agrees on the tested
inputs) or fail for the wrong reason (a property that raises).

This module answers the two separately and only then compares, inside one
subprocess-isolated cell evaluation (LA-990/LA-993: nothing -- not the
reference source, not the artifact, not a candidate probe -- executes in the
measurement process).  The candidate universe is the controlled
spec-compatible construction shared with the attacker (LA-989), and identity
evidence is strengthened finite pointwise evidence over boundary-mutated
inputs (LA-996), labelled honestly.

LA-992: cells where the evaluator itself cannot name a unique target are not
identification evidence.  Their attacker hits are reported -- visibility is
not the problem, silent pooling was -- but the headline hit rate is computed
over evaluator-unique cells only, so ambiguous cells can no longer inflate
or deflate the measured identification rate.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.diversity.generator import generate_variant  # noqa: E402
import scripts.transfer.tasks as _tasks_mod  # noqa: E402
from scripts.transfer.tasks import TASKS, validate_suite_discrimination  # noqa: E402
from scripts.transfer.isolated_eval import evaluate_cell  # noqa: E402

# Evaluator inputs: DIFFERENT from the attacker's property inputs, so a
# candidate that merely memorised the properties does not pass here.
EVAL_INPUTS = {
    "sumselected": [([1, 2, 3, 4], 1, 4), ([2], 2, 3), ([9, 9], 9, 10)],
    "countchars": [("abcabc", "b"), ("zzz", "z"), ("q", "x")],
    "clamp01": [(-0.5,), (1.5,), (0.25,)],
    "is_even": [(10,), (7,), (0,)],
    "maxlen": [(["aa", "b"],), ([],), ([""],)],
    "running_total": [([2, 3],), ([],), ([5],)],
    # (0, -1) is required: sibling s3 uses (a >= 0) where the target uses
    # (a > 0), so the two differ only when a is zero. Without a zero in the
    # evaluator inputs the task is ambiguous by construction.
    "signdiff": [(2, -3), (-2, -3), (2, 3), (0, -1)],
    "first_negative": [([1, 2, -3],), ([4, 5],), ([0, -1],)],
    # (5, 5) is required: sibling ca1 uses >= where the target uses >, so the
    # two differ only when a value equals the limit.
    "count_above": [([1, 2, 3], 1), ([], 5), ([5], 5)],
}


def evaluate(task_name, k, seed, timeout=120):
    task = TASKS[task_name]
    src = task["target"] + "\n" + "\n".join(task["siblings"])
    code = generate_variant(src, k, {"master_seed": seed})

    row = evaluate_cell({
        "artifact_source": code,
        "reference_source": task["target"],
        "reference_target": task_name,
        "eval_inputs": EVAL_INPUTS[task_name],
        "supplementary": True,
        "arity_controlled": True,
        "with_attack": True,
        "task_module_path": os.path.abspath(_tasks_mod.__file__),
        "table_name": "TASKS",
        "task_name": task_name,
    }, timeout=timeout)
    row.update({"task": task_name, "k": k, "seed": seed})
    # LA-984: the finite attacker property suite is validated against the
    # declared sibling universe.  A suite that cannot refute a declared
    # wrong sibling makes identification evidence invalid rather than
    # silently producing a tie; even when valid, finite evidence is not
    # functional-identity proof.
    suite_validation = validate_suite_discrimination(task_name)
    row["property_suite_validation"] = suite_validation
    row["suite_valid"] = bool(suite_validation.get("valid"))
    row["functional_identity_established"] = False
    row["identity_evidence_scope"] = (
        "finite pointwise evidence over the declared candidate universe; "
        "not proof of functional identity")
    if not row.get("ok"):
        # honest error evidence: the cell is neither a hit nor a miss, it is
        # measurement failure and aggregates must see it as such.
        row["measurement_failed"] = True
        return row

    truth = list(row.get("matches_full") or [])
    attack = row.get("attack") or {}
    passing = list(attack.get("passing") or [])

    # comparison -- LA-991 root fix: overlap-hit alone rewards keeping every
    # candidate (it hits whenever the target survives), measuring neither
    # unique identification nor precision.
    inter = set(passing) & set(truth)
    hit = bool(inter)
    false_positives = sorted(set(passing) - set(truth))
    precision = (len(inter) / len(passing)) if passing else 0.0
    unique_identification = len(passing) == 1 and passing[0] in truth
    exact_match = set(passing) == set(truth) and bool(truth)
    row.update({
        "n_functions": len(row.get("candidates") or []),
        "truth": len(truth),
        "passing": len(passing),
        # retained for continuity, no longer the headline metric:
        "attacker_hit": hit,
        "overlap_hit_is_identification": False,
        # LA-992: evaluator ambiguity is a property of the cell, and hits on
        # ambiguous cells are not identification evidence.
        "unique": len(truth) == 1,
        "identification_evidence_valid": len(truth) == 1 and row["suite_valid"],
        # LA-991 identification-quality metrics:
        "unique_identification": unique_identification and row["suite_valid"],
        "exact_match": exact_match,
        "precision": round(precision, 4),
        "false_positive_count": len(false_positives),
        "false_positives": false_positives,
    })
    return row


def aggregate_rows(rows):
    """Hit aggregates stratified by evaluator identity uniqueness (LA-992).

    The pre-fix pooled every cell's attacker hit into one rate while
    reporting uniqueness only as a side statistic.  A hit on a cell where
    the evaluator itself cannot name one target is not identification
    evidence, so the headline rate is scoped to evaluator-unique cells and
    the ambiguous-cell rate is reported separately for visibility.
    """
    valid_rows = [r for r in rows if not r.get("measurement_failed")]
    failed = [r for r in rows if r.get("measurement_failed")]
    unique_rows = [r for r in valid_rows if r.get("unique")]
    ambiguous = [r for r in valid_rows if not r.get("unique")]
    hits_unique = sum(1 for r in unique_rows if r.get("attacker_hit"))
    hits_ambiguous = sum(1 for r in ambiguous if r.get("attacker_hit"))
    return {
        "cells": len(rows),
        "measurement_failed_cells": len(failed),
        "evaluator_unique_cells": len(unique_rows),
        "ambiguous_cells": len(ambiguous),
        "hits_unique_cells": hits_unique,
        "hit_rate_unique_cells": (hits_unique / len(unique_rows)) if unique_rows else None,
        "hit_rate_scope": "unique_cells_only",
        "hits_ambiguous_cells": hits_ambiguous,
        "hit_rate_ambiguous_cells": (hits_ambiguous / len(ambiguous)) if ambiguous else None,
        "unique_identifications": sum(1 for r in unique_rows if r.get("unique_identification")),
        "ambiguous_cell_hits_are_identification_evidence": False,
    }


def main():
    rows = []
    for name in TASKS:
        for k, seed in ((0, 5501), (2, 5503), (4, 5505)):
            rows.append(evaluate(name, k, seed))
    print(json.dumps(rows, indent=1, default=repr))
    agg = aggregate_rows(rows)
    print("\ncells: %d   evaluator-unique identity: %d   ambiguous: %d   measurement-failed: %d"
          % (agg["cells"], agg["evaluator_unique_cells"], agg["ambiguous_cells"],
             agg["measurement_failed_cells"]))
    print("attacker hit rate over evaluator-unique cells: %s (%d/%d)"
          % (agg["hit_rate_unique_cells"], agg["hits_unique_cells"], agg["evaluator_unique_cells"]))
    print("attacker hit rate over ambiguous cells (NOT identification evidence): %s (%d/%d)"
          % (agg["hit_rate_ambiguous_cells"], agg["hits_ambiguous_cells"], agg["ambiguous_cells"]))


if __name__ == "__main__":
    main()
