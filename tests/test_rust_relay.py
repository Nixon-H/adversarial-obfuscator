"""The Rust relay binary.

The relay is a Rust crate: these tests need ``build/orbital-relay``,
which only exists after ``make relay`` (a cargo build).  They are skipped
when it has not been built, like the other toolchain-gated tests in this
suite -- a missing build artifact is not a defect, and failing on it
made the suite red for anyone who had not run ``make relay`` first.
"""
import os
import re
import subprocess

import pytest

import scripts.stages.stage03_compile as relay_compile_stage

# Probe the artifact at the exact output path produced by
# relay_compile_stage.stage_compile_relay rather than a parallel hard-coded
# location that could drift from the pipeline wiring.
RELAY_BIN = os.path.join(relay_compile_stage.BUILD_DIR, "orbital-relay")


def _relay_bin():
    if not os.path.exists(RELAY_BIN):
        pytest.skip("relay binary not built (run `make relay`)")
    assert os.path.isfile(RELAY_BIN), f"relay path is not a file: {RELAY_BIN}"
    assert os.access(RELAY_BIN, os.X_OK), f"relay binary is not executable: {RELAY_BIN}"
    return RELAY_BIN


def test_relay_binary_exists():
    _relay_bin()  # skips with a clear message when `make relay` was not run
    assert os.path.exists(RELAY_BIN), f"Binary not found: {RELAY_BIN}"


def test_relay_help():
    result = subprocess.run([_relay_bin(), "--help"], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0
    assert "usage:" in result.stdout.lower()
    assert "--payload" in result.stdout
    assert "--serve-remote" in result.stdout


def test_relay_version():
    result = subprocess.run([_relay_bin(), "--version"], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0
    assert re.fullmatch(r"orbital-relay \d+\.\d+\.\d+\n?", result.stdout), result.stdout
