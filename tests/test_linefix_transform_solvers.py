"""LA-1115: slot verdicts are measured, never hard-coded or z3-fabricated."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _probe(exprs):
    from pydeobsbench.transform_solvers import probe_mba
    return probe_mba(exprs, 41, simplifier=lambda e: (None, 0.001))


def test_no_fabricated_z3_claim():
    src = open(ROOT + "/pydeobsbench/transform_solvers.py", encoding="utf-8").read()
    assert "z3 confirms" not in src, "z3 never ran -- the claim was fabrication (LA-1115)"


def test_variance_genuinely_measured():
    r = _probe(["__nx_mba_0 + __nx_mba_1 - 1"])
    assert r["verdict"].startswith("measured:"), \
        "verdicts must come from measurement, not hard-coding"
    assert "differently" in r["verdict"]


def test_fake_slot_protection_detected():
    r = _probe(["__nx_mba_0 - __nx_mba_0 + 5"])
    assert "IDENTICALLY" in r["verdict"] or "do not actually protect" in r["verdict"], \
        "slots that cancel out must not be credited as protection"


def test_positive_control_probe_shape():
    r = _probe(["__nx_mba_0 + 1"])
    assert r["measured"] is True and r["probe"] == "mba"
