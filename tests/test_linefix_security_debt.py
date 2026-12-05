"""LA-304: security-debt report was hard-coded rather than measured.

_scan_unprotected_functions recorded the same four CRITICAL items on
every run regardless of payload; _scan_weak_protections and
_scan_missing_coverage hard-coded three findings each.  The fabricated
scans now honestly record nothing they cannot measure; config/exposure
scanners genuinely read args and are untouched.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_fabricated_content_gone():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_security_debt.py"), encoding="utf-8").read()
    for fabrication in ("validate_license", "generate_key",
                        "CFG flattening uses minimal depth",
                        "Opaque predicates trivially solvable",
                        "Branch entanglement not tested on ARM",
                        "TEE path lacks negative tests"):
        assert fabrication not in src, \
            "fabricated finding survived: %s" % fabrication


def test_no_fabricated_criticals(tmp_path):
    import importlib
    mod = importlib.import_module("scripts.stages.stage_security_debt")
    mod.BUILD_DIR = str(tmp_path)
    payload = tmp_path / "p.py"
    payload.write_text("def alpha():\n    return 1\n")
    args = argparse.Namespace(
        security_debt=True, payload=str(payload), rolling_keys=True,
        prove_vm=True, plaintext_exposure=True, semantic_leakage=True)
    rep = mod.stage_security_debt(args)
    assert rep["critical_count"] == 0, \
        "zero-input run must produce zero critical findings"


def test_config_measurement_still_live(tmp_path):
    """No feature removal: config weaknesses genuinely measured."""
    import importlib
    mod = importlib.import_module("scripts.stages.stage_security_debt")
    mod.BUILD_DIR = str(tmp_path)
    payload = tmp_path / "p.py"
    payload.write_text("x = 1\n")
    args = argparse.Namespace(
        security_debt=True, payload=str(payload), rolling_keys=False,
        prove_vm=False, plaintext_exposure=False, semantic_leakage=False)
    rep = mod.stage_security_debt(args)
    assert rep["total_items"] > 1, \
        "genuine config measurement must still produce findings"
