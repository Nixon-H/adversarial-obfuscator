"""LA-866/869: security-gate evidence validation and baseline integrity.

LA-866: the collector trusted whichever JSON files existed in the build
tree with no freshness validation -- stale reports from prior builds
were accepted as current evidence.  LA-869: zero-filled unmeasured
metrics could be institutionalized into the regression baseline.
"""
import json
import os
import sys
import time

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_stale_report_rejected(tmp_path):
    from scripts.security_regression.metrics_collector import MetricsCollector
    cov = tmp_path / "coverage"
    cov.mkdir()
    (tmp_path / "artifact.bin").write_text("x")
    stale = cov / "protection_coverage.json"
    stale.write_text(json.dumps({"overall_coverage": 95.0}))
    old = time.time() - 3 * 3600
    os.utime(stale, (old, old))
    c = MetricsCollector(build_dir=str(tmp_path))
    m = c.collect_all_metrics()
    assert c._rejected_reports, "stale evidence must be rejected -- LA-866"
    assert m.get("proof_coverage", 0.0) == 0.0


def test_fresh_report_accepted(tmp_path):
    from scripts.security_regression.metrics_collector import MetricsCollector
    cov = tmp_path / "coverage"
    cov.mkdir()
    (tmp_path / "artifact.bin").write_text("x")
    fresh = cov / "protection_coverage.json"
    fresh.write_text(json.dumps({"overall_coverage": 95.0}))
    c = MetricsCollector(build_dir=str(tmp_path))
    m = c.collect_all_metrics()
    assert m.get("proof_coverage", 0.0) == 0.95, \
        "genuine current-build evidence must flow"


def test_baseline_refuses_fabricated_metrics(tmp_path):
    import pytest
    from scripts.security_regression.checker import update_baseline
    with pytest.raises(ValueError):
        update_baseline(
            str(tmp_path / "baseline.json"),
            {"ai_resistance": 0.0},
            fabricated={"ai_resistance"},
        )


def test_positive_control_measured_baseline_writes(tmp_path):
    """Genuinely measured metrics must still institutionalize."""
    from scripts.security_regression.checker import update_baseline, load_baseline
    path = str(tmp_path / "baseline.json")
    update_baseline(path, {"ai_resistance": 0.0}, fabricated=set())
    base = load_baseline(path)
    assert base.get("ai_resistance") == 0.0, \
        "measured-zero is real evidence and must be recorded"
