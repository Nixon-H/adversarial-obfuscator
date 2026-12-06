"""LA-773/774: protection ROI honesty.

LA-773: security gain was filename/keyword presence presented as
measured protection value.  LA-774: runtime cost penalized adversarial
benchmarks that never execute inside the artifact.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_report_declares_measurement_basis():
    from scripts.protection_roi.engine import ProtectionROIEngine
    try:
        eng = ProtectionROIEngine()
    except TypeError:
        eng = ProtectionROIEngine(scripts_dir="scripts", tests_dir="tests")
    rep = eng.compute_protection_roi()
    assert rep["measurement_basis"] == "static_filename_keyword_and_shape_heuristics"
    assert rep["security_gain_basis"] == "test_file_presence_not_results", \
        "presence is not measured protection value -- that was LA-773"
    assert rep["runtime_cost_basis"] == "static_code_shape_not_profiling"
    assert rep["validated_against_measurement"] is False


def test_benchmark_penalty_removed():
    src = open(ROOT + "/scripts/protection_roi/engine.py", encoding="utf-8").read()
    assert "bench_penalty" not in src, \
        "benchmarks never execute inside the artifact -- penalizing them was LA-774"


def test_positive_control_report_computes():
    """The report must still compute end-to-end."""
    from scripts.protection_roi.engine import ProtectionROIEngine
    try:
        eng = ProtectionROIEngine()
    except TypeError:
        eng = ProtectionROIEngine(scripts_dir="scripts", tests_dir="tests")
    rep = eng.compute_protection_roi()
    assert "per_feature_roi" in rep
    assert isinstance(rep.get("overall_roi"), (int, float))
