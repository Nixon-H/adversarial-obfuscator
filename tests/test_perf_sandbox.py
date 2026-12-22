"""Regression tests for the read-only measurement sandbox.

Pins the properties the sandbox exists to guarantee:

  (a) a snapshot is frozen against writes, and a snapshot that is NOT
      frozen (root, or a thawed tree) is a hard error rather than a
      warning -- measuring from a writable tree produces evidence
      nobody can reproduce;
  (b) post-run verification detects a mutation of the snapshot or of
      the source include set;
  (c) the measurement primitive attributes wall time, CPU time and
      peak RSS to one child, reports non-zero exits, and kills a
      workload that exceeds its timeout;
  (d) the child environment is built from nothing, so no inherited
      variable can change what is measured;
  (e) every declared workload resolves to files inside the snapshot
      and writes only into the scratch directory.

Python 3.10 compatible: no match statements, no X | Y annotations.
"""
import json
import os
import signal
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.perf_sandbox import measure, report, run, snapshot as snap, workloads  # noqa: E402

IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


def _git(cwd, *args):
    subprocess.run(("git",) + args, cwd=cwd, check=True, capture_output=True)


@pytest.fixture()
def tiny_repo(tmp_path):
    """A throwaway git checkout: snapshotting the real tree is not the unit."""
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "mod.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "src" / "tool.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(root / "src" / "tool.sh", 0o755)
    (root / "ignored").mkdir()
    (root / "ignored" / "big.bin").write_text("x", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "test")
    _git(root, "add", "src", "ignored")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _build(tiny_repo, tmp_path, includes=("src",)):
    return snap.build_snapshot(str(tiny_repo), str(tmp_path / "snapshot"),
                               include_paths=includes)


def test_snapshot_copies_only_the_include_set(tiny_repo, tmp_path):
    shot = _build(tiny_repo, tmp_path)
    try:
        assert shot.file_count == 2
        assert os.path.isfile(os.path.join(shot.path, "src", "mod.py"))
        assert not os.path.exists(os.path.join(shot.path, "ignored"))
        assert os.access(os.path.join(shot.path, "src", "tool.sh"), os.X_OK)
        assert shot.digest == shot.source_digest
    finally:
        snap.release_snapshot(shot)


@pytest.mark.skipif(IS_ROOT, reason="write bits are advisory for root")
def test_snapshot_is_frozen_against_writes(tiny_repo, tmp_path):
    shot = _build(tiny_repo, tmp_path)
    try:
        with pytest.raises(OSError):
            open(os.path.join(shot.path, "src", "mod.py"), "w", encoding="utf-8")
        with pytest.raises(OSError):
            open(os.path.join(shot.path, "src", "new.py"), "w", encoding="utf-8")
        snap.assert_read_only(shot.path)
    finally:
        snap.release_snapshot(shot)


@pytest.mark.skipif(IS_ROOT, reason="write bits are advisory for root")
def test_precompile_ignores_operator_bytecode_settings(tiny_repo, tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONOPTIMIZE", "2")
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(tmp_path / "elsewhere"))
    monkeypatch.setattr(snap, "assert_read_only", lambda path: None)
    snapshot = _build(tiny_repo, tmp_path)
    try:
        cached = os.listdir(os.path.join(snapshot.path, "src", "__pycache__"))
        assert cached == ["mod.%s.pyc" % sys.implementation.cache_tag]
        assert not (tmp_path / "elsewhere").exists()
    finally:
        snap.release_snapshot(snapshot)


def test_writable_tree_is_rejected(tmp_path):
    tree = tmp_path / "writable"
    (tree / "sub").mkdir(parents=True)
    (tree / "sub" / "f.txt").write_text("data", encoding="utf-8")
    with pytest.raises(snap.ReadOnlyEnforcementError):
        snap.assert_read_only(str(tree))


def test_verify_detects_snapshot_mutation(tiny_repo, tmp_path):
    shot = _build(tiny_repo, tmp_path)
    try:
        snap.verify_snapshot(shot)
        victim = os.path.join(shot.path, "src", "mod.py")
        os.chmod(os.path.dirname(victim), 0o755)
        os.chmod(victim, 0o644)
        with open(victim, "a", encoding="utf-8") as fh:
            fh.write("MUTATED = True\n")
        with pytest.raises(snap.SnapshotError):
            snap.verify_snapshot(shot)
    finally:
        snap.release_snapshot(shot)


def test_verify_detects_source_mutation(tiny_repo, tmp_path):
    shot = _build(tiny_repo, tmp_path)
    try:
        with open(tiny_repo / "src" / "mod.py", "a", encoding="utf-8") as fh:
            fh.write("MUTATED = True\n")
        with pytest.raises(snap.SnapshotError):
            snap.verify_snapshot(shot)
    finally:
        snap.release_snapshot(shot)


def test_empty_include_set_is_an_error(tiny_repo, tmp_path):
    with pytest.raises(snap.SnapshotError):
        snap.build_snapshot(str(tiny_repo), str(tmp_path / "s2"),
                            include_paths=("does-not-exist",))


