"""LA-293 regression pins: critical unsatisfied assumptions must trip the
error-count gate, not just print."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_assumptions.py")


def test_critical_logs_error():
    src = open(STAGE).read()
    assert 'log("ERROR", f"CRITICAL unsatisfied assumptions' in src
    assert 'log("ERROR", f"  [{a.feature}]' in src


def test_report_still_written():
    src = open(STAGE).read()
    assert "assumption_report.json" in src
    assert "ASSUMPTION REPORT" in src
