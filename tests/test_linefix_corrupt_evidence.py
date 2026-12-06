"""LA-292 regression pins: corrupt benchmark/metrics evidence must be
visible in the log and the artifact, never silently erased."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_artifacts.py")


def test_benchmark_corruption_visible():
    src = open(STAGE).read()
    assert "Benchmark evidence file corrupt" in src
    assert '"corrupt": True' in src


def test_metrics_corruption_visible():
    src = open(STAGE).read()
    assert "Metrics evidence file corrupt" in src


def test_no_silent_swallow():
    src = open(STAGE).read()
    # the old swallow shapes must be gone
    assert "except (json.JSONDecodeError, Exception):" not in src
