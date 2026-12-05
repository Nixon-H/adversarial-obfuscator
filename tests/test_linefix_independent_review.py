"""LA-615: the 'independent' reviewer is honestly labeled internal.

The claimed external third-party auditor ships inside the same
repository under the same author control -- independence cannot be
manufactured from within -- and its checks are structural presence
checks, not behavioral evidence.  Now: truthful module/class docs and
explicit provenance labels in every report.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_report_carries_independence_provenance():
    from scripts.independent_review.reviewer import independent_review
    r = independent_review()
    assert r.get("independence") == "internal_self_review_not_independent"
    assert r.get("evidence_basis") == "structural_presence_not_execution"


def test_no_false_independence_claims_in_docs():
    src = open(ROOT + "/scripts/independent_review/reviewer.py", encoding="utf-8").read()
    assert "external auditor" not in src.split("LA-615 truth-in-labeling")[0].replace(
        "independent audit mechanism", ""), \
        "false external-auditor framing survives in the header"
    assert "NOT an" in src or "not an" in src.lower()
    assert "independence cannot be manufactured" in src.lower()


def test_checks_still_function():
    """Positive control: the review checks themselves still execute."""
    from scripts.independent_review.reviewer import independent_review
    r = independent_review()
    assert "reachability_review" in r
    assert "proof_review" in r
    assert "benchmark_review" in r
