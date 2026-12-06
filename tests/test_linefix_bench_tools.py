"""LA-1139/LA-1141: watcher deadline/liveness and shard isolation.

LA-1139: the post-benchmark watcher looped until the report appeared --
no deadline, no liveness distinction, so final processing could block
forever.  It now has a hard deadline and a producer-staleness verdict,
each writing the failure verdict JSON and exiting distinctly.

LA-1141: the targeted shard's setdefault let stale inherited roots
override the isolated comparison paths.  A mismatched pre-set root now
fails closed with the remedy instead of contaminating benchmark state.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCH = os.path.join(ROOT, "re-bench", "tools", "post_benchmark_finalizer_watch.py")
SHARD = os.path.join(ROOT, "re-bench", "tools", "run_prefix_targeted_shard.py")
REPORT = os.path.join(ROOT, "re-bench", "ABSOLUTE_MAXIMUM_RAW_RESULTS",
                      "ai_benchmark", "final_completion_report.json")
VERDICT = os.path.join(ROOT, "re-bench", "ABSOLUTE_MAXIMUM_RAW_RESULTS",
                       "ai_benchmark", "post_completion_processing.json")


def test_watcher_deadline_exits_with_verdict():
    if os.path.exists(REPORT):
        import pytest
        pytest.skip("completion report already exists in this tree")
    if os.path.exists(VERDICT):
        os.unlink(VERDICT)
    env = dict(os.environ, ABSMAX_FINALIZER_DEADLINE_S="0.5")
    proc = subprocess.run([sys.executable, WATCH], capture_output=True,
                          text=True, timeout=120, env=env)
    assert proc.returncode == 2, proc.stdout[-200:] + proc.stderr[-200:]
    verdict = json.loads(proc.stdout.strip().splitlines()[-1])
    assert verdict["post_completion"] == "aborted"
    assert "deadline" in verdict["reason"]
    assert os.path.exists(VERDICT), \
        "the failure verdict must be written where automation reads it"
    os.unlink(VERDICT)


def test_shard_refuses_stale_inherited_roots():
    env = dict(os.environ,
               ABSMAX_BENCHMARK_SUFFIX="_prefix_xor_comparison",
               ABSMAX_ARTIFACT_SUBDIR="pre_fix",
               ABSMAX_LIVE_WORKSPACE_ROOT="/tmp/some-unrelated-workspace")
    proc = subprocess.run([sys.executable, SHARD, "absolute"],
                          capture_output=True, text=True, timeout=60, env=env)
    assert proc.returncode != 0
    assert "isolated root" in proc.stderr + proc.stdout, \
        "a stale inherited root must fail closed, not silently win"
    assert "some-unrelated-workspace" in proc.stderr + proc.stdout


def test_shard_accepts_correct_or_unset_roots():
    env = dict(os.environ,
               ABSMAX_BENCHMARK_SUFFIX="_prefix_xor_comparison",
               ABSMAX_ARTIFACT_SUBDIR="pre_fix",
               ABSMAX_LIVE_WORKSPACE_ROOT="/home/nixon/absmax-ai-workspaces-prefix-xor-comparison",
               ABSMAX_OPENCODE_STATE_ROOT="/home/nixon/absmax-opencode-state-prefix-xor-comparison")
    # correct roots pass the guard; the shard then exits later for other
    # reasons (no variant arg here) -- the contamination error must NOT fire
    proc = subprocess.run([sys.executable, SHARD],
                          capture_output=True, text=True, timeout=60, env=env)
    assert "isolated root" not in proc.stderr + proc.stdout