def _run(tmp_path, code, timeout=30.0):
    return measure.run_once(
        [sys.executable, "-c", code], str(tmp_path), {"PATH": "/usr/bin:/bin"},
        str(tmp_path / "out.txt"), str(tmp_path / "err.txt"), timeout)


def test_run_once_records_usage_and_output(tmp_path):
    sample = _run(tmp_path, "import sys; sys.stdout.write('hi'); x = [0] * 2_000_000")
    assert sample.ok
    assert sample.wall_ns > 0
    assert sample.user_ns + sample.sys_ns > 0
    assert sample.max_rss_kib > 1000  # a 2M-element list is tens of MiB
    assert (tmp_path / "out.txt").read_text(encoding="utf-8") == "hi"


def test_peak_rss_excludes_the_harness_footprint(tmp_path):
    ballast = bytearray(b"x" * (128 << 20))
    sample = _run(tmp_path, "pass")
    assert sample.ok
    assert sample.max_rss_kib < 64 * 1024, "harness memory leaked into the workload's peak"
    assert len(ballast) == 128 << 20


def test_peak_rss_unit_is_normalised_per_platform():
    assert measure._rss_kib(2048, "linux") == 2048
    assert measure._rss_kib(2048 * 1024, "darwin") == 2048


def test_run_once_reports_failure(tmp_path):
    sample = _run(tmp_path, "import sys; sys.exit(3)")
    assert not sample.ok
    assert sample.exit_code == 3
    assert not sample.timed_out


def test_run_once_kills_a_workload_that_overruns(tmp_path):
    sample = _run(tmp_path, "import time; time.sleep(60)", timeout=0.5)
    assert sample.timed_out
    assert not sample.ok
    assert sample.wall_ns < 30 * 10 ** 9


def test_cancelling_the_harness_stops_the_workload(tmp_path):
    pid_file = tmp_path / "workload.pid"
    workload = ("import os, time; open(%r, 'w').write(str(os.getpid()) + '\\n'); time.sleep(60)"
                % str(pid_file))
    harness = (
        "import sys; sys.path.insert(0, %r)\n"
        "from scripts.perf_sandbox.measure import run_once\n"
        "run_once([sys.executable, '-c', %r], %r, {}, %r, %r, 60.0)\n"
        % (ROOT, workload, str(tmp_path), str(tmp_path / "o"), str(tmp_path / "e")))
    proc = subprocess.Popen([sys.executable, "-c", harness], stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 30
        while not (pid_file.exists() and pid_file.read_text(encoding="utf-8").endswith("\n")):
            assert time.monotonic() < deadline, "workload never started"
            time.sleep(0.02)
        proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=30) != 0
    finally:
        proc.kill()
        proc.wait()
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text(encoding="utf-8")), 0)


def test_summarize_reports_median_and_dispersion():
    samples = [measure.Sample(wall_ns=n, user_ns=n // 2, sys_ns=n // 2,
                              max_rss_kib=1024, exit_code=0, signal_number=0,
                              timed_out=False)
               for n in (10 ** 6, 2 * 10 ** 6, 3 * 10 ** 6)]
    summary = measure.summarize(samples)
    assert summary["runs"] == 3 and summary["successful_runs"] == 3
    assert summary["wall_ms"]["median"] == pytest.approx(2.0)
    assert summary["wall_ms"]["min"] == pytest.approx(1.0)
    assert summary["wall_ms"]["relative_mad"] == pytest.approx(0.5)
    assert summary["max_rss_mib"]["median"] == pytest.approx(1.0)


def test_summarize_refuses_all_failed_runs():
    bad = [measure.Sample(wall_ns=1, user_ns=0, sys_ns=0, max_rss_kib=1,
                          exit_code=1, signal_number=0, timed_out=False)]
    with pytest.raises(measure.MeasurementError):
        measure.summarize(bad)


def test_measure_workload_verifies_after_every_run(tmp_path):
    calls = []
    result = measure.measure_workload(
        argv=[sys.executable, "-c", "pass"], cwd=str(tmp_path),
        env={"PATH": "/usr/bin:/bin"}, log_dir=str(tmp_path / "logs"),
        label="noop", repeats=2, warmups=1, timeout_s=30.0,
        after_each=lambda: calls.append(1))
    assert len(calls) == 3  # warmup included: a mutation must be caught where it happens
    assert result["status"] == "ok"
    assert len(result["samples"]) == 2 and len(result["warmup_samples"]) == 1


def test_measure_workload_flags_output_that_changes_between_repeats(tmp_path):
    result = measure.measure_workload(
        argv=[sys.executable, "-c", "import os; print(os.urandom(8).hex())"],
        cwd=str(tmp_path), env={"PATH": "/usr/bin:/bin"},
        log_dir=str(tmp_path / "logs"), label="random", repeats=2, warmups=0,
        timeout_s=30.0)
    assert result["stdout_consistent"] is False


def test_measure_workload_accepts_identical_output(tmp_path):
    result = measure.measure_workload(
        argv=[sys.executable, "-c", "print('same')"],
        cwd=str(tmp_path), env={"PATH": "/usr/bin:/bin"},
        log_dir=str(tmp_path / "logs"), label="same", repeats=2, warmups=0,
        timeout_s=30.0)
    assert result["stdout_consistent"] is True


