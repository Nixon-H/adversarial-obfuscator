"""LA-302: confidence intervals fabricated high-security evidence.

When no measurement reports existed, collect_metric_samples injected a
hard-coded default_security list of ten 81-89% values -- every interval
computed from it was fabricated evidence.  No measurements now honestly
means no intervals (the skip-reporting infrastructure already existed).
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_fabricated_default_anywhere():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_confidence.py"), encoding="utf-8").read()
    assert 'samples["default_security"]' not in src, \
        "the fabricated sample injection must never come back"
    assert "[85.0, 82.0, 88.0, 86.0" not in src


def test_empty_measurements_yield_empty_intervals(tmp_path):
    from scripts.stages.stage_confidence import (
        collect_metric_samples, compute_all_intervals_with_skips)
    args = argparse.Namespace(build_dir=str(tmp_path))
    samples = collect_metric_samples(args)
    assert not samples, "an empty build dir must yield no samples"
    intervals, _ = compute_all_intervals_with_skips(samples, 0.95)
    assert len(intervals) == 0


def test_real_measurements_still_flow(tmp_path):
    """No feature removal: genuine reports must still be collected."""
    import json
    rd = tmp_path / "redteam"
    rd.mkdir()
    (rd / "attack_report.json").write_text(
        json.dumps({"combined_security_score": 77.5}))
    from scripts.stages.stage_confidence import collect_metric_samples
    args = argparse.Namespace(build_dir=str(tmp_path))
    samples = collect_metric_samples(args)
    assert samples.get("security_score") == [77.5], \
        "real measurement lost: %r" % dict(samples)
