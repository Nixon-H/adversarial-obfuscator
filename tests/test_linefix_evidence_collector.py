"""LA-559: evidence collector treated file existence as proof of claims.

Tests/benchmarks were registered with 'measured' confidence merely
because matching files exist -- nothing executed, no pass/fail inspected.
Now file-existence registration caps at honest confidence with explicit
evidence_basis, and record_execution() is the only upgrade path; real
failures refute claims.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_file_existence_not_measured(tmp_path):
    from scripts.evidence.collector import EvidenceCollector
    collector = EvidenceCollector(str(tmp_path))
    tf = tmp_path / "test_obfuscator.py"
    tf.write_text("def test_x():\n    pass\n")
    collector.collect_from_test(str(tf))
    claims = list(collector.ledger.claims.values())
    assert claims, "no claim registered"
    c = claims[0]
    assert c.confidence != "measured", \
        "file existence must never yield measured confidence"
    assert c.evidence_basis == "file_existence"


def test_execution_upgrades_honestly(tmp_path):
    from scripts.evidence.collector import EvidenceCollector
    collector = EvidenceCollector(str(tmp_path))
    tf = tmp_path / "test_obfuscator.py"
    tf.write_text("def test_x():\n    pass\n")
    collector.collect_from_test(str(tf))
    c = list(collector.ledger.claims.values())[0]
    assert collector.ledger.record_execution(c.claim, True) is True
    assert c.confidence == "measured"
    assert c.evidence_basis == "execution"


def test_failure_refutes(tmp_path):
    """A real failure must not flatter the claim."""
    from scripts.evidence.collector import EvidenceCollector
    collector = EvidenceCollector(str(tmp_path))
    tf = tmp_path / "test_obfuscator.py"
    tf.write_text("def test_x():\n    pass\n")
    collector.collect_from_test(str(tf))
    c = list(collector.ledger.claims.values())[0]
    collector.ledger.record_execution(c.claim, False)
    assert c.confidence == "refuted"
    assert c.execution_passed is False


def test_record_execution_unknown_claim_safe():
    from scripts.evidence.ledger import EvidenceLedger
    ledger = EvidenceLedger()
    assert ledger.record_execution("nonexistent claim", True) is False
