"""LA-723/724/726/727 regression pins: proof-coverage aggregation honesty."""
import sys

sys.path.insert(0, ".")
from scripts.proof_coverage.aggregator import (
    aggregate_proof_coverage, compute_overall_score, merge_reports,
)
from scripts.proof_coverage.coverage import ProofCoverage, ProofCoverageReport
from scripts.proof_coverage.inspector import probe_z3_availability


def test_la723_aggregation_not_mutating():
    original = {"ast_ir": ProofCoverage(stage="ast_ir", has_proof=True)}
    keys_before = set(original.keys())
    out = aggregate_proof_coverage(original)
    assert set(original.keys()) == keys_before
    assert len(out) >= len(original)


def test_la723_unvalidated_zero_credit():
    unvalidated = {"ast_ir": ProofCoverage(stage="ast_ir", has_proof=True, proof_validated=False,
                                           functions_covered=5, functions_total=5)}
    assert compute_overall_score(unvalidated) == 0.0


def test_la723_validated_scores():
    validated = {"ast_ir": ProofCoverage(stage="ast_ir", has_proof=True, proof_validated=True,
                                         functions_covered=5, functions_total=5)}
    assert compute_overall_score(validated) > 0


def test_la724_counts_never_averaged():
    r1 = ProofCoverageReport(stage_scores={"s": ProofCoverage(stage="s", has_proof=True, proof_validated=True, functions_covered=9, functions_total=10)})
    r2 = ProofCoverageReport(stage_scores={"s": ProofCoverage(stage="s", has_proof=True, proof_validated=True, functions_covered=3, functions_total=10)})
    m = merge_reports([r1, r2])
    assert m.stage_scores["s"].functions_covered in (3, 9), "best evidence, never average 6"
    assert m.stage_scores["s"].functions_covered != 6


def test_la724_type_conflict_surfaced():
    r3 = ProofCoverageReport(stage_scores={"x": ProofCoverage(stage="x", has_proof=True, proof_type="z3")})
    r4 = ProofCoverageReport(stage_scores={"x": ProofCoverage(stage="x", has_proof=True, proof_type="structural")})
    m = merge_reports([r3, r4])
    assert "conflict" in m.stage_scores["x"].evidence_basis


def test_la727_z3_probe_honest():
    src = open("scripts/proof_coverage/inspector.py").read()
    # both branches returning True must be gone
    assert "if result == z3.sat:\n            return True, None\n        return True, None" not in src
    ok, err = probe_z3_availability()
    assert isinstance(ok, bool)
