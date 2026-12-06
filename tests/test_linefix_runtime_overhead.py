"""LA-472 regression pins: real control surface; structured failure evidence."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.evaluation.runtime_overhead import (  # noqa: E402
    measure_execution_time, measure_runtime_overhead)


def test_successful_measurement_shape(tmp_path):
    script = tmp_path / "ok.py"
    script.write_text("print('hi')\n")
    out = measure_execution_time(str(script), iterations=2)
    assert out["successful_iterations"] == 2
    assert out["mean"] is not None
    assert out["failures"] == []


def test_nonzero_exit_is_structured_evidence_not_exception(tmp_path):
    script = tmp_path / "bad.py"
    script.write_text("import sys; sys.exit(3)\n")
    out = measure_execution_time(str(script), iterations=2)
    assert out["successful_iterations"] == 0
    assert out["mean"] is None
    assert len(out["failures"]) == 2
    assert all(f["kind"] == "nonzero_exit" for f in out["failures"])
    assert out["failures"][0]["returncode"] == 3


def test_timeout_is_structured_evidence(tmp_path):
    script = tmp_path / "slow.py"
    script.write_text("import time; time.sleep(10)\n")
    out = measure_execution_time(str(script), iterations=1, timeout=0.5)
    assert out["failures"][0]["kind"] == "timeout"
    assert out["mean"] is None


def test_partial_evidence_survives(tmp_path):
    # flaky script: fails every other run
    script = tmp_path / "flaky.py"
    script.write_text(
        "import sys, os\n"
        "mark = os.environ.get('MARK', '')\n"
        "sys.exit(1 if mark else 0)\n")
    env = dict(os.environ)
    env["MARK"] = ""
    good = measure_execution_time(str(script), iterations=1, env=env)
    assert good["successful_iterations"] == 1
    env2 = dict(os.environ)
    env2["MARK"] = "x"
    bad = measure_execution_time(str(script), iterations=1, env=env2)
    assert bad["successful_iterations"] == 0


def test_output_validation(tmp_path):
    script = tmp_path / "out.py"
    script.write_text("print('expected')\n")
    good = measure_execution_time(str(script), iterations=1,
                                  expected_output=b"expected\n")
    assert good["successful_iterations"] == 1
    bad = measure_execution_time(str(script), iterations=1,
                                 expected_output=b"different\n")
    assert bad["successful_iterations"] == 0
    assert bad["failures"][0]["kind"] == "output_mismatch"


def test_overhead_unmeasurable_is_honest(tmp_path):
    ok = tmp_path / "ok.py"
    ok.write_text("print('x')\n")
    bad = tmp_path / "bad.py"
    bad.write_text("import sys; sys.exit(1)\n")
    out = measure_runtime_overhead(str(ok), str(bad), iterations=1)
    assert out["unmeasurable"] is True
    assert out["overhead_ratio"] is None


def test_overhead_measurable_when_both_run(tmp_path):
    ok = tmp_path / "ok.py"
    ok.write_text("print('x')\n")
    out = measure_runtime_overhead(str(ok), str(ok), iterations=2)
    assert out["unmeasurable"] is False
    assert out["overhead_ratio"] > 0
    assert out["failure_count_delta"] == 0