def test_child_environment_is_built_from_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "leaked")
    monkeypatch.setenv("NIXON_LICENCE_KEY", "leaked")
    env = run._child_env("/snapshot", str(tmp_path))
    assert "AWS_SECRET_ACCESS_KEY" not in env
    assert "NIXON_LICENCE_KEY" not in env
    assert env["PYTHONHASHSEED"] == "0"
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert env["PYTHONPATH"] == "/snapshot"
    assert env["TMPDIR"].startswith(str(tmp_path))


def test_workloads_resolve_inside_snapshot_and_scratch():
    assert workloads.workload_names() == sorted(set(workloads.workload_names()),
                                                key=workloads.workload_names().index)
    for workload in workloads.WORKLOADS:
        argv = workload.argv("/usr/bin/python3", "/snapshot", "/scratch")
        assert argv[0] == "/usr/bin/python3"
        for part in argv[1:]:
            if part.startswith("/"):
                assert part.startswith(("/snapshot", "/scratch")), \
                    "%s escapes the sandbox: %s" % (workload.name, part)
        assert workload.default_repeats >= 1 and workload.timeout_s > 0


def test_workload_drivers_and_inputs_exist():
    for workload in workloads.WORKLOADS:
        for part in workload.argv(sys.executable, ROOT, "/scratch"):
            if part.startswith(ROOT) and part.endswith((".py",)):
                assert os.path.isfile(part), "missing workload input %s" % part


def test_unknown_workload_names_the_known_ones():
    with pytest.raises(KeyError) as excinfo:
        workloads.get_workload("not-a-workload")
    assert "import_pipeline" in str(excinfo.value)


def test_report_records_fingerprint_and_renders_rows(tiny_repo, tmp_path):
    shot = _build(tiny_repo, tmp_path)
    try:
        entry = {
            "name": "demo",
            "status": "ok",
            "summary": measure.summarize([
                measure.Sample(wall_ns=10 ** 6, user_ns=10 ** 6, sys_ns=0,
                               max_rss_kib=2048, exit_code=0, signal_number=0,
                               timed_out=False)]),
        }
        doc = report.build_report(shot, [entry])
        assert doc["schema_version"] == report.SCHEMA_VERSION
        assert doc["snapshot"]["digest"] == shot.digest
        assert doc["host"]["cpu_count"] == os.cpu_count()
        json.dumps(doc)  # the document must be serialisable as written
        text = report.render_markdown(doc)
        assert "`demo`" in text and shot.digest[:12] in text
    finally:
        snap.release_snapshot(shot)


def test_fingerprint_carries_no_operator_context(monkeypatch):
    monkeypatch.setenv("NIXON_LICENCE_KEY", "leaked")
    blob = json.dumps(report.host_fingerprint())
    assert "leaked" not in blob
    assert os.path.expanduser("~") not in blob


def test_stability_notes_flag_a_non_performance_governor():
    notes = report.stability_notes({
        "scaling_governors": ["powersave"], "cpu_boost": {}, "cpu_count": 8,
        "loadavg": {"1m": 0.0},
    })
    assert any("governor" in note for note in notes)


def test_default_output_directory_is_private_and_unpredictable(tmp_path, monkeypatch):
    monkeypatch.setattr(run.tempfile, "tempdir", str(tmp_path))
    first, second = run._default_out_dir(), run._default_out_dir()
    assert first != second
    assert os.path.dirname(first) == str(tmp_path)
    assert os.stat(first).st_mode & 0o077 == 0


def test_cli_lists_workloads(capsys):
    assert run.main(["--list"]) == 0
    out = capsys.readouterr().out
    for name in workloads.workload_names():
        assert name in out


def test_cli_rejects_an_unknown_workload(capsys):
    assert run.main(["--workload", "nope"]) == 2
    assert "unknown workload" in capsys.readouterr().err


@pytest.mark.skipif(IS_ROOT, reason="write bits are advisory for root")
def test_end_to_end_measurement_leaves_the_tree_untouched(tmp_path):
    """The whole path: freeze, measure, verify, report -- on the real tree."""
    out_dir = tmp_path / "out"
    before = snap.digest_paths(ROOT, snap.tracked_files(ROOT, snap.DEFAULT_INCLUDE_PATHS))
    rc = run.main(["--workload", "irgen_lower", "--repeats", "1", "--warmups", "0",
                   "--out", str(out_dir)])
    assert rc == 0
    after = snap.digest_paths(ROOT, snap.tracked_files(ROOT, snap.DEFAULT_INCLUDE_PATHS))
    assert before == after
    with open(out_dir / "results.json", encoding="utf-8") as fh:
        doc = json.load(fh)
    entry = doc["workloads"][0]
    assert entry["name"] == "irgen_lower" and entry["status"] == "ok"
    assert entry["summary"]["wall_ms"]["median"] > 0
    assert entry["summary"]["max_rss_mib"]["median"] > 0
    assert not os.path.exists(out_dir / "snapshot")  # released, not left frozen
    assert (out_dir / "results.md").is_file()
