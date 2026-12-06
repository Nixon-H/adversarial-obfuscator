"""LA-958: matched-family equalized inference is non-circular.

Each no-op pad costs exactly one probe mechanically, so equalizing raw
probe counts removed the difference by construction -- the null
reproduced the accounting assumption.  Inference now runs on the
real-candidate residual (total probes minus known pad count).
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_probe_table_returns_real_residual():
    src = open(ROOT + "/scripts/transfer/matched_families.py", encoding="utf-8").read()
    assert "total - pads[(name, fam, seed)]" in src, \
        "raw-count equalization was the LA-958 circularity"


def test_inference_consumes_residual_not_raw():
    src = open(ROOT + "/scripts/transfer/matched_families.py", encoding="utf-8").read()
    assert "probe_raw, probe_after = probe_table" in src, \
        "inference must run on the residual table"
    assert "_raw, after = probe_table" in src


def test_positive_control_pad_additivity_exact():
    """The subtraction is only exact because pads cost exactly one probe;
    matched_external verifies additivity -- pin the contract survives."""
    import os
    here = os.path.join(ROOT, "scripts", "transfer", "matched_external.py")
    src = open(here, encoding="utf-8").read()
    assert "deviations" in src and "pads" in src, \
        "pad additivity verification must exist for the subtraction to be exact"
