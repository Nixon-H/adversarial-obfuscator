"""LA-728/LA-729: proof-coverage scanner honesty.

LA-728: source length over 100 characters marked a checker substantive,
then the scanner forced has_proof/proof_validated True and fabricated
functions_covered=total.  LA-729: scan_pipeline discarded args/ir_module
and presented static inventory as pipeline coverage.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_length_heuristic():
    src = open(ROOT + "/scripts/proof_coverage/inspector.py", encoding="utf-8").read()
    assert "len(spec.strip()) > 100" not in src, \
        "source length is not proof substance -- that was LA-728"
    assert "proof_signals" in src


def test_no_forced_validation():
    src = open(ROOT + "/scripts/proof_coverage/scanner.py", encoding="utf-8").read()
    assert "if pres_ok and not pc.proof_validated:" not in src, \
        "presence must never force validation -- that was LA-728"


def test_scan_labels_inventory_basis():
    from scripts.proof_coverage.scanner import ProofCoverageScanner
    s = ProofCoverageScanner()
    r = s.scan_pipeline(args=None, ir_module=None)
    assert all(getattr(pc, "evidence_basis", "") ==
               "static_inventory_not_pipeline_execution" for pc in r.values()), \
        "static inventory must never read as pipeline execution evidence"


def test_scan_completes_all_stages():
    """Positive control: the scan still covers every stage."""
    from scripts.proof_coverage.scanner import ProofCoverageScanner
    s = ProofCoverageScanner()
    r = s.scan_pipeline()
    assert len(r) == 7
