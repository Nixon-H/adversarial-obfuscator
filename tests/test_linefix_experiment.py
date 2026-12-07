"""LA-919/920 regression pins: markdown report written, write failures surfaced."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.experiment import render_experiment_markdown


def test_la919_markdown_written():
    src = open("scripts/transfer/experiment.py").read()
    assert "experiment.md" in src
    assert "render_experiment_markdown(rep)" in src


def test_la919_renderer_works():
    rep = {"program": "t", "config_freeze_hash": "abc123def456",
           "corpus_freeze_hash": "fed654cba321", "elapsed_s": 1.0,
           "excluded": [], "costs": {}, "arms": {}}
    assert render_experiment_markdown(rep).startswith("# H0-H5")


def test_la920_failures_in_report():
    src = open("scripts/transfer/experiment.py").read()
    assert "artifact_write_failures" in src


def test_la920_no_bare_swallow():
    src = open("scripts/transfer/experiment.py").read()
    assert "except Exception:\n                pass" not in src


def test_la920_scoped_across_arms():
    src = open("scripts/transfer/experiment.py").read()
    init_idx = src.find("artifact_write_failures: list = []")
    loop_idx = src.find("for arm_name in attack_arms:")
    assert 0 < init_idx < loop_idx
