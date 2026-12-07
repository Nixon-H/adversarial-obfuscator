"""LA-862 regression pins: uncalibrated-index honesty."""
import sys

sys.path.insert(0, ".")
from scripts.security_debt.scorer import SecurityDebtScorer
from scripts.security_debt.tracker import DebtCategory, DebtSeverity, SecurityDebtTracker


def _report():
    t = SecurityDebtTracker()
    t.record(DebtCategory.WEAK_PROTECTION, DebtSeverity.HIGH, "x", "x.py:1", "feat", impact_score=5.0)
    return SecurityDebtScorer(t).generate_report().to_dict()


def test_la862_semantics_declared():
    assert _report()["index_semantics"] == "uncalibrated_weighted_count_not_risk_evidence"


def test_la862_calibration_note():
    assert "arbitrary" in _report()["calibration_note"]
