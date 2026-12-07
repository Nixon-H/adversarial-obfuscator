"""LA-699 regression pins: static-analysis temp cleanup and atomic score output."""
import ast
import json
import os
import subprocess
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.metrics import resilience  # noqa: E402
from scripts.metrics.resilience import ResilienceMetrics, _temporary_python_source  # noqa: E402


def test_temporary_python_source_removed_on_success_and_exception():
    seen = []
    with _temporary_python_source("x = 1\n") as path:
        assert os.path.exists(path)
        seen.append(path)
    assert not os.path.exists(seen[0])

    with pytest.raises(RuntimeError, match="boom"):
        with _temporary_python_source("x = 2\n") as path:
            assert os.path.exists(path)
            seen.append(path)
            raise RuntimeError("boom")
    assert not os.path.exists(seen[1])


def test_static_analysis_timeout_still_removes_every_temp_source(tmp_path, monkeypatch):
    created = []
    real_mkstemp = tempfile.mkstemp

    def recording_mkstemp(*args, **kwargs):
        kwargs["dir"] = str(tmp_path)
        fd, path = real_mkstemp(*args, **kwargs)
        created.append(path)
        return fd, path

    def timeout_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs.get("timeout", 30))

    monkeypatch.setattr(resilience.tempfile, "mkstemp", recording_mkstemp)
    monkeypatch.setattr(resilience, "shutil_which", lambda _tool: "/usr/bin/tool")
    monkeypatch.setattr(resilience.subprocess, "run", timeout_run)

    result = resilience.compute_static_confusion(
        ast.parse("x = 1\n"), ast.parse("x = 2\n"))
    assert created, "the static-analysis path must create temporary sources"
    assert all(not os.path.exists(path) for path in created)
    assert sorted(result["unmeasured_tools"]) == ["mypy", "pyflakes", "pylint"]


def test_to_json_writes_complete_parseable_report_without_temp_leftovers(tmp_path):
    target = tmp_path / "resilience.json"
    metrics = ResilienceMetrics()
    metrics.metrics = {"overall": 0.25, "nested": {"ok": True}}
    payload = metrics.to_json(str(target))

    assert json.loads(target.read_text(encoding="utf-8")) == metrics.metrics
    assert json.loads(payload) == metrics.metrics
    assert sorted(p.name for p in tmp_path.iterdir()) == ["resilience.json"]


def test_to_json_replace_failure_preserves_old_report_and_cleans_temp(tmp_path, monkeypatch):
    target = tmp_path / "resilience.json"
    target.write_text('{"old": true}\n', encoding="utf-8")
    metrics = ResilienceMetrics()
    metrics.metrics = {"overall": 0.75}

    def failing_replace(_src, _dst):
        raise RuntimeError("simulated replace failure")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(RuntimeError, match="simulated replace failure"):
        metrics.to_json(str(target))

    assert target.read_text(encoding="utf-8") == '{"old": true}\n'
    assert sorted(p.name for p in tmp_path.iterdir()) == ["resilience.json"]
