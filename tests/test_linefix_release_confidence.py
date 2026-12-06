"""LA-808: release confidence fail-closed on absent evidence.

Missing attack reports scored 0.5, missing regression evidence 0.5,
unread audit markdown presence 0.6 -- absence fabricated into
neutral/passing release confidence.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _scorer(d):
    from scripts.release_confidence.scorer import ReleaseConfidenceScorer
    try:
        return ReleaseConfidenceScorer(build_dir=d)
    except TypeError:
        try:
            return ReleaseConfidenceScorer(d)
        except TypeError:
            s = ReleaseConfidenceScorer()
            s.build_dir = d
            return s


def test_absent_attack_evidence_zero(tmp_path):
    assert _scorer(str(tmp_path)).score_attack_results() == 0.0, \
        "absent evidence scoring 0.5 was the LA-808 fabrication"


def test_absent_regression_evidence_zero(tmp_path):
    assert _scorer(str(tmp_path)).score_regression() == 0.0


def test_unread_audit_markdown_zero(tmp_path):
    (tmp_path / "security_audit.md").write_text("# audit\nlooks fine\n")
    assert _scorer(str(tmp_path)).score_audit_quality() == 0.0, \
        "unparsed file presence is not audit evidence"


def test_positive_control_real_evidence_scores(tmp_path):
    """Genuine zero-finding reports must still yield confidence."""
    (tmp_path / "attack_report.md").write_text("no findings\n")
    assert _scorer(str(tmp_path)).score_attack_results() == 1.0
