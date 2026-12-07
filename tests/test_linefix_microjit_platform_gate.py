"""LA-1599 pins: raw x86-64 execution tests require an explicit host gate.

The MicroJIT execution worker is meaningful only on x86-64 hosts using the
System V AMD64 calling convention and capable of executing mmap'd memory.
Those hosts must still fail loudly when the worker fails; every other host
must skip as inapplicable before any machine code is attempted.
"""

import importlib.util
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MICROJIT_TEST_PATH = os.path.join(ROOT, "tests", "test_microjit.py")


@pytest.fixture(scope="module")
def microjit_test_module():
    spec = importlib.util.spec_from_file_location(
        "microjit_execution_gate_test_module", MICROJIT_TEST_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_non_x86_architecture_is_inapplicable_before_probe(microjit_test_module):
    def forbidden_probe(*args, **kwargs):
        raise AssertionError("the executable-memory probe must not run")

    reason = microjit_test_module._microjit_execution_inapplicability_reason(
        machine_name="aarch64",
        platform_name="linux",
        probe_runner=forbidden_probe,
    )
    assert reason is not None
    assert "inapplicable" in reason
    assert "aarch64" in reason


def test_non_systemv_x86_64_platform_is_inapplicable_before_probe(microjit_test_module):
    def forbidden_probe(*args, **kwargs):
        raise AssertionError("the executable-memory probe must not run")

    reason = microjit_test_module._microjit_execution_inapplicability_reason(
        machine_name="AMD64",
        platform_name="win32",
        probe_runner=forbidden_probe,
    )
    assert reason is not None
    assert "System V AMD64" in reason
    assert "win32" in reason


def test_executable_memory_probe_failure_is_inapplicable(microjit_test_module):
    def failed_probe(command, **kwargs):
        assert command[1] == "-c"
        assert command[2] == microjit_test_module._MICROJIT_EXECUTABLE_MEMORY_PROBE
        return subprocess.CompletedProcess(
            command, -11, stdout="", stderr="Segmentation fault")

    reason = microjit_test_module._microjit_execution_inapplicability_reason(
        machine_name="x86_64",
        platform_name="linux",
        probe_runner=failed_probe,
    )
    assert reason is not None
    assert "executable-memory probe failed" in reason
    assert "-11" in reason


def test_successful_probe_makes_execution_applicable(microjit_test_module):
    invocations = []

    def successful_probe(command, **kwargs):
        invocations.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    reason = microjit_test_module._microjit_execution_inapplicability_reason(
        machine_name="x86_64",
        platform_name="linux",
        probe_runner=successful_probe,
    )
    assert reason is None
    assert len(invocations) == 1
    assert invocations[0][0][2] == microjit_test_module._MICROJIT_EXECUTABLE_MEMORY_PROBE


def test_inapplicable_host_skips_before_worker_started(microjit_test_module, monkeypatch):
    monkeypatch.setattr(
        microjit_test_module,
        "_microjit_execution_inapplicability_reason",
        lambda: "synthetic inapplicable host",
    )

    def forbidden_worker():
        raise AssertionError("raw machine-code worker must not start")

    monkeypatch.setattr(
        microjit_test_module, "_run_microjit_execution_worker", forbidden_worker)

    with pytest.raises(pytest.skip.Exception):
        microjit_test_module.test_microjit_layouts_and_scheduler_execute_across_many_seeds()


def test_worker_failure_still_fails_after_host_is_applicable(
        microjit_test_module, monkeypatch):
    monkeypatch.setattr(
        microjit_test_module, "_microjit_execution_inapplicability_reason", lambda: None)

    def failed_worker():
        return subprocess.CompletedProcess(
            ["worker"], 1, stdout="", stderr="microjit output mismatch")

    monkeypatch.setattr(
        microjit_test_module, "_run_microjit_execution_worker", failed_worker)

    with pytest.raises(AssertionError) as excinfo:
        microjit_test_module.test_microjit_layouts_and_scheduler_execute_across_many_seeds()
    assert "microjit output mismatch" in str(excinfo.value)


def test_worker_success_remains_a_positive_control(microjit_test_module, monkeypatch):
    monkeypatch.setattr(
        microjit_test_module, "_microjit_execution_inapplicability_reason", lambda: None)
    monkeypatch.setattr(
        microjit_test_module,
        "_run_microjit_execution_worker",
        lambda: subprocess.CompletedProcess(["worker"], 0, stdout="", stderr=""),
    )

    microjit_test_module.test_microjit_layouts_and_scheduler_execute_across_many_seeds()
