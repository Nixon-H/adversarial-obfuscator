"""LA-963: constant-split denominator honesty.

The denominator gate compared each profile object to itself -- 1.0 by
construction, validating nothing.  And builds whose extraction returned
not-ok silently vanished rather than surfacing as exclusions.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_extraction_failures_surfaced_not_dropped():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert "extraction_failed.append" in src, \
        "silently dropping extraction failures was LA-963"
    assert '"extraction_failures": extraction_failed' in src


def test_circular_gate_relabeled():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert "self_score_definitional" in src, \
        "the self-comparison is definitional, not validation"
    assert "extraction_coverage" in src


def test_positive_control_failures_carry_reasons():
    src = open(ROOT + "/scripts/transfer/run_const_split.py", encoding="utf-8").read()
    assert '"reason": "extraction_not_ok:' in src or "extraction_not_ok: %s" in src, \
        "exclusions must carry the extraction failure reason"
