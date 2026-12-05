"""LA-568/LA-569: evidence-completeness circular and keyword evidence.

LA-568: claims matched their own extraction file -- every claim became
its own implementation proof.  LA-569: test/benchmark/trace 'evidence'
was keyword presence in file text -- nothing executed or validated.
Now: self-files excluded from implementation evidence, and reports
carry honest evidence_semantics labeling.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_self_file_excluded():
    src = open(ROOT + "/scripts/evidence_completeness/scorer.py",
               encoding="utf-8").read()
    assert "os.path.abspath(sf) == os.path.abspath(file_path)" in src, \
        "the circularity break must never be lost"


def test_no_circular_self_match():
    from scripts.evidence_completeness.scorer import EvidenceCompletenessScorer
    r = EvidenceCompletenessScorer(ROOT).compute_evidence_completeness()
    for c in r["per_claim_results"]:
        for sf in c["source_files"]:
            assert not (c["source_file"].endswith(sf) or sf.endswith(c["source_file"])), \
                "circular self-certification present: %s in %s" % (c["source_file"], sf)


def test_honest_semantics_labeling():
    from scripts.evidence_completeness.scorer import EvidenceCompletenessScorer
    r = EvidenceCompletenessScorer(ROOT).compute_evidence_completeness()
    assert r.get("evidence_semantics") == "keyword_reference_not_execution"
    assert r.get("validated") is False


def test_scoring_still_functions():
    """Positive control: matching still produces scored output."""
    from scripts.evidence_completeness.scorer import EvidenceCompletenessScorer
    r = EvidenceCompletenessScorer(ROOT).compute_evidence_completeness()
    assert r["total_claims"] > 0
    assert 0.0 <= r["overall_score"] <= 100.0
