"""LA-267 regression pins: a recovered obfuscator-import failure must not
be fatal to the build — recovery-in-progress is not an ERROR."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_import_failure_logs_warn_not_error():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage01_obfuscate.py")).read()
    assert 'log("ERROR", "Cannot import obfuscator pipeline' not in src
    assert 'log("WARN", "Cannot import obfuscator pipeline' in src


def test_error_count_mechanism_matches_assumption():
    # the pin's premise: only ERROR increments the fatal count.
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "common.py")).read()
    assert 'if phase == "ERROR":' in src


def test_fallback_failure_still_fatal():
    # the subprocess run() must still surface failure — check=True default.
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "common.py")).read()
    assert "def run(cmd, cwd=None, check=True" in src
