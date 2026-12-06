"""LA-304: security-debt report was hard-coded rather than measured.

_scan_unprotected_functions recorded the same four CRITICAL items on
every run regardless of payload; _scan_weak_protections and
_scan_missing_coverage hard-coded three findings each.  The fabricated
scans now honestly record nothing they cannot measure; config/exposure
scanners genuinely read args and are untouched.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_fabricated_content_gone():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_security_debt.py"), encoding="utf-8").read()
    for fabrication in ("validate_license", "generate_key",
                        "CFG flattening uses minimal depth",
                        "Opaque predicates trivially solvable",
                        "Branch entanglement not tested on ARM",
                        "TEE path lacks negative tests"):
        assert fabrication not in src, \
            "fabricated finding survived: %s" % fabrication


def test_no_fabricated_criticals(tmp_path):
    import importlib
    mod = importlib.import_module("scripts.stages.stage_security_debt")
    mod.BUILD_DIR = str(tmp_path)
    payload = tmp_path / "p.py"
    payload.write_text("def alpha():\n    return 1\n")
    args = argparse.Namespace(
        security_debt=True, payload=str(payload), rolling_keys=True,
        prove_vm=True, plaintext_exposure=True, semantic_leakage=True)
    rep = mod.stage_security_debt(args)
    assert rep["critical_count"] == 0, \
        "zero-input run must produce zero critical findings"


def test_config_measurement_still_live(tmp_path):
    """No feature removal: config weaknesses genuinely measured."""
    import importlib
    mod = importlib.import_module("scripts.stages.stage_security_debt")
    mod.BUILD_DIR = str(tmp_path)
    payload = tmp_path / "p.py"
    payload.write_text("x = 1\n")
    args = argparse.Namespace(
        security_debt=True, payload=str(payload), rolling_keys=False,
        prove_vm=False, plaintext_exposure=False, semantic_leakage=False)
    rep = mod.stage_security_debt(args)
    assert rep["total_items"] > 1, \
        "genuine config measurement must still produce findings"


"""LA-1609 additions: impact-score domain enforcement.

Negative and million-scale impact values used to be valid object state while
the scorer silently clamped them, hiding producer corruption.  The item now
rejects malformed input at construction and consumers fail closed if a
mutable item is corrupted after recording.
"""


def test_impact_score_rejects_out_of_range_and_non_finite():
    import math
    import pytest
    from scripts.security_debt import SecurityDebtItem
    from scripts.security_debt.tracker import DebtCategory, DebtSeverity

    for bad in (-1.0, 10.0001, 1e6, math.nan, math.inf, "7"):
        with pytest.raises(ValueError, match="impact_score"):
            SecurityDebtItem(
                category=DebtCategory.UNPROTECTED_FUNCTION,
                severity=DebtSeverity.LOW,
                description="bad impact",
                location="test",
                feature="test",
                impact_score=bad,
            )


def test_impact_score_boundaries_remain_valid():
    from scripts.security_debt import SecurityDebtItem
    from scripts.security_debt.tracker import DebtCategory, DebtSeverity

    for boundary in (0, 0.0, 10, 10.0):
        item = SecurityDebtItem(
            category=DebtCategory.UNPROTECTED_FUNCTION,
            severity=DebtSeverity.LOW,
            description="boundary impact",
            location="test",
            feature="test",
            impact_score=boundary,
        )
        assert item.impact_score == float(boundary)


def test_scorer_fails_closed_on_post_record_corruption():
    import pytest
    from scripts.security_debt import SecurityDebtItem, SecurityDebtTracker, SecurityDebtScorer
    from scripts.security_debt.tracker import DebtCategory, DebtSeverity

    tracker = SecurityDebtTracker()
    item = SecurityDebtItem(
        category=DebtCategory.UNPROTECTED_FUNCTION,
        severity=DebtSeverity.CRITICAL,
        description="valid at construction",
        location="test",
        feature="test",
        impact_score=8.0,
    )
    tracker.record_item(item)
    item.impact_score = -1.0  # mutable-state corruption after recording
    with pytest.raises(ValueError, match="impact_score"):
        SecurityDebtScorer(tracker).compute_raw_debt()


def test_valid_impact_scores_still_contribute_exactly():
    from scripts.security_debt import SecurityDebtTracker, SecurityDebtScorer
    from scripts.security_debt.tracker import DebtCategory, DebtSeverity

    tracker = SecurityDebtTracker()
    tracker.record(
        category=DebtCategory.UNPROTECTED_FUNCTION,
        severity=DebtSeverity.CRITICAL,
        description="maximum valid impact",
        location="test",
        feature="test",
        impact_score=10.0,
    )
    # critical(10) * unprotected_function(10) * (1 + impact 10)
    assert SecurityDebtScorer(tracker).compute_raw_debt() == 1100.0
