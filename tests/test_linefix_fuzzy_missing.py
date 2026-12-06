"""LA-316 regression pins: missing keys in fuzzy replay comparison are
total mismatches — they must not dilute into the average."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

COMP = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "attack_replay", "comparator.py")


def test_missing_key_logic():
    src = open(COMP).read()
    assert "missing_key = True" in src
    assert "(not missing_key)" in src
    assert "(not missing)" in src  # _compare_values dict branch


def test_audit_case_behavioral():
    from scripts.attack_replay.comparator import compare_results
    orig = {f"k{i}": 1.0 for i in range(19)}
    orig["critical"] = 1.0
    replayed = {f"k{i}": 1.0 for i in range(19)}
    match, sim, _ = compare_results(orig, replayed, tolerance=0.1)
    assert match is False  # despite sim 0.95


def test_positive_controls():
    from scripts.attack_replay.comparator import compare_results
    orig = {"a": 1.0, "b": 2.0}
    m, _, _ = compare_results(orig, dict(orig), tolerance=0.1)
    assert m is True
    rep = dict(orig)
    rep["a"] = 1.05
    m2, _, _ = compare_results(orig, rep, tolerance=0.1)
    assert m2 is True  # fuzz tolerance preserved for present keys
