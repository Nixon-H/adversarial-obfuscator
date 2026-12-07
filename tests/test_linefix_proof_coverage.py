"""LA-720 regression pins: proof-coverage evidence honesty."""
import sys

sys.path.insert(0, ".")
from scripts.proof_coverage.coverage import ProofCoverage


def test_la720_no_fabricated_timestamp():
    pc = ProofCoverage(stage="x", has_proof=True)
    assert pc.last_validated == "", "unvalidated proof must not gain a timestamp"


def test_la720_validated_timestamp_honest():
    pc = ProofCoverage(stage="x", has_proof=True, proof_validated=True)
    assert pc.last_validated != ""


def test_la720_no_proof_type_upgrade():
    pc = ProofCoverage(stage="x", has_proof=True)
    assert pc.proof_type == "none", "unspecified type must not upgrade to structural"


def test_la720_coverage_still_computes():
    pc = ProofCoverage(stage="x", functions_covered=1, functions_total=2)
    assert pc.coverage_percent == 50.0
