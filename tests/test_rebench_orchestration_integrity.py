"""Execution-backed regressions for benchmark orchestration evidence integrity."""

from __future__ import annotations

import importlib.util
import json
from types import SimpleNamespace

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_proxy_log_copy_validates_before_installing(tmp_path):
    """LA-1140 positive/negative control for preventive evidence copying."""
    watch = _load("post_finalizer_watch_la1140", "re-bench/tools/post_benchmark_finalizer_watch.py")
    good = tmp_path / "good.jsonl"
    good.write_text(json.dumps({
        "endpoint": "/v1/chat/completions", "model": "fixture-model",
        "status": 200, "ts": 1.0, "elapsed": 0.1,
        "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        "cache": {"prompt_cache_hit_tokens": 3, "cache_hit_rate": 1.0},
    }) + "\n")
    dst = tmp_path / "evidence" / "proxy.log"

    result = watch.validated_proxy_metadata_copy(good, dst)

    assert result["returncode"] == 0
    assert result["copied"] is True
    assert dst.read_bytes() == good.read_bytes()

    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({"endpoint": "/v1/chat/completions", "prompt": "secret-bearing content"}) + "\n")
    bad_dst = tmp_path / "evidence" / "bad-proxy.log"
    refused = watch.validated_proxy_metadata_copy(bad, bad_dst)

    assert refused["returncode"] == 2
    assert refused["copied"] is False
    assert not bad_dst.exists(), "rejected content-shaped log must never reach evidence"
    assert "secret-bearing content" not in refused["stderr"]


def test_deepseek_coverage_is_attempt_aware_not_pair_presence():
    """LA-1144: one valid of five planned is 20% coverage, not complete."""
    summary = _load("deepseek_summary_la1144", "re-bench/tools/summarize_deepseek_benchmark.py")
    planned = [("absolute", "runtime-secrets-withheld")]
    rows = [
        {"variant": "absolute", "scenario": "runtime-secrets-withheld", "attempt": n}
        for n in range(1, 6)
    ]
    one_valid = [rows[0]]
    cov = summary.attempt_aware_coverage(rows, one_valid, planned)

    assert cov["valid_attempt_ratio"] == 0.2
    assert cov["pair_presence_ratio"] == 1.0
    assert cov["fully_attempted_pairs"] == 0
    assert cov["partially_attempted_pairs"] == 1
    assert cov["pair_detail"][0]["recorded_attempts"] == 5

    # Negative control for overcounting: duplicate/extra valid records are
    # capped at the planned five instead of inflating coverage beyond 100%.
    extra_rows = rows + [{"variant": "absolute", "scenario": "runtime-secrets-withheld", "attempt": 6}]
    overcapped = summary.attempt_aware_coverage(extra_rows, extra_rows, planned)
    assert overcapped["valid_attempt_ratio"] == 1.0
    assert overcapped["pair_detail"][0]["raw_valid_records"] == 6
    assert overcapped["pair_detail"][0]["valid_attempts"] == 5


def test_matrix_runner_failure_consumes_retry_budget(tmp_path, monkeypatch):
    """LA-1146 positive control: a nonzero runner rc is retried."""
    chain = _load("deepseek_matrix_chain_la1146", "re-bench/tools/run_deepseek_matrix_chain.py")
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=1 if len(calls) == 1 else 0,
                               stdout="", stderr="")

    monkeypatch.setattr(chain.subprocess, "run", fake_run)
    result = chain.run_one_matrix(
        "la1146-pytest", "absolute", max_provider_retries=1,
        log_root=tmp_path, status_root=tmp_path)

    assert len(calls) == 2, "runner failure must consume the retry budget"
    assert [p["runner_returncode"] for p in result["passes"]] == [1, 0]


def test_matrix_chain_status_write_is_durable_json(tmp_path):
    """LA-1146: status readers see complete JSON after write/rename."""
    chain = _load("deepseek_matrix_chain_la1146_atomic", "re-bench/tools/run_deepseek_matrix_chain.py")
    status = tmp_path / "status.json"
    chain._atomic_write_json(status, {"complete": False, "phase": "local"})

    assert json.loads(status.read_text()) == {"complete": False, "phase": "local"}
    assert not (tmp_path / "status.json.tmp").exists()
