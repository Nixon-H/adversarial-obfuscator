"""LA-322/326/333/336 regression pins: benchmark hygiene and unit correctness."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ---- LA-322: AI-only cost is one run fee, not hours x run fee ----

def test_la322_ai_only_cost_is_single_run_fee():
    from scripts.benchmark.hybrid_bench import HybridBenchmark, AI_TOOL_COST_PER_RUN
    bench = HybridBenchmark()
    # Drive complexity high enough that ai_only_time exceeds 1 hour
    # measurably; the cost must STILL be exactly one run fee.
    metrics = {
        "cfg_entropy": 4.0,
        "cyclomatic_complexity": 5.0,
        "protected_opaque_predicates": 10,
        "protected_mba_depth": 6,
        "fragment_count": 8,
        "vm_instructions": 500,
    }
    result = bench.estimate(metrics)
    ai = result["ai_only"]
    assert ai["time_estimate"] > 1.0, "fixture must exercise multi-hour analysis"
    assert ai["cost_estimate"] == round(AI_TOOL_COST_PER_RUN, 2), (
        "a single AI-only analysis is ONE run regardless of elapsed hours; "
        f"got {ai['cost_estimate']} for {ai['time_estimate']}h")
    # And it must NOT be the hours-times-fee product the old code emitted.
    assert ai["cost_estimate"] != round(ai["time_estimate"] * AI_TOOL_COST_PER_RUN, 2)


def test_la322_hybrid_cost_still_counts_ai_phases():
    from scripts.benchmark.hybrid_bench import HybridBenchmark, AI_TOOL_COST_PER_RUN
    bench = HybridBenchmark()
    result = bench.estimate({"cfg_entropy": 1.5})
    # The hybrid path charges per AI phase run plus analyst labour; both
    # components must remain positive and the total is their sum.
    assert result["cost_estimate"] >= 2 * AI_TOOL_COST_PER_RUN


# ---- LA-326: probe temp files are cleaned even on failure ----

def test_la326_static_probe_leaves_no_temp_files(monkeypatch):
    import scripts.benchmark.ai_eval as ai_eval
    created = []
    real_ntf = tempfile.NamedTemporaryFile

    class TrackingNTF:
        def __init__(self, *a, **kw):
            self._f = real_ntf(*a, **kw)
            created.append(self._f.name)

        def __enter__(self):
            return self._f.__enter__()

        def __exit__(self, *exc):
            return self._f.__exit__(*exc)

    monkeypatch.setattr(ai_eval.tempfile, "NamedTemporaryFile", TrackingNTF)
    monkeypatch.setattr(ai_eval, "_shutil_which", lambda tool: "/usr/bin/" + tool)

    def exploding_run(*a, **kw):
        raise ai_eval.subprocess.TimeoutExpired(cmd="x", timeout=30)

    monkeypatch.setattr(ai_eval.subprocess, "run", exploding_run)
    ai_eval.measure_static_analysis_resistance("print('hello')\n")
    assert created, "fixture must have created probe files"
    for path in created:
        assert not os.path.exists(path), f"probe file leaked on timeout path: {path}"


def test_la326_decompiler_probe_leaves_no_temp_files(monkeypatch):
    import scripts.benchmark.ai_eval as ai_eval
    created = []
    real_ntf = tempfile.NamedTemporaryFile

    class TrackingNTF:
        def __init__(self, *a, **kw):
            self._f = real_ntf(*a, **kw)
            created.append(self._f.name)

        def __enter__(self):
            return self._f.__enter__()

        def __exit__(self, *exc):
            return self._f.__exit__(*exc)

    monkeypatch.setattr(ai_eval.tempfile, "NamedTemporaryFile", TrackingNTF)
    monkeypatch.setattr(ai_eval, "_shutil_which", lambda tool: "/usr/bin/" + tool)

    def exploding_run(*a, **kw):
        raise RuntimeError("decompiler crashed")

    monkeypatch.setattr(ai_eval.subprocess, "run", exploding_run)
    ai_eval.measure_decompilation_resistance("x = 1\n")
    assert created, "fixture must have created probe files"
    for path in created:
        assert not os.path.exists(path), f"decompiler probe file leaked: {path}"


# ---- LA-333: grep with omitted path searches the sandbox workspace ----

def test_la333_grep_default_path_searches_workspace(tmp_path):
    from scripts.benchmark.kern_agent_bench import ReadOnlyWorkspace
    (tmp_path / "alpha.py").write_text("needle_token here\n", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "beta.txt").write_text("another needle_token line\n", encoding="utf-8")
    ws = ReadOnlyWorkspace(tmp_path)
    out = ws.grep("needle_token")  # no path argument at all
    assert "alpha.py" in out and "beta.txt" in out, (
        f"omitted path must search the whole workspace, got: {out}")
    assert "not a file" not in out


def test_la333_grep_file_target_unchanged(tmp_path):
    from scripts.benchmark.kern_agent_bench import ReadOnlyWorkspace
    (tmp_path / "alpha.py").write_text("needle_token here\n", encoding="utf-8")
    ws = ReadOnlyWorkspace(tmp_path)
    out = ws.grep("needle_token", "alpha.py")
    assert "1: needle_token here" in out
    out_none = ws.grep("absent_token", "alpha.py")
    assert "no literal matches" in out_none


def test_la333_grep_no_match_directory_reports_count(tmp_path):
    from scripts.benchmark.kern_agent_bench import ReadOnlyWorkspace
    (tmp_path / "alpha.py").write_text("nothing relevant\n", encoding="utf-8")
    ws = ReadOnlyWorkspace(tmp_path)
    out = ws.grep("zz_missing")
    assert "no literal matches" in out
    assert "1 file(s)" in out


# ---- LA-336: native build dirs are tracked and swept ----

def test_la336_build_dir_release_removes_tree(tmp_path):
    from scripts.benchmark.lowering_perf import (
        _track_native_build_dir, _release_native_build_dir, _NATIVE_BUILD_DIRS,
    )
    victim = tempfile.mkdtemp(prefix="nxknative_test_", dir=tmp_path)
    with open(os.path.join(victim, "payload.bin"), "w") as fh:
        fh.write("x")
    _track_native_build_dir(victim)
    assert victim in _NATIVE_BUILD_DIRS
    _release_native_build_dir(victim)
    assert not os.path.exists(victim), "release must remove the build tree"
    assert victim not in _NATIVE_BUILD_DIRS


def test_la336_sweep_empties_tracking_list(tmp_path):
    from scripts.benchmark.lowering_perf import (
        _track_native_build_dir, _sweep_native_build_dirs, _NATIVE_BUILD_DIRS,
    )
    victims = [tempfile.mkdtemp(prefix="nxknative_test_", dir=tmp_path) for _ in range(2)]
    for v in victims:
        _track_native_build_dir(v)
    _sweep_native_build_dirs()
    for v in victims:
        assert not os.path.exists(v)
    assert not [d for d in _NATIVE_BUILD_DIRS if d.startswith(str(tmp_path))]


def test_la336_failed_build_also_releases(tmp_path):
    # The failure path inside _load_native_module must release the dir too:
    # pin the release primitive rather than the full cython toolchain lane.
    from scripts.benchmark.lowering_perf import _release_native_build_dir
    victim = tempfile.mkdtemp(prefix="nxknative_test_", dir=tmp_path)
    _release_native_build_dir(victim)  # untracked path: still removed, no raise
    assert not os.path.exists(victim)
