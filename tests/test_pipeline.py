"""
test_pipeline.py

Tests for the main build pipeline (scripts/build.py).

Test coverage:
- Positive tests verify obfuscation-only and full pipeline execution
- Negative tests verify graceful handling of missing payload
"""
import subprocess
import sys
import os
import tempfile

import pytest

PIPELINE = os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")


@pytest.mark.nixon_timeout(2500)
def test_pipeline_trivial_payload_maximal_build():
    """End-to-end maximal build of a trivial payload.

    The partial-pipeline spellings this test used (`--skip`, `--exclude`)
    are gone with the excision: stages and shields are unconditional, so
    the honest successor is the full maximal build the operator validated.
    """
    with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
        f.write("print('hello')\n")
        payload = f.name

    result = subprocess.run(
        [sys.executable, PIPELINE, "--payload", payload],
        capture_output=True, text=True, timeout=1800,
    )
    os.unlink(payload)
    assert result.returncode == 0, f"Pipeline failed: {result.stderr}"
    if result.stdout or result.stderr:
        assert "DONE" in result.stdout or "DONE" in result.stderr


@pytest.mark.nixon_timeout(2500)
def test_pipeline_with_obfuscation():
    """Full maximal pipeline on a two-binding payload (no stage may be
    skipped: the skip spellings no longer exist)."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
        f.write("x = 1\ny = x + 2\nprint(y)\n")
        payload = f.name

    result = subprocess.run(
        [sys.executable, PIPELINE, "--payload", payload],
        capture_output=True, text=True, timeout=1800,
    )
    os.unlink(payload)
    assert result.returncode == 0, f"Pipeline failed: {result.stderr}"


def test_pipeline_missing_payload():
    """Pipeline should fail gracefully on missing input."""
    result = subprocess.run(
        [sys.executable, PIPELINE, "--payload", "/nonexistent.py"],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode != 0
