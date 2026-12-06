"""LA-305 regression pins: silent-fallback verification must scan the
pipeline codebase, not the payload's parent directory."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_silent_fallback.py")


def test_scan_root_is_codebase():
    src = open(STAGE).read()
    assert "scan_root = ROOT" in src
    assert "scan_root = getattr(args" not in src


def test_detector_still_invoked():
    src = open(STAGE).read()
    assert "SilentFallbackDetector(scan_root)" in src
    assert "detect_silent_fallbacks()" in src
