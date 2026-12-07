"""LA-570/571 regression pins: claim detection and scoring honesty."""
import os
import sys
import tempfile

sys.path.insert(0, ".")
from scripts.evidence_completeness.scorer import ClaimEvidence, EvidenceCompletenessScorer


def _scan(text):
    s = EvidenceCompletenessScorer.__new__(EvidenceCompletenessScorer)
    with tempfile.TemporaryDirectory() as td:
        fp = os.path.join(td, "x.py")
        open(fp, "w").write(text)
        return [m[1] for m in s._scan_file_for_claims(fp)]


def test_la570_positive_claim_detected():
    lines = _scan("this encryption is unbreakable\n")
    assert any("unbreakable" in l for l in lines)


def test_la570_negated_statement_filtered():
    lines = _scan("this is not secure at all\n")
    assert not any("not secure" in l for l in lines)


def test_la570_substring_noise_filtered():
    lines = _scan("insecure design\nperfectly normal\n")
    assert not any("insecure" in l or "perfectly" in l for l in lines)


def test_la570_disclaimer_plus_claim_still_detects_claim():
    lines = _scan("not secure yet but the core is unbreakable\n")
    assert any("unbreakable" in l for l in lines)


def test_la571_circular_evidence_zero_independence():
    c = ClaimEvidence(claim_text="x", source_file="a.py", line_number=1,
                      source_exists=True, test_exists=True,
                      source_files=["a.py"], test_files=["a.py"])
    assert c.score == 40.0
    assert c.independent_score == 0.0


def test_la571_cross_file_evidence_counts_independent():
    c = ClaimEvidence(claim_text="x", source_file="a.py", line_number=1,
                      source_exists=True, test_exists=True,
                      source_files=["impl.py"], test_files=["tests/test_x.py"])
    assert c.independent_score == 40.0
