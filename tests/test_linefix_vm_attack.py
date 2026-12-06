"""LA-948/949: VM decode alignment honesty.

LA-948: alignment compared parser-extracted true-op sequences -- the
ground truth the attacker is trying to recover -- and ambiguous/unmatched
functions were omitted rather than penalized.  Alignment now uses only
artifact-observable names (verified stable across seeds), and missed
functions count as misses in the denominator.
LA-949: zip truncation hid table-length mismatches; positions now count
to the longer sequence with missing entries as misses.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_alignment_uses_artifact_observable_names():
    src = open(ROOT + "/scripts/transfer/vm_attack.py", encoding="utf-8").read()
    assert 'if jname in ext_i["functions"]' in src, \
        "true-op alignment was evaluator-only knowledge (LA-948)"


def test_unmatched_functions_penalized_not_omitted():
    src = open(ROOT + "/scripts/transfer/vm_attack.py", encoding="utf-8").read()
    assert "for jname in missed:" in src and "total += len(ext_j" in src, \
        "omitting unmatched functions from the denominator was LA-948"


def test_length_mismatch_positions_count_as_misses():
    src = open(ROOT + "/scripts/transfer/vm_attack.py", encoding="utf-8").read()
    assert "range(max(len(nums), len(tops)))" in src, \
        "zip truncation hiding extra instructions was LA-949"


def test_positive_control_self_score_perfect():
    """Committed builds must self-decode perfectly under honest alignment."""
    import glob
    import os
    from scripts.transfer import vm_attack as V
    base = os.path.join(ROOT, "docs", "research", "h0h5-results", "calc")
    files = sorted(glob.glob(os.path.join(base, "h[345]_*.py")))
    if not files:
        return  # corpus absent in minimal checkouts
    s, _, _, reason = V.self_score(open(files[0]).read())
    assert s == 1.0, f"self-decode must round-trip: {reason}"
