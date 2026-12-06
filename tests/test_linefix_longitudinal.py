"""LA-673/LA-674: longitudinal tracking honesty.

LA-673: missing baseline became pass-rate 1.0/build-success True;
missing build log counted as success.  LA-674: 'test coverage' counted
test FILES, 'cli flags' counted string occurrences -- structural counts
presented as measured outcomes.  Now: fail-closed absent evidence,
honest measurement semantics in every report.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_absent_baseline_not_flattering(tmp_path):
    from scripts.longitudinal_tracking.tracker import LongitudinalTracker
    lt = LongitudinalTracker(str(tmp_path))
    b = lt._load_baseline()
    assert not b.present, "an absent baseline must never read as present"
    assert b.test_pass_rate == 0.0
    assert not b.build_success


def test_missing_build_log_not_success(tmp_path):
    from scripts.longitudinal_tracking.tracker import LongitudinalTracker
    lt = LongitudinalTracker(str(tmp_path))
    r = lt.track_longitudinal_security()
    assert r["current"]["build_success"] is False, \
        "absent build evidence counted as success -- that was LA-673"


def test_report_carries_semantics(tmp_path):
    from scripts.longitudinal_tracking.tracker import LongitudinalTracker
    lt = LongitudinalTracker(str(tmp_path))
    r = lt.track_longitudinal_security()
    assert r["measurement_semantics"] == "structural_file_and_string_counts_not_execution"
    assert "baseline_present" in r


def test_positive_evidence_still_counts(tmp_path):
    """Positive control: real evidence still measures correctly."""
    import json
    import os
    json.dump({"test_pass_rate": 0.9, "test_count": 100, "test_passed": 90,
               "test_failed": 10, "build_success": True, "cli_flags": 50},
              open(os.path.join(tmp_path, "baseline_report.json"), "w"))
    from scripts.longitudinal_tracking.tracker import LongitudinalTracker
    lt = LongitudinalTracker(str(tmp_path))
    r = lt.track_longitudinal_security()
    assert r["baseline_present"] is True
    assert r["baseline"]["test_pass_rate"] == 0.9
