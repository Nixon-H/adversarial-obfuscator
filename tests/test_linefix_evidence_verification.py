"""LA-565 regression pins: honest verification semantics."""
import sys

sys.path.insert(0, ".")
from scripts.evidence.ledger import EvidenceLedger, generate_evidence_report


def test_la565_verification_is_integrity_only():
    ledger = EvidenceLedger()
    assert ledger.evidence_validation_executed() is False, \
        "hash-only verification must not claim execution validation"


def test_la565_report_labels_honestly():
    ledger = EvidenceLedger()
    report = generate_evidence_report(ledger)
    assert "integrity_verified_pct" in report
    assert report["evidence_validation_executed"] is False


def test_la565_positive_control_immutability_detected(tmp_path):
    ledger = EvidenceLedger()
    p = tmp_path / "ev.bin"
    p.write_bytes(b"evidence-bytes")
    ledger.register_claim("c", "f", "security", "measured")
    ledger.add_evidence("c", "test", str(p))
    res = ledger.verify_evidence("c")
    assert res and all(e.verified for e in res), "unchanged file verifies"
    p.write_bytes(b"tampered")
    res2 = ledger.verify_evidence("c")
    assert not any(e.verified for e in res2), "tampering detected"
