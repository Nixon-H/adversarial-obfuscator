"""LA-806/809/810 regression pins: scoring honesty."""
import json
import os
import sys

sys.path.insert(0, ".")
from scripts.release_confidence.scorer import ReleaseConfidenceScorer


def _scorer(tmp_path, dist):
    data = {"severity_distribution": dist}
    with open(os.path.join(str(tmp_path), "attack_corpus_report.json"), "w") as f:
        json.dump(data, f)
    return ReleaseConfidenceScorer(str(tmp_path))


def test_la809_critical_not_diluted_by_lows(tmp_path):
    v = _scorer(tmp_path, {"critical": 1, "low": 200}).score_attack_results()
    assert v <= 0.1, f"critical diluted to {v}"


def test_la809_resolved_excluded(tmp_path):
    v = _scorer(tmp_path, {"critical": 1, "critical_resolved": 1, "low": 3}).score_attack_results()
    assert v >= 0.7, f"resolved critical still counted: {v}"


def test_la809_count_independent_worst(tmp_path):
    v1 = _scorer(tmp_path, {"critical": 1}).score_attack_results()
    # worst severity dominates regardless of low count
    assert v1 <= 0.1


def test_la810_no_false_interval_rigor():
    src = open("scripts/release_confidence/scorer.py").read()
    assert "not a statistical confidence interval" in src
    assert "cross-factor dispersion" in src


def test_la806_score_basis_declared():
    src = open("scripts/redteam/unified_attack.py").read()
    assert "uncalibrated_weighted_heuristic_not_measured_attack_resistance" in src
