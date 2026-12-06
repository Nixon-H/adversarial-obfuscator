"""LA-498/499 regression pins: input provenance, real curvature analysis."""
import sys

sys.path.insert(0, ".")
from scripts.evaluation.difficulty_curves import DifficultyCurveAnalyzer


def test_la498_empty_input_honestly_flagged():
    r = DifficultyCurveAnalyzer().analyze({})
    assert "warning" in r["input_provenance"]
    assert r["mba_depth"]["input_status"] == "default_assumption_no_measurement"
    assert r["cfg_flattening"]["input_status"] == "default_assumption_no_measurement"


def test_la498_measured_input_tagged():
    r = DifficultyCurveAnalyzer().analyze({"protected_mba_depth": 6})
    assert r["mba_depth"]["input_status"] == "measured_input"


def test_la498_nested_input_recognized():
    r = DifficultyCurveAnalyzer().analyze(
        {"symbolic_resistance": {"protected_mba_depth": 4}})
    assert r["mba_depth"]["input_status"] == "measured_input"


def test_la499_convex_curve_has_no_inflection():
    r = DifficultyCurveAnalyzer().analyze({"protected_mba_depth": 6})
    inf = r["mba_depth"]["inflection_point"]
    assert inf.get("present") is False, \
        "a convex-everywhere power law has no inflection point"
    assert "reason" in inf


def test_la499_inflection_is_not_max_derivative():
    src = open("scripts/evaluation/difficulty_curves.py").read()
    fn = src[src.index("def _find_inflection"):]
    fn = fn[:fn.index("\n    def ") if "\n    def " in fn else len(fn)]
    assert "max_derivative" not in fn, \
        "first-derivative maximum is not an inflection point"


def test_la499_sign_change_detected_when_present():
    # an S-shaped curve (concave then convex) must yield present=True
    from scripts.evaluation.difficulty_curves import DifficultyCurveAnalyzer as D
    points = [{"intensity": i, "estimated_hours": float(i ** 3 - 6 * i * i)}
              for i in range(8)]
    inf = D._find_inflection(points)
    assert inf["present"] is True
    assert "intensity" in inf
