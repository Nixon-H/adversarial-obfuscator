"""LA-497: difficulty curves were circular synthetic functions.

Points generated from hard-coded power laws were fit back to the same
power-law family and r_squared reported as validation -- circular by
construction.  Now: analytic projections honestly labeled
(measured=False, model provenance), no fitting theater.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_circular_fit_validation():
    from scripts.evaluation.difficulty_curves import DifficultyCurveAnalyzer
    res = DifficultyCurveAnalyzer().analyze({"protected_mba_depth": 6})
    # LA-498 added a top-level input_provenance metadata entry: iterate
    # only actual curve entries (those carrying points)
    for name, curve in res.items():
        if not isinstance(curve, dict) or "points" not in curve:
            continue
        params = curve.get("curve_parameters", {})
        assert "r_squared" not in params, \
            "%s: circular r_squared validation theater is back" % name


def test_measured_false_provenance():
    from scripts.evaluation.difficulty_curves import DifficultyCurveAnalyzer
    res = DifficultyCurveAnalyzer().analyze({"protected_mba_depth": 6})
    for name, curve in res.items():
        if not isinstance(curve, dict) or "points" not in curve:
            continue
        assert curve.get("measured") is False, \
            "%s: analytic projection must be honestly labeled unmeasured" % name
        assert curve.get("model_type") == "analytic_projection"


def test_model_parameters_match_definition():
    """Parameters come from the model definition, not a circular fit."""
    from scripts.evaluation.difficulty_curves import DifficultyCurveAnalyzer
    res = DifficultyCurveAnalyzer().analyze({"protected_mba_depth": 6})
    params = res["mba_depth"]["curve_parameters"]
    # _mba_hours(depth) = 2.0 * depth^1.5 + 1.0 by definition
    assert params["a"] == 2.0 and params["b"] == 1.5 and params["c"] == 1.0
    assert params.get("provenance") == "model_definition"


def test_points_still_generated():
    """No feature removal: the projection curves themselves remain."""
    from scripts.evaluation.difficulty_curves import DifficultyCurveAnalyzer
    res = DifficultyCurveAnalyzer().analyze({"protected_mba_depth": 6})
    assert len(res["mba_depth"]["points"]) > 3
    assert all("estimated_hours" in p for p in res["mba_depth"]["points"])
