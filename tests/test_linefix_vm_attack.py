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


def test_la952_family_detection_is_structural_and_both_is_ambiguous():
    from scripts.transfer.vm_attack import detect_family
    lexical_decoys = '# while _pc\n# elif _op\nTEXT = "_handlers"\n'
    assert detect_family(lexical_decoys) is None
    both = (
        "def u():\n"
        "    while _pc < n:\n"
        "        if _op == 1:\n            pass\n"
        "    _handlers = {}\n"
        "    x = _handlers.get(1)\n"
    )
    assert detect_family(both) == "both"


def test_la952_decoy_table_not_accepted_without_dispatcher_binding():
    import ast
    from scripts.transfer.vm_attack import _code_table_of
    src = (
        "def vm():\n"
        "    _code = ((99, None),)\n"
        "    while _pc < n:\n"
        "        _op = _code[_pc][0]\n"
    )
    node = ast.parse(src).body[0]
    # The only tuple is a decoy: it is never indexed by the dispatcher.
    # (Here _code IS referenced, so use a separate real assignment below.)
    assert _code_table_of(node) == [99]
    decoy_then_real = (
        "def vm():\n"
        "    _c = ((99, None),)\n"
        "    _code = ((7, None),)\n"
        "    while _pc < n:\n"
        "        _op = _code[_pc][0]\n"
    )
    node = ast.parse(decoy_then_real).body[0]
    assert _code_table_of(node) == [7]
