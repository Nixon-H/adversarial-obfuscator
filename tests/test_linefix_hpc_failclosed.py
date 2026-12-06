"""LA-280 regression pins: HPC validation failures must trip the
error-count gate — a requested validation pass cannot fail completely
while the build exits successfully."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_failure_logs_error():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage18_hpc.py")).read()
    assert 'log("ERROR", f"  {test}: FAIL")' in src
    assert 'log("ERROR", f"  {test}: error: {e}")' in src
    assert 'log("HPC", f"  {test}: FAIL")' not in src


def test_success_path_unchanged():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage18_hpc.py")).read()
    assert 'log("HPC", f"  {test}: ok")' in src
