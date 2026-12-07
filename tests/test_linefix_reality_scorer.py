"""LA-798/799 regression pins: AST-verified evidence, benchmark wiring."""
import sys

sys.path.insert(0, ".")
from scripts.reality import scorer


def _feature(name="cfg_flatten"):
    return {"name": name, "module": None, "cli_flag": ""}


def _state(**over):
    s = {
        "build_py_source": "",
        "manifest": {},
        "redteam_report": {},
        "metrics_report": {},
        "security_gate_report": {},
    }
    s.update(over)
    return s


def test_la798_class_in_comment_not_evidence(tmp_path, monkeypatch):
    moddir = tmp_path / "fakepkg"
    moddir.mkdir()
    mod = moddir / "mod.py"
    mod.write_text("# class Widget mentioned only in a comment\nx = 1\n")
    monkeypatch.setattr(scorer, "_ROOT", str(tmp_path))
    assert scorer._check_source_exists("fakepkg.mod", "Widget") is False


def test_la798_real_class_counts(tmp_path, monkeypatch):
    moddir = tmp_path / "fakepkg"
    moddir.mkdir()
    mod = moddir / "mod.py"
    mod.write_text("class Widget:\n    pass\n")
    monkeypatch.setattr(scorer, "_ROOT", str(tmp_path))
    assert scorer._check_source_exists("fakepkg.mod", "Widget") is True


def test_la798_docstring_mention_not_evidence(tmp_path, monkeypatch):
    moddir = tmp_path / "fakepkg"
    moddir.mkdir()
    mod = moddir / "mod.py"
    mod.write_text('"""Uses class Widget internally."""\nx = 1\n')
    monkeypatch.setattr(scorer, "_ROOT", str(tmp_path))
    assert scorer._check_source_exists("fakepkg.mod", "Widget") is False


def test_la799_linked_benchmark_execution_counts():
    fr_base = scorer.compute_feature_reality(_feature(), _state())
    fr_bench = scorer.compute_feature_reality(
        _feature(),
        _state(benchmark_report={"cfg_flatten_overhead": {"status": "completed", "score": 1.2}}),
    )
    assert fr_bench.runtime_execution_score > fr_base.runtime_execution_score


def test_la799_unlinked_benchmark_no_effect():
    fr_base = scorer.compute_feature_reality(_feature(), _state())
    fr_unlinked = scorer.compute_feature_reality(
        _feature(),
        _state(benchmark_report={"some_other_feature": {"status": "completed"}}),
    )
    assert fr_unlinked.runtime_execution_score == fr_base.runtime_execution_score
