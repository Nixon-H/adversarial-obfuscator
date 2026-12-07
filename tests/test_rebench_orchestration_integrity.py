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


def test_artifact_repair_exit_status_distinguishes_success_from_errors(tmp_path, monkeypatch):
    """LA-1148 positive and negative controls for the evidence-integrity gate."""
    repair = _load("repair_copied_artifacts_la1148", "re-bench/tools/repair_copied_artifacts.py")
    import hashlib

    repo = tmp_path / "repo"
    raw = repo / "re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS"
    source = raw / "builds/absolute/cipher/artifact.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"authoritative artifact bytes")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    bench = raw / "ai_benchmark"
    result_dir = bench / "results"
    result_dir.mkdir(parents=True)
    workspace = bench / "workspaces/absolute/crypto-construction/test_model/attempt1"
    workspace.mkdir(parents=True)
    (workspace / "artifact.py").write_bytes(b"redacted copy")
    record = {
        "variant": "absolute", "scenario": "crypto-construction",
        "model": "test/model", "attempt": 1, "artifact_sha256": digest,
    }
    (result_dir / "good.json").write_text(json.dumps(record))
    monkeypatch.setattr(repair, "ROOT", repo)
    monkeypatch.setattr(repair, "RAW", raw)

    assert repair.main() == 0
    assert (workspace / "artifact.py").read_bytes() == source.read_bytes()

    bad = dict(record, artifact_sha256="0" * 64, attempt=2)
    (result_dir / "bad.json").write_text(json.dumps(bad))
    assert repair.main() == 2, "missing artifact source must fail the gate"
    report = json.loads((raw / "copied_artifact_repair_report.json").read_text())
    assert sum(len(r["errors"]) for r in report["reports"]) == 1


def _exercise_prefix_orchestrator(tmp_path, monkeypatch, runner_codes):
    orch = _load("prefix_comparison_orchestrator_la1149", "re-bench/tools/run_prefix_comparison_after_post.py")
    repo = tmp_path / "repo"
    raw = repo / "re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS"
    ai = raw / "ai_benchmark"
    pre = raw / "ai_benchmark_prefix_xor_comparison"
    ai.mkdir(parents=True)
    (ai / "final_completion_report.json").write_text("{}")
    for variant in ("absolute-native-only", "absolute"):
        artifact = raw / "builds" / variant / "cipher/pre_fix/artifact.py"
        artifact.parent.mkdir(parents=True)
        artifact.write_text("fixture artifact " + variant)
    monkeypatch.setattr(orch, "ROOT", repo)
    monkeypatch.setattr(orch, "AI", ai)
    monkeypatch.setattr(orch, "PRE", pre)
    monkeypatch.setattr(orch, "LOG", ai / "orchestrator/prefix_comparison.log")
    monkeypatch.setattr(orch, "STATE", ai / "orchestrator/prefix_comparison_state.json")
    monkeypatch.setattr(orch.time, "sleep", lambda _seconds: None)

    codes = list(runner_codes)

    class FakePopen:
        def __init__(self, *args, **kwargs):
            self.code = codes.pop(0)

        def wait(self):
            return self.code

    def fake_run(cmd, **kwargs):
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(orch.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(orch.subprocess, "run", fake_run)
    rc = orch.main()
    state = json.loads((ai / "orchestrator/prefix_comparison_state.json").read_text())
    return rc, state


def test_prefix_orchestrator_failed_child_is_incomplete_and_nonzero(tmp_path, monkeypatch, capsys):
    """LA-1149 negative control: child failure cannot read as completion."""
    rc, state = _exercise_prefix_orchestrator(tmp_path, monkeypatch, [0, 1])
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])

    assert rc == 2
    assert state["complete"] is False
    assert state["failed_steps"]
    assert out["prefix_comparison_complete"] is False


def test_prefix_orchestrator_clean_children_complete_with_zero(tmp_path, monkeypatch, capsys):
    """LA-1149 positive control: all-zero children remain a valid completion."""
    rc, state = _exercise_prefix_orchestrator(tmp_path, monkeypatch, [0, 0])
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])

    assert rc == 0
    assert state["complete"] is True
    assert out["prefix_comparison_complete"] is True


def test_zero_prompt_token_cache_successes_are_counted(tmp_path):
    """LA-1150: fully cached status-200 responses are successful requests."""
    cache = _load("opencode_go_cache_la1150", "re-bench/tools/summarize_opencode_go_cache.py")
    log = tmp_path / "cache.jsonl"
    rows = [
        {"ts": 1, "status": 200, "usage": {"prompt_tokens": 0, "completion_tokens": 4, "cost": 0.0},
         "cache": {"prompt_cache_hit_tokens": 128}},
        {"ts": 2, "status": 200, "usage": {"prompt_tokens": 100, "completion_tokens": 4, "cost": 0.1},
         "cache": {"prompt_cache_hit_tokens": 50}},
        {"ts": 3, "status": 500, "usage": {"prompt_tokens": 1000, "completion_tokens": 0},
         "cache": {"prompt_cache_hit_tokens": 1000}},
        # Negative control: absent token telemetry is unknown, not a free
        # zero-prompt success merely because the transport status was 200.
        {"ts": 4, "status": 200, "usage": {"completion_tokens": 99},
         "cache": {"prompt_cache_hit_tokens": 999}},
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows))

    summary = cache.summarize(cache.rows_for(log))

    assert summary["successful_model_requests"] == 2
    assert summary["zero_prompt_token_successes"] == 1
    assert summary["output_tokens"] == 8
    assert summary["prompt_tokens"] == 100
    assert summary["cache_read_tokens"] == 178


def test_finalizer_rejects_live_non_shard_pid_and_accepts_shard_identity(tmp_path):
    """LA-1172 positive/negative control against recycled stale shard PIDs."""
    import os
    import subprocess
    import sys

    finalizer = _load("finalize_ai_benchmark_la1172", "re-bench/tools/finalize_ai_benchmark.py")
    assert finalizer.pid_is_live_shard(os.getpid()) is False, (
        "a live but unrelated process must not satisfy the shard wait")

    script = tmp_path / "run_ai_shard_fixture.py"
    script.write_text("import time\ntime.sleep(30)\n")
    proc = subprocess.Popen([sys.executable, str(script)])
    try:
        import time
        deadline = time.monotonic() + 2.0
        while not finalizer.pid_is_live_shard(proc.pid) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert finalizer.pid_is_live_shard(proc.pid) is True
    finally:
        proc.kill()
        proc.wait()
    assert finalizer.pid_is_live_shard(proc.pid) is False


def test_redaction_root_discovery_includes_new_evidence_generations(tmp_path):
    """LA-1179: new convention-named evidence roots are discovered automatically."""
    scan = _load("scan_secret_redaction_la1179", "re-bench/tools/scan_secret_redaction.py")
    new_workspace = tmp_path / "absmax-ai-workspaces-generation-next"
    new_state = tmp_path / "absmax-opencode-state-generation-next"
    unrelated = tmp_path / "unrelated-evidence"
    for path in (new_workspace, new_state, unrelated):
        path.mkdir()
    pattern_file = tmp_path / "absmax-ai-workspaces-file-not-dir"
    pattern_file.write_text("not a directory")

    found = set(scan.discover_evidence_roots(home=tmp_path))

    assert new_workspace in found
    assert new_state in found
    assert unrelated not in found
    assert pattern_file not in found
