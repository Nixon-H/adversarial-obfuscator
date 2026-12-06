"""LA-358 regression pins: unsupported claims must receive ZERO
evidentiary credit at every severity — severity weights the aggregation,
never the base credit."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.claim_verifier.verifier import compute_claim_score  # noqa: E402
from scripts.claim_verifier.detector import ClaimMatch  # noqa: E402


def _match(sev):
    return ClaimMatch(claim_text="x", pattern_regex="", category="overpromise",
                      severity=sev, description="", evidence_hint="",
                      file_match="x.py", line_number=1)


FULL = {"has_test": True, "has_benchmark": True, "has_implementation": True,
        "has_proof": True, "has_documentation": True}


def test_zero_evidence_is_zero_credit_all_severities():
    """Core witness: before the fix, unsupported medium scored 50 and low
    scored 70. Now zero evidence means zero credit."""
    for sev in ("critical", "high", "medium", "low"):
        score = compute_claim_score([_match(sev)], {0: {}})
        assert score == 0.0, (sev, score)


def test_full_evidence_scores_high():
    score = compute_claim_score([_match("low")], {0: FULL})
    assert score > 90.0, score


def test_partial_evidence_partial_credit():
    """Implementation evidence alone (0.30 weight) yields ~30 minus the
    count penalty — honest partial credit, no severity inflation."""
    score = compute_claim_score([_match("low")],
                                {0: {"has_implementation": True}})
    # 100*0.3 - 3 (one-match penalty) = 27
    assert 25.0 < score < 29.0, score


def test_severity_weights_aggregation_not_credit():
    """A critical unsupported claim must drag the aggregate down harder
    than a low one with identical (zero) evidence."""
    crit = compute_claim_score([_match("critical"), _match("low")],
                               {0: {}, 1: FULL})
    low = compute_claim_score([_match("low"), _match("low")],
                              {0: {}, 1: FULL})
    assert crit < low, (crit, low)


def test_evidence_credit_capped_at_unity():
    score = compute_claim_score([_match("high")], {0: FULL})
    assert score <= 100.0
