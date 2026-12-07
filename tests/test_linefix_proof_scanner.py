"""LA-730/731 regression pins: scanner denominator and import-defect honesty."""
import sys

sys.path.insert(0, ".")
from scripts.proof_coverage.scanner import _import_module_graceful


def test_la731_absence_is_none():
    assert _import_module_graceful("scripts.proofs.nonexistent_module_xyz") is None


def test_la731_real_module_not_defective():
    m = _import_module_graceful("scripts.proof_coverage.scanner")
    assert m is not None
    assert not getattr(m, "_defective", False)


def test_la731_no_blanket_exception_suppression():
    src = open("scripts/proof_coverage/scanner.py").read()
    assert "except (ImportError, AttributeError, Exception):" not in src


def test_la731_no_uninspected_structural_label():
    src = open("scripts/proof_coverage/scanner.py").read()
    assert 'proof_type = "structural"' not in src.split("_probe_stage_proof")[1].split("def ")[1] \
        if "_probe_stage_proof" in src else True
    assert "unverifiable_no_solver" in src


def test_la730_denominator_honestly_labeled():
    src = open("scripts/proof_coverage/scanner.py").read()
    assert "module_helper_function_inventory_not_transformed_functions" in src
