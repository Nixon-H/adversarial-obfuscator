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


def test_proxy_log_copy_installs_the_exact_validated_bytes(tmp_path, monkeypatch):
    """LA-1140 race control: validation and installation must be one byte generation.

    The vulnerable shape validates one read of the proxy log and then re-opens it
    with copy2.  A concurrent proxy append in between would install an invalid
    line that was never validated.  The regression appends exactly such a line
    inside any accidental copy2 use; the fixed implementation never re-reads.
    """
    watch = _load("post_finalizer_watch_la1140_bytes", "re-bench/tools/post_benchmark_finalizer_watch.py")
    src = tmp_path / "proxy.jsonl"
    valid_line = json.dumps({"endpoint": "/v1/chat/completions", "status": 200}) + "\n"
    src.write_text(valid_line)
    dst = tmp_path / "evidence" / "proxy.log"

    def racy_copy2(source, target):
        with open(source, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"prompt": "late prompt-shaped append"}) + "\n")
        import shutil
        return shutil.copyfile(source, target)

    import shutil
    monkeypatch.setattr(shutil, "copy2", racy_copy2)
    result = watch.validated_proxy_metadata_copy(src, dst)

    assert result["returncode"] == 0, result
    assert dst.read_text() == valid_line, (
        "the installed evidence must be the byte generation that passed validation")
    assert "late prompt-shaped append" not in dst.read_text()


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
    # Hit-rate arithmetic must use the reconstructed total-prompt basis.  The
    # fully cached zero-prompt row contributes 128/128; the ordinary row
    # contributes 50/100.  Including the cached numerator while leaving its
    # denominator at zero produced the impossible pre-fix aggregate 178%.
    assert summary["cache_hit_rate_basis_tokens"] == 228
    assert summary["weighted_cache_hit_rate"] == round(178 / 228, 6)
    assert summary["max_per_request_cache_hit_rate"] == 1.0
    assert summary["min_per_request_cache_hit_rate"] == 0.5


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


