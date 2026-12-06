"""LA-1073: matrix flags exercise real feature semantics.

sample_value returned "2" for every int and unknown string and
choices[0] even when that choice disabled the feature -- a matrix of
placeholders fabricating coverage.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _flags():
    r = subprocess.run(
        [sys.executable, "scripts/ci/matrix_flags.py", "--all"],
        capture_output=True, cwd=ROOT, timeout=60)
    return json.loads(r.stdout.decode())


def test_no_disabling_choice_samples():
    for f in _flags():
        assert " anti-rea-level off" not in f and not f.endswith(" off"), \
            "a disabling choice fabricates coverage (LA-1073)"


def test_no_placeholder_values():
    for f in _flags():
        parts = f.split()
        if len(parts) == 2 and parts[0] in ("--sign-key-env", "--lowering"):
            raise AssertionError(
                f"placeholder-exercisable flag must be honestly excluded, not sampled: {f}")


def test_positive_control_exercising_values():
    flags = _flags()
    assert any("anti-rea-level balanced" in f for f in flags), \
        "curated exercising values must survive"
    assert len(flags) >= 10, "matrix still exercises a real feature surface"
