"""
Tests for Hardware Research Integration (Items 125-129).

Deleted false assurance (see tests/test_no_dead_code.py):

* TestBranchEntangle and TestMulticoreEntangle ran `cargo test`
  filters against the archived branch_entangle / multicore_entangle
  Rust modules. Cargo exits 0 when a filter matches zero tests, so
  both tests passed while executing nothing.
* TestGpuHybrid asserted only `importlib.util.find_spec(...) is not
  None` — pure existence checks. Both modules are covered by real
  behavioral tests in tests/test_gpu_execution.py and
  tests/test_hybrid_protection.py, and importability is already
  enforced by test collection itself.
"""
import re
import subprocess
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

RUNTIME_DIR = os.path.join(os.path.dirname(__file__), "..", "runtime")


def _run_cargo_tests(filter_str, extra_args=()):
    """Run `cargo test --lib` with a filter and prove the filter matched.

    `cargo test` exits 0 even when the filter matches zero tests, so a
    bare returncode check is not evidence of anything. Parse the summary
    lines and require at least one executed test.
    """
    result = subprocess.run(
        ["cargo", "test", "--lib", *extra_args, "--", filter_str, "--nocapture"],
        cwd=RUNTIME_DIR, capture_output=True, text=True, timeout=60,
    )
    detail = (
        f"\n--- stdout tail ---\n{result.stdout[-1500:]}"
        f"\n--- stderr tail ---\n{result.stderr[-1500:]}"
    )
    assert result.returncode == 0, f"cargo test ({filter_str}) failed:{detail}"
    passed = sum(
        int(m.group(1))
        for m in re.finditer(r"test result: \w+\. (\d+) passed", result.stdout)
    )
    assert passed >= 1, (
        f"cargo filter {filter_str!r} matched zero tests — "
        f"a green run of nothing is not evidence:{detail}"
    )


class TestTee:
    """
    TestTee

    Positive test cases for tee.
    """
    def test_tee_partition(self):
        _run_cargo_tests("tee::tests")


def _sgx_sdk_available():
    """Check if Intel SGX SDK libraries are available for linking."""
    try:
        ld_flags = subprocess.run(
            ["ldconfig", "-p"], capture_output=True, text=True, timeout=5,
        )
        if "libsgx_urts" not in ld_flags.stdout:
            return False
        result = subprocess.run(
            ["cargo", "check", "--lib", "--features", "sgx"],
            cwd=RUNTIME_DIR, capture_output=True, text=True, timeout=60,
        )
        return result.returncode == 0
    except Exception:
        return False


class TestSgx:
    """
    TestSgx

    Positive test cases for sgx.
    """
    def test_sgx_available(self):
        if not _sgx_sdk_available():
            pytest.skip(
                "Intel SGX SDK not installed or the sgx feature does not "
                "compile on this system"
            )
        # NOTE: runtime/src/tee_sgx.rs is currently a pure FFI wrapper with
        # no #[test] functions of its own. The strengthened filter therefore
        # fails on SDK-equipped machines until the enclave wrapper grows real
        # unit tests — that red is the honest state of the evidence, where
        # the old returncode-only check was green while running nothing.
        _run_cargo_tests("tee_sgx::tests", extra_args=("--features", "sgx"))


class TestCpuPort:
    """
    TestCpuPort

    Positive test cases for cpuport.
    """
    def test_cpu_port_scheduler(self):
        _run_cargo_tests("port_entangle::tests")
