"""LA-512 regression pins: evidence-composition-qualified aggregate score."""
import sys

sys.path.insert(0, ".")
from scripts.evaluation.summary_report import EvaluationSummary


def _gen(tmp_path):
    art = tmp_path / "a.py"
    art.write_text("print(1)\n")
    return str(art)


def test_la512_evidence_composition_present(tmp_path):
    r = EvaluationSummary().generate(_gen(tmp_path), {})
    assert "evidence_composition" in r
    assert "component_classes" in r["evidence_composition"]


def test_la512_grade_honest_for_mixed(tmp_path):
    r = EvaluationSummary().generate(_gen(tmp_path), {})
    assert r["evidence_grade"] in ("measurement_grade", "mixed_evidence", "projection_grade")
    assert 0.0 <= r["measured_evidence_fraction"] <= 1.0


def test_la512_boundary_when_low_measured(tmp_path):
    r = EvaluationSummary().generate(_gen(tmp_path), {})
    if r["measured_evidence_fraction"] < 0.8:
        assert r["evidence_grade_boundary"] is not None, \
            "low measured fraction must carry the honest boundary note"
    else:
        assert r["evidence_grade_boundary"] is None


def test_la512_score_range_positive_control(tmp_path):
    r = EvaluationSummary().generate(_gen(tmp_path), {})
    assert 0.0 <= r["protection_effectiveness_score"] <= 100.0
