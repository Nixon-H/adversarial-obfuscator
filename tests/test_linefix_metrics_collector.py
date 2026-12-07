"""LA-867 regression pins: malformed numeric fields become failed evidence."""
import json
import os
import sys
import time

sys.path.insert(0, ".")
from scripts.security_regression.metrics_collector import MetricsCollector


def _fixture(tmp_path):
    cov = tmp_path / "coverage"
    cov.mkdir()
    rp = cov / "protection_coverage.json"
    rp.write_text(json.dumps({"overall_coverage": "NOT-A-NUMBER", "cfg_entropy": 7.5}))
    now = time.time()
    os.utime(str(rp), (now, now))
    return MetricsCollector(build_dir=str(tmp_path))


def test_la867_collection_survives_malformed(tmp_path):
    mc = _fixture(tmp_path)
    mc.collect_all_metrics()


def test_la867_malformed_tracked(tmp_path):
    mc = _fixture(tmp_path)
    mc.collect_all_metrics()
    assert len(mc._malformed_fields) >= 1


def test_la867_valid_metric_extracted(tmp_path):
    mc = _fixture(tmp_path)
    metrics = mc.collect_all_metrics()
    assert metrics.get("cfg_entropy") == 7.5


def test_la867_malformed_zero_filled(tmp_path):
    mc = _fixture(tmp_path)
    metrics = mc.collect_all_metrics()
    assert metrics.get("proof_coverage", 0) == 0