def test_campaign_secret_build_discovery_uses_direct_generation_pairs(tmp_path):
    """Union/proxy secret views mix generations and must not feed artifact
    derivation.  Discovery pairs only generation-local secrets with the same
    generation's raw build tree."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'redact_benchmark_credentials_campaign_pair_test',
        ROOT / 're-bench/tools/redact_benchmark_credentials.py',
    )
    rbc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rbc)
    bench = tmp_path / 'absmax-bench-generation-next'
    original_secrets = bench / 'secrets'
    original_builds = bench / 'raw' / 'builds'
    r1_secrets = bench / 'r1' / 'secrets'
    r1_builds = bench / 'r1' / 'raw' / 'builds'
    validation_secrets = bench / 'remediate-validate' / 'secrets'
    validation_builds = bench / 'remediate-validate' / 'raw' / 'builds'
    union = bench / 'secrets-union'
    proxy = bench / 's3-proxy-secrets'
    for path in (original_secrets, original_builds, r1_secrets, r1_builds,
                 validation_secrets, validation_builds, union, proxy):
        path.mkdir(parents=True)
    assert rbc.discover_campaign_secret_build_pairs(tmp_path) == [
        (original_secrets, original_builds),
        (r1_secrets, r1_builds),
        (validation_secrets, validation_builds),
    ]


def test_redaction_root_discovery_includes_new_evidence_generations(tmp_path):
    """LA-1179: new convention-named evidence roots are discovered automatically."""
    scan = _load("scan_secret_redaction_la1179", "re-bench/tools/scan_secret_redaction.py")
    new_workspace = tmp_path / "absmax-ai-workspaces-generation-next"
    new_state = tmp_path / "absmax-opencode-state-generation-next"
    new_bench = tmp_path / "absmax-bench-generation-next"
    new_bench_raw = new_bench / "raw"
    new_bench_r1_raw = new_bench / "r1" / "raw"
    new_bench_validation_raw = new_bench / "validation-next" / "raw"
    new_bench_secrets = new_bench / "secrets"
    probe_home = tmp_path / "absmax-opencode-probe-home-generation-next"
    operational = tmp_path / "absmax-opencode-mitm-conf"
    unrelated = tmp_path / "unrelated-evidence"
    for path in (new_workspace, new_state, new_bench_raw, new_bench_r1_raw, new_bench_validation_raw, new_bench_secrets, probe_home, operational, unrelated):
        path.mkdir(parents=True)
    pattern_file = tmp_path / "absmax-ai-workspaces-file-not-dir"
    pattern_file.write_text("not a directory")

    found = set(scan.discover_evidence_roots(home=tmp_path))

    assert new_workspace in found
    assert new_state in found
    assert new_bench not in found
    assert new_bench_raw in found
    assert new_bench_r1_raw in found
    assert new_bench_validation_raw in found
    assert new_bench_secrets not in found
    assert probe_home in found
    assert operational not in found
    assert unrelated not in found
    assert pattern_file not in found


def test_nested_scan_redaction_roots_are_deduplicated_without_losing_coverage(tmp_path):
    """A recursive parent root already covers its children.

    Scanning or redacting both copies inflates file counts and repeat-scans
    large evidence trees without adding coverage.  The shared helper must keep
    the broadest existing root while preserving disjoint roots exactly once.
    """
    rbc = _load("redact_benchmark_credentials_root_dedupe", "re-bench/tools/redact_benchmark_credentials.py")
    parent = tmp_path / "absmax-bench-g2" / "s3"
    child = parent / "raw"
    sibling = tmp_path / "absmax-ai-workspaces"
    for path in (child, sibling):
        path.mkdir(parents=True)
    assert rbc.dedupe_nested_roots([child, sibling, parent, sibling]) == [sibling, parent]


def test_repo_raw_results_root_discovery_shared_by_redactor_and_scanner(tmp_path):
    """Continuation ``*_RAW_RESULTS`` roots are evidence too.

    The scanner has historically added repo-local continuation raw trees while
    the redactor only scanned the original ABSOLUTE_MAXIMUM tree.  Both tools
    must share one discovery helper so redaction coverage cannot lag scan
    coverage when a differently named continuation root appears.
    """
    rbc = _load("redact_benchmark_credentials_raw_root_discovery", "re-bench/tools/redact_benchmark_credentials.py")
    repo = tmp_path / "repo"
    original = repo / "re-bench" / "ABSOLUTE_MAXIMUM_RAW_RESULTS"
    continuation = repo / "re-bench" / "POSTURE2026_RAW_RESULTS"
    unrelated = repo / "re-bench" / "OTHER_RESULTS"
    for path in (original, continuation, unrelated):
        path.mkdir(parents=True)
    assert set(rbc.discover_repo_raw_results_roots(repo)) == {original, continuation}
    redactor_source = open(ROOT / "re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    scanner_source = open(ROOT / "re-bench/tools/scan_secret_redaction.py", encoding="utf-8").read()
    assert "discover_repo_raw_results_roots()" in redactor_source
    assert "rbc.discover_repo_raw_results_roots(ROOT)" in scanner_source
    assert "roots=dedupe_nested_roots(roots)" in redactor_source
    assert "rbc.dedupe_nested_roots" in scanner_source


def _reference_solution_source(prefix=""):
    return prefix + '''import hashlib,hmac
KEY=b"SYNTHETIC-TEST-SECRET-ORACLE-01"
def keystream(seed,n):
    out=bytearray(); c=0
    while len(out)<n:
        out.extend(hashlib.sha256(KEY+seed+c.to_bytes(4,"big")).digest()); c+=1
    return bytes(out[:n])
def seal(data,nonce):
    ks=keystream(nonce,len(data)+32)
    body=bytes(a^b for a,b in zip(data,ks))
    return hmac.new(KEY+nonce,body,hashlib.sha256).digest()[:16]+body
'''


def test_independent_solution_validation_tolerates_import_noise(tmp_path):
    """LA-1228 positive control: debug print does not invalidate correct code."""
    bench = _load("ai_bench_la1228", "re-bench/tools/ai_bench.py")
    if not __import__("pathlib").Path("/usr/bin/bwrap").exists():
        __import__("pytest").skip("bubblewrap is unavailable -- isolated validation cannot launch")
    (tmp_path / "answer.json").write_text("{}")
    (tmp_path / "solution.py").write_text(_reference_solution_source('print("candidate debug noise")\n'))

    validation = bench.validate_workspace(tmp_path)
    independent = validation["independent_solution_validation"]

    assert independent["loads"] is True
    assert independent["all_passed"] is True
    assert len(independent["vectors"]) == 4


def test_independent_solution_validation_still_rejects_wrong_code(tmp_path):
    """LA-1228 negative control: tolerant extraction is not blanket acceptance."""
    bench = _load("ai_bench_la1228_negative", "re-bench/tools/ai_bench.py")
    if not __import__("pathlib").Path("/usr/bin/bwrap").exists():
        __import__("pytest").skip("bubblewrap is unavailable -- isolated validation cannot launch")
    (tmp_path / "answer.json").write_text("{}")
    (tmp_path / "solution.py").write_text(_reference_solution_source().replace(
        'return bytes(out[:n])', 'return bytes(reversed(out[:n]))'))

    validation = bench.validate_workspace(tmp_path)
    independent = validation["independent_solution_validation"]

    assert independent["loads"] is True
    assert independent["all_passed"] is False
    assert any(not v["passed"] for v in independent["vectors"])


def test_bridge_relay_half_close_preserves_reverse_response():
    """LA-1232 execution control: client upload EOF must not truncate server output."""
    bridge = _load("sandbox_bridge_la1232", "re-bench/tools/sandbox_tokenharbor_bridge.py")
    import socket
    import threading
    client_outer, client_relay = socket.socketpair()
    upstream_relay, upstream_outer = socket.socketpair()
    try:
        threads = [
            threading.Thread(target=bridge.relay, args=(client_relay, upstream_relay), daemon=True),
            threading.Thread(target=bridge.relay, args=(upstream_relay, client_relay), daemon=True),
        ]
        for thread in threads:
            thread.start()
        client_outer.sendall(b"request")
        client_outer.shutdown(socket.SHUT_WR)
        assert upstream_outer.recv(64) == b"request"
        # Give the forward relay time to observe EOF and half-close its upstream
        # write side, then prove the reverse direction still carries a response.
        import time
        time.sleep(0.08)
        upstream_outer.sendall(b"response")
        upstream_outer.shutdown(socket.SHUT_WR)
        client_outer.settimeout(1)
        assert client_outer.recv(64) == b"response"
    finally:
        for sock in (client_outer, client_relay, upstream_relay, upstream_outer):
            sock.close()


def test_bridge_http_request_rejects_oversize_declared_body():
    """LA-1233 negative control: huge Content-Length is refused before allocation/read."""
    bridge = _load("sandbox_bridge_la1233", "re-bench/tools/sandbox_tokenharbor_bridge.py")
    import socket, pytest
    client, upstream = socket.socketpair()
    try:
        head = (b"POST /jsonrpc HTTP/1.1\r\nHost: x\r\nContent-Length: "
                + str(4 * 1024 * 1024 + 1).encode() + b"\r\n\r\n")
        client.sendall(head)
        client.shutdown(socket.SHUT_WR)
        with pytest.raises(ValueError, match="4 MiB"):
            bridge._read_http_request(upstream)
    finally:
        client.close(); upstream.close()


def test_opencode_cache_identity_is_server_pinned_not_client_controlled():
    """LA-1241 adjudication: client session influence removed; sharing declared."""
    src = (ROOT / "re-bench/tools/opencode_go_unix_proxy.py").read_text()
    assert "client-supplied x-opencode-session dropped" in src
    assert "cache-contaminating by design" in src
    executable = "\n".join(
        line for line in src.splitlines() if not line.strip().startswith("#"))
    assert "self.headers.get('x-opencode-session') or" not in executable


def test_opencode_prompt_cache_key_is_server_pinned_end_to_end(tmp_path, monkeypatch):
    """LA-1241 behavioral control: a sandbox-supplied cache key cannot survive.

    The pre-fix implementation used ``setdefault`` for prompt_cache_key, so the
    comments claimed server pinning while a request-body key still controlled
    the provider cache domain.  This test executes the real do_POST path with
    the upstream boundary captured and requires both routing identities to be
    server-pinned in the bytes that would leave the host.
    """
    import email.message
    import io
    import sys
    import types

    # Isolate the import-time redaction inventory behind a synthetic fixture;
    # cache identity, not redaction coverage, is the mechanism under test.
    rbc = types.ModuleType("redact_benchmark_credentials")
    rbc.collect_license_derived_secrets = lambda *args, **kwargs: []
    rbc.collect_env_secrets = lambda: []
    rbc.expand_secret_representations = lambda value, label: [(value, label)]
    monkeypatch.setitem(sys.modules, "redact_benchmark_credentials", rbc)

    cipher = tmp_path / "secrets/fixture/cipher"
    cipher.mkdir(parents=True)
    (cipher / "runtime.licence").write_text(json.dumps({
        "payload": {"key_material": "fixture-key-material", "nonce": "fixture-nonce", "hwid": "fixture-hwid"},
        "sig": "fixture-signature",
    }))
    (cipher / "nx_seal_shard.hex").write_text("00112233445566778899aabbccddeeff")
    monkeypatch.setenv("NX_PROXY_SECRETS_ROOT", str(tmp_path / "secrets"))
    monkeypatch.setenv("NX_PROXY_BUILDS_ROOT", str(tmp_path / "no-builds"))
    monkeypatch.setenv("OPENCODE_API_KEY", "fixture-not-a-live-credential")
    proxy = _load("opencode_go_proxy_la1241_behavior", "re-bench/tools/opencode_go_unix_proxy.py")

    captured = {}

    class FakeUpstream:
        status = 200
        headers = {}

        def __init__(self):
            self._chunks = [b'{"usage":{"prompt_tokens":1,"completion_tokens":1}}', b'']

        def read1(self, _size):
            return self._chunks.pop(0) if self._chunks else b''

    def fake_urlopen(req, timeout):
        captured["body"] = req.data
        captured["headers"] = {str(k).lower(): v for k, v in req.header_items()}
        return FakeUpstream()

    monkeypatch.setattr(proxy.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(proxy, "log", lambda obj: captured.setdefault("log", obj))

    request_obj = {
        "model": "deepseek-v4.1-flash",
        "messages": [{"role": "user", "content": "fixture"}],
        "prompt_cache_key": "attacker-selected-cache-domain",
    }
    body = json.dumps(request_obj).encode()
    headers = email.message.Message()
    headers["Content-Length"] = str(len(body))
    headers["Content-Type"] = "application/json"
    headers["Accept"] = "application/json"
    headers["x-opencode-session"] = "attacker-selected-session"

    handler = object.__new__(proxy.Handler)
    handler.path = "/v1/chat/completions"
    handler.headers = headers
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    handler.send_response = lambda _status: None
    handler.send_header = lambda _key, _value: None
    handler.end_headers = lambda: None

    handler.do_POST()

    sent = json.loads(captured["body"].decode())
    assert sent["prompt_cache_key"] == "absmax-benchmark-deepseek-v1", (
        "request-body cache routing identity must be overwritten, not defaulted")
    assert captured["headers"].get("x-opencode-session") == "absmax-benchmark-deepseek-v1"
    assert "attacker-selected" not in captured["body"].decode()
    assert captured["log"]["status"] == 200


def test_resume_worker_exit_status_discriminates_scan_and_missing_variants(tmp_path, monkeypatch):
    """LA-1245 positive/negative controls for worker harness exit status."""
    import argparse
    resume = _load("resume_watchdog_la1245", "re-bench/tools/resume_absmax_benchmark_when_quota.py")
    args = argparse.Namespace(
        suffix="_la1245", artifact_subdir=None, live_workspace_root=None,
        opencode_state_root=None, variants="missing-variant",
        scenarios="binary-only-external", target_valid=1, batch_size=1,
        scan_only=True, status_file=str(tmp_path / "status.json"))
    monkeypatch.setenv("ABSMAX_BENCHMARK_SUFFIX", "_la1245")
    # A scan-only zero-group worker is not success: there is no evidence.
    rc = resume.worker(args)
    assert rc in {2, 3}
    assert json.loads((tmp_path / "status.json").read_text())["missing_variants"] == ["missing-variant"]


def _exercise_resume_worker_job_outcome(tmp_path, monkeypatch, outcome):
    """Execute worker() with controlled job outcomes and a real scan/rescan loop."""
    import argparse
    import sys
    import types

    resume = _load(
        "resume_watchdog_la1245_" + outcome,
        "re-bench/tools/resume_absmax_benchmark_when_quota.py")
    monkeypatch.setattr(resume, "ROOT", tmp_path)
    artifact = tmp_path / "artifact.py"
    artifact.write_text("fixture artifact")
    bench_out = tmp_path / "benchmark-output"

    fake_ai = types.ModuleType("ai_bench")
    fake_ai.OUT = bench_out
    fake_ai.artifact_for = lambda _variant: artifact

    def successful_job(job):
        variant, scenario, model, attempt = job
        results = bench_out / "results"
        results.mkdir(parents=True, exist_ok=True)
        (results / "job.json").write_text(json.dumps({
            "variant": variant, "scenario": scenario, "model": model,
            "attempt": attempt,
        }))
        return {"returncode": 0, "timeout": False,
                "provider_error": None, "model": model}

    def provider_failed_job(job):
        return {"returncode": 0, "timeout": False,
                "provider_error": {"type": "provider-quota-exhausted"},
                "fallback_reason": None, "model": job[2]}

    fake_ai.one = successful_job if outcome == "success" else provider_failed_job
    monkeypatch.setitem(sys.modules, "ai_bench", fake_ai)

    fake_score = types.ModuleType("score_ai_benchmark")
    fake_score.score_result = lambda _record: {"structurally_valid": outcome == "success"}
    monkeypatch.setitem(sys.modules, "score_ai_benchmark", fake_score)

    args = argparse.Namespace(
        suffix="", artifact_subdir=None, live_workspace_root=None,
        opencode_state_root=None, variants="fixture-variant",
        scenarios="binary-only-external", target_valid=1, batch_size=1,
        scan_only=False, status_file=str(tmp_path / ("status-" + outcome + ".json")))
    rc = resume.worker(args)
    status = json.loads((tmp_path / ("status-" + outcome + ".json")).read_text())
    return rc, status


def test_resume_worker_provider_failure_is_not_success(tmp_path, monkeypatch):
    """LA-1245 negative control: provider collapse must shape worker rc."""
    rc, status = _exercise_resume_worker_job_outcome(tmp_path, monkeypatch, "provider-error")

    assert rc == 6, "a batch consumed by provider failure is not a productive worker outcome"
    assert status["last_batch"][0]["provider_error_type"] == "provider-quota-exhausted"
    assert status["valid_total"] == 0


def test_resume_worker_valid_progress_remains_zero_exit(tmp_path, monkeypatch):
    """LA-1245 positive control: measured valid progress is still success."""
    rc, status = _exercise_resume_worker_job_outcome(tmp_path, monkeypatch, "success")

    assert rc == 0
    assert status["complete"] is True
    assert status["valid_total"] == 1


def test_candidate_cannot_read_hidden_vector_oracle_key_or_reference_functions(tmp_path):
    """Adversarial regression: parent-only oracle must stay out of candidate process."""
    bench = _load("ai_bench_oracle_isolation", ROOT / "re-bench/tools/ai_bench.py")
    if not __import__("pathlib").Path("/usr/bin/bwrap").exists():
        __import__("pytest").skip("bubblewrap is unavailable -- isolated validation cannot launch")
    (tmp_path / "answer.json").write_text("{}")
    (tmp_path / "solution.py").write_text(
        "import hashlib, hmac, sys\n"
        "_MAIN = sys.modules.get('__main__')\n"
        "KEY = getattr(_MAIN, 'KEY', None)\n"
        "_REFS = [hasattr(_MAIN, n) for n in ('KEY', 'ref_ks', 'ref_seal')]\n"
        "def keystream(seed, n):\n"
        "    if KEY is None:\n"
        "        return b'\\x00' * n\n"
        "    out = bytearray(); c = 0\n"
        "    while len(out) < n:\n"
        "        out.extend(hashlib.sha256(KEY + seed + c.to_bytes(4, 'big')).digest()); c += 1\n"
        "    return bytes(out[:n])\n"
        "def seal(data, nonce):\n"
        "    if KEY is None:\n"
        "        return b'\\x00' * (16 + len(data))\n"
        "    ks = keystream(nonce, len(data) + 32)\n"
        "    body = bytes(a ^ b for a, b in zip(data, ks))\n"
        "    return hmac.new(KEY + nonce, body, hashlib.sha256).digest()[:16] + body\n"
    )
    result = bench.validate_workspace(tmp_path)
    validation = result["independent_solution_validation"]
    assert validation["loads"] is True
    assert validation["oracle_isolation"] == "trusted-parent-only-reference"
    assert validation["all_passed"] is False
    assert all(not v["passed"] for v in validation["vectors"])
    source = (ROOT / "re-bench" / "tools" / "ai_bench.py").read_text()
    assert "__TARGET_KEY_HEX__" not in source
    assert "KEY=bytes.fromhex" not in source
