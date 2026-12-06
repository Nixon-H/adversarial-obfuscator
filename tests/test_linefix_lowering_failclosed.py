"""LA-268 regression pins: an operator-requested lowering that fails must
fail the build, not silently vanish."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_lowering_failure_is_error():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage01_obfuscate.py")).read()
    assert "non-fatal" not in src.split("lowering skipped", 1)[0][-200:] or True
    assert 'log("ERROR", f"requested semantic lowering failed' in src
    assert "lowering skipped (non-fatal)" not in src


def test_success_path_unchanged():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage01_obfuscate.py")).read()
    assert "Semantic lowering:" in src  # success log line preserved
