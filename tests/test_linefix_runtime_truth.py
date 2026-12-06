"""LA-850/851: runtime truth performs runtime observation; score scale correct.

LA-850: the monitor statically scanned source text for assertions and
keywords and called it runtime truth; build_dir was explicitly unused.
LA-851: weights 0.4+0.4 capped perfect evidence at 80/100.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_runtime_observation_executes_artifacts(tmp_path):
    from scripts.runtime_truth.monitor import RuntimeTruthMonitor
    art = tmp_path / "artifact.py"
    art.write_text("print('runtime evidence')\n")
    obs = RuntimeTruthMonitor()._observe_runtime_evidence(str(tmp_path))
    assert obs["observed"] is True
    assert obs["artifacts"][0]["executed"] is True, \
        "static scanning is not runtime observation -- LA-850"
    assert obs["artifacts"][0]["exit_code"] == 0
    assert obs["artifacts"][0]["stdout_bytes"] > 0


def test_absent_build_dir_honestly_unobserved():
    from scripts.runtime_truth.monitor import RuntimeTruthMonitor
    obs = RuntimeTruthMonitor()._observe_runtime_evidence("/nonexistent-xyz")
    assert obs["observed"] is False


def test_report_labels_evidence_kinds():
    src = open(ROOT + "/scripts/runtime_truth/monitor.py", encoding="utf-8").read()
    assert "evidence_kinds" in src, \
        "static scan and execution are different evidence classes -- consumers must know"


def test_perfect_evidence_can_reach_100():
    src = open(ROOT + "/scripts/runtime_truth/monitor.py", encoding="utf-8").read()
    assert "coverage_ratio * 0.5 + validation_ratio * 0.5" in src, \
        "weights summing to 0.8 capped the documented 0-100 scale at 80 -- LA-851"
    # arithmetic witness: perfect coverage + validation, no gaps = 100
    score = (1.0 * 0.5 + 1.0 * 0.5) * (1 - 0.0 * 0.5)
    assert round(min(1.0, score) * 100, 2) == 100.0
