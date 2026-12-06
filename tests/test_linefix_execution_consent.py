"""LA-514 regression pins: report-driven artifact execution requires
explicit consent, and consented measurement uses controlled cwd/env/stdin
with an honest non-sandbox boundary."""

import json
import os

import pytest

from scripts.evaluation.runtime_overhead import measure_execution_time
from scripts.evaluation.unified_report import generate_evaluation_report


def _write_artifact(path, sentinel):
    path.write_text(
        "from pathlib import Path\n"
        f"Path({str(sentinel)!r}).write_text('executed', encoding='utf-8')\n",
        encoding="utf-8")
    return str(path)


def test_report_binary_paths_do_not_execute_without_explicit_consent(tmp_path):
    sentinel = tmp_path / "artifact-ran"
    artifact = _write_artifact(tmp_path / "artifact.py", sentinel)
    out_path = tmp_path / "report.json"

    report = generate_evaluation_report(
        obfuscated_source_path=artifact,
        original_source_path=artifact,
        unprotected_binary_path=artifact,
        protected_binary_path=artifact,
        output_path=str(out_path),
    )

    assert not sentinel.exists(), "merely supplying binary paths must never execute them"
    runtime = report["metrics"]["runtime_overhead"]
    assert runtime["status"] == "skipped"
    assert runtime["reason"] == "execution_requires_explicit_consent"
    assert report["execution"]["allow_execution"] is False
    assert "not_a_sandbox" in report["execution"]
    passive = report["metrics"]["binary_size_overhead"]
    assert passive["status"] == "measured", "positive control: passive file metrics still work without consent"
    persisted = json.loads(out_path.read_text(encoding="utf-8"))
    assert persisted["execution"]["allow_execution"] is False


def test_execution_consent_must_be_explicit_boolean(tmp_path):
    artifact = tmp_path / "artifact.py"
    artifact.write_text("print('x')\n", encoding="utf-8")
    with pytest.raises(TypeError, match="explicit boolean consent"):
        generate_evaluation_report(
            obfuscated_source_path=str(artifact),
            original_source_path=str(artifact),
            unprotected_binary_path=str(artifact),
            protected_binary_path=str(artifact),
            output_path=str(tmp_path / "report.json"),
            allow_execution="yes",
        )


def test_report_explicit_consent_executes_and_records_boundary(tmp_path):
    sentinel = tmp_path / "artifact-ran"
    artifact = _write_artifact(tmp_path / "artifact.py", sentinel)

    report = generate_evaluation_report(
        obfuscated_source_path=artifact,
        original_source_path=artifact,
        unprotected_binary_path=artifact,
        protected_binary_path=artifact,
        output_path=str(tmp_path / "report.json"),
        allow_execution=True,
    )

    assert sentinel.exists(), "positive control: explicit consent permits measurement execution"
    runtime = report["metrics"]["runtime_overhead"]
    assert runtime["status"] == "measured"
    boundary = runtime["runtime_overhead"]["execution_boundary"]
    assert boundary["environment"] == "restricted non-secret environment"
    assert boundary["stdin"] == "closed empty input"
    assert boundary["cwd"] == "fresh empty temporary directory per iteration"
    assert "no filesystem, network, seccomp, or privilege isolation" in boundary["not_a_sandbox"]


def test_measurement_environment_is_scrubbed_unless_caller_explicitly_supplies_one(tmp_path, monkeypatch):
    script = tmp_path / "env_probe.py"
    script.write_text(
        "import os, sys\n"
        "sys.exit(0 if os.environ.get('LA514_SECRET') is None else 7)\n",
        encoding="utf-8")
    monkeypatch.setenv("LA514_SECRET", "must-not-inherit")

    default_result = measure_execution_time(str(script), iterations=1)
    assert default_result["successful_iterations"] == 1, "restricted default must hide user-session secrets"

    explicit = dict(os.environ)
    explicit_result = measure_execution_time(str(script), iterations=1, env=explicit)
    assert explicit_result["successful_iterations"] == 0
    assert explicit_result["failures"][0]["returncode"] == 7, (
        "positive control: a deliberate caller-supplied environment is still honored"
    )


def test_measurement_stdin_closed_by_default_and_controlled_input_works(tmp_path):
    script = tmp_path / "stdin_probe.py"
    script.write_text("import sys\nprint(len(sys.stdin.read()))\n", encoding="utf-8")

    closed = measure_execution_time(str(script), iterations=1, expected_output=b"0\n")
    assert closed["successful_iterations"] == 1
    supplied = measure_execution_time(
        str(script), iterations=1, input_data=b"abc", expected_output=b"3\n")
    assert supplied["successful_iterations"] == 1, "positive control: explicit input_data remains functional"


def test_each_iteration_gets_a_fresh_empty_cwd(tmp_path):
    sentinel = tmp_path / "cwds.txt"
    script = tmp_path / "cwd_probe.py"
    script.write_text(
        "import os\n"
        f"open({str(sentinel)!r}, 'a', encoding='utf-8').write(os.getcwd() + '\\n')\n",
        encoding="utf-8")

    result = measure_execution_time(str(script), iterations=2)
    assert result["successful_iterations"] == 2
    cwds = sentinel.read_text(encoding="utf-8").splitlines()
    assert len(cwds) == 2
    assert len(set(cwds)) == 2, "each iteration must receive a fresh temporary working directory"
    assert all(cwd != os.getcwd() for cwd in cwds)
    assert all("nx-runtime-measure-" in cwd for cwd in cwds)


def test_relative_artifact_paths_still_execute_from_isolated_cwd(tmp_path, monkeypatch):
    script = tmp_path / "relative_probe.py"
    script.write_text("print('relative-ok')\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    result = measure_execution_time(
        "relative_probe.py", iterations=1, expected_output=b"relative-ok\n")
    assert result["successful_iterations"] == 1


def test_timeout_reports_process_group_kill(tmp_path):
    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(10)\n", encoding="utf-8")
    result = measure_execution_time(str(script), iterations=1, timeout=0.25)
    assert result["successful_iterations"] == 0
    assert result["failures"][0]["kind"] == "timeout"
    assert result["failures"][0]["process_group_killed"] is True
    assert result["execution_boundary"]["process_group_kill_on_timeout"] is True
