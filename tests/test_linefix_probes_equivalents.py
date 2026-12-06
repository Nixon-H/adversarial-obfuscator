"""LA-1105/1106: probe slot honesty and equivalent-output verification."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_slot_zero_substitution_gone():
    src = open(ROOT + "/pydeobsbench/dynamic_probes.py", encoding="utf-8").read()
    assert "slot_values.get(n, 0)" not in src, \
        "zero-substitution evaluated a different expression (LA-1105)"
    assert "missing" in src


def test_missing_slots_fail_honestly():
    from pydeobsbench.dynamic_probes import probe_z3_mba
    r = probe_z3_mba("__nx_mba_0 + 1", {"other_slot": 5})
    assert r.get("is_literal") is False
    assert "missing" in (r.get("reason") or "")


def test_equivalents_verified_against_expected():
    from pydeobsbench import equivalents as E
    src = open(ROOT + "/pydeobsbench/equivalents.py", encoding="utf-8").read()
    assert "EXPECTED_OUTPUT.get(name)" in src, \
        "verification must compare measured target outputs (LA-1106)"
    targets = {n: {"source": ""} for n in ["tiny", "inventory"]}
    problems = E.verify_equivalents(targets)
    assert not any("does not reproduce" in p for p in problems), \
        "positive control: real equivalents reproduce expected outputs"


def test_positive_control_mismatch_caught():
    from pydeobsbench import equivalents as E
    orig = E.EXPECTED_OUTPUT["tiny"]
    E.EXPECTED_OUTPUT["tiny"] = "WRONG"
    try:
        problems = E.verify_equivalents({"tiny": {"source": ""}})
    finally:
        E.EXPECTED_OUTPUT["tiny"] = orig
    assert any("does not reproduce" in p for p in problems)
