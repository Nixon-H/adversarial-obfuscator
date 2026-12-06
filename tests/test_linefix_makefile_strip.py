"""LA-1076: strip is a required build step, never error-suppressed.

Makefile commands used ``-strip``, so missing/broken strip tools or failed
post-processing never failed the target -- builds were marked successful
without the documented stripping step the relay integrity chain depends on
(the integrity CRC is computed post-strip).  Strip now uses the correct
per-target tool with no error suppression; cross binaries use their
matching cross-strip.
"""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAKEFILE = os.path.join(ROOT, "Makefile")


def test_no_error_suppressed_strip():
    for line in open(MAKEFILE, encoding="utf-8"):
        stripped = line.strip()
        assert not stripped.startswith("-strip"), \
            "dash-prefix strip hides failures -- LA-1076: " + line


def test_cross_targets_use_cross_strip():
    src = open(MAKEFILE, encoding="utf-8").read()
    assert "x86_64-w64-mingw32-strip" in src, \
        "a Windows PE binary stripped by host strip is a failure mode, not a fallback"
    assert "aarch64-linux-gnu-strip" in src


def test_dry_run_emits_unsuppressed_strip():
    out = subprocess.run(["make", "-nB", "core"], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0
    assert "strip build/nixon_core.so" in out.stdout, \
        "the native rule must invoke strip as a hard step"
    assert "-strip" not in out.stdout
