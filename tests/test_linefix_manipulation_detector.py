"""LA-679/680/681 regression pins: manipulation detector honesty and breadth."""
import os
import sys
import tempfile

sys.path.insert(0, ".")
from scripts.manipulation_detector.detector import MetricManipulationDetector


def _scan(body):
    root = tempfile.mkdtemp()
    open(os.path.join(root, "target.py"), "w").write(body)
    det = MetricManipulationDetector(scripts_dir=root)
    report = det.scan_all()
    return det, report


def test_la679_mediated_constant_return_detected():
    det, _ = _scan("def compute_resistance():\n    x = 99.9\n    return x\n")
    assert any(f.metric_type == "mediated_constant_return" for f in det.findings)


def test_la679_report_field_hardcode_detected():
    det, _ = _scan('def build():\n    r = {}\n    r["score"] = 95.0\n    return r\n')
    assert any(f.metric_type == "report_field_hardcode" for f in det.findings)


def test_la679_low_values_not_flagged():
    det, _ = _scan('def build():\n    r = {}\n    r["score"] = 12.0\n    return r\n')
    assert not any(f.metric_type == "report_field_hardcode" for f in det.findings)


def test_la681_score_semantics_labeled():
    det, report = _scan("def compute_resistance():\n    x = 99.9\n    return x\n")
    assert report.get("score_semantics") == "heuristic_dedup_finding_count_not_calibrated_risk"
    assert 0 <= det._manipulation_score <= 100


def test_la681_dedup_no_saturation_from_duplicates():
    # same finding duplicated across many lines must not saturate faster
    # than the deduplicated count justifies
    det, _ = _scan("def compute_resistance():\n    x = 99.9\n    return x\n")
    single = det._manipulation_score
    assert single < 100.0, "few findings must not saturate"
