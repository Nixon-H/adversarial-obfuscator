"""LA-513 regression pins: artifact-format-aware execution."""
import subprocess
import sys

sys.path.insert(0, ".")
from scripts.evaluation.runtime_overhead import measure_execution_time, _artifact_command


def test_la513_native_binary_runs_directly(tmp_path):
    src_c = tmp_path / "t.c"
    src_c.write_text("int main(){return 0;}\n")
    exe = tmp_path / "t"
    r = subprocess.run(["gcc", str(src_c), "-o", str(exe)], capture_output=True)
    if r.returncode != 0:
        import pytest
        pytest.skip("gcc unavailable")
    assert _artifact_command(str(exe)) == [str(exe)]


def test_la513_native_binary_measured(tmp_path):
    src_c = tmp_path / "t.c"
    src_c.write_text("int main(){return 0;}\n")
    exe = tmp_path / "t"
    r = subprocess.run(["gcc", str(src_c), "-o", str(exe)], capture_output=True)
    if r.returncode != 0:
        import pytest
        pytest.skip("gcc unavailable")
    res = measure_execution_time(str(exe), iterations=2)
    assert res["successful_iterations"] == 2, "native binary must execute and measure, not error"
    assert len(res["failures"]) == 0


def test_la513_python_positive_control(tmp_path):
    py = tmp_path / "s.py"
    py.write_text("print(1)\n")
    assert _artifact_command(str(py)) == [sys.executable, str(py)]
    res = measure_execution_time(str(py), iterations=1)
    assert res["successful_iterations"] == 1


def test_la513_command_selection_logic():
    src = open("scripts/evaluation/runtime_overhead.py").read()
    assert "_artifact_command" in src
    fn = src[src.index("def measure_execution_time"):]
    direct = "cmd = [sys.executable, script_path]"
    assert direct not in fn, "hardcoded interpreter command must be gone"
