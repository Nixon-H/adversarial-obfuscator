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
    # The protection-tier spellings are gone (protection is unconditional),
    # so the honest positive controls are the surviving value-bearing
    # operational flags exercised with non-placeholder values.
    assert any(f == "--seed 2" for f in flags), \
        "curated exercising values must survive"
    assert any(f == "--vm-dispatch alternate" for f in flags), \
        "choice flags must exercise a real non-default choice"
    # Coverage honesty is derived, never hard-coded: every flag the live
    # catalogue marks exercisable must appear in the matrix.
    sys.path.insert(0, os.path.join(ROOT, "scripts", "ci"))
    from flag_catalogue import catalogue
    exercisable = [" ".join(e["argv"]) for e in catalogue() if e["kind"] != "excluded"]
    missing = [e for e in exercisable if e not in flags]
    assert not missing, "matrix drops exercisable flags: %r" % (missing,)
    assert len(flags) >= 5, "matrix still exercises a real feature surface"
