"""
Tests for Hardware Research Integration (Items 120-124).

Deleted 2026-10-27 false assurance (see tests/test_no_dead_code.py):
the TestHpcDetect, TestHwEntropy and TestCacheBound classes ran
`cargo test` filters against archived Rust modules (hpc_detect,
hw_entropy, cache_bound). Cargo exits 0 when a filter matches zero
tests, so those five tests passed while executing nothing. A green
run of nothing is worse than no test.
"""
import re
import subprocess
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Exercise the same runtime crate the pipeline validation stage uses; the
# import is the explicit link between this direct Rust coverage and
# scripts.stages.stage18_hpc.stage_hpc.
from scripts.stages.stage18_hpc import RUNTIME_DIR  # noqa: E402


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


class TestHPC:
    """
    TestHPC

    Positive test cases for hpc.
    """
    def test_hpc_read_pmc(self):
        _run_cargo_tests("hpc::tests")

    def test_hpc_tsc(self):
        _run_cargo_tests("hpc::tests::test_read_tsc_returns_value")

    def test_hpc_cache_misses(self):
        _run_cargo_tests("hpc::tests::test_read_l2_cache_misses_attempt")


class TestHpcKey:
    """
    TestHpcKey

    Positive test cases for hpckey.
    """
    def test_hpc_key_derivation(self):
        _run_cargo_tests("hpc_key::tests")
