"""LA-309 regression pins: explicit bad status must dominate numeric
heuristics in the security summary."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

RG = os.path.join(os.path.dirname(__file__), "..", "scripts", "artifacts",
                  "report_generator.py")


def test_bad_checked_before_warning_heuristic():
    src = open(RG).read()
    i_bad = src.find('elif status == "bad":')
    i_warn = src.find('elif status == "warning" or (isinstance(value')
    assert 0 < i_bad < i_warn


def test_explicit_status_dominates_documented():
    src = open(RG).read()
    assert "explicit status must dominate" in src
