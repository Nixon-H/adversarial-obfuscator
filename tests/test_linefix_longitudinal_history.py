"""LA-677 regression pins: validated, timestamp-aware historical trends."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.longitudinal_tracking.tracker import LongitudinalTracker  # noqa: E402


def _scratch_repo(tmp_path, build_line="Build complete"):
    root = tmp_path / "repo"
    config = root / "config"
    scripts = root / "scripts"
    history = config / "history"
    history.mkdir(parents=True)
    scripts.mkdir()
    (scripts / "build.py").write_text("parser.add_argument('--x')\n", encoding="utf-8")
    (root / "build.log").write_text(build_line + "\n", encoding="utf-8")
    (config / "baseline_report.json").write_text(json.dumps({
        "test_pass_rate": 1.0,
        "test_count": 0,
        "test_passed": 0,
        "test_failed": 0,
        "build_success": True,
        "cli_flags": 0,
        "timestamp": 1.0,
    }), encoding="utf-8")
    return config, history


def _snapshot(history, name, success, timestamp, **extra):
    data = {
        "test_count": 1,
        "cli_flags": 1,
        "build_success": success,
        "timestamp": timestamp,
    }
    data.update(extra)
    (history / name).write_text(json.dumps(data), encoding="utf-8")


def test_snapshots_order_by_validated_timestamp_not_filename(tmp_path):
    config, history = _scratch_repo(tmp_path)
    # Lexical order is a then z; timestamp order is z(older) then a(newer).
    _snapshot(history, "a_newer.json", True, 200.0)
    _snapshot(history, "z_older.json", False, 100.0)
    result = LongitudinalTracker(config_dir=str(config)).track_longitudinal_security()
    assert [s["source"] for s in result["historical_snapshots"]] == [
        "z_older.json", "a_newer.json"]
    assert result["historical_ordering"] == "validated_timestamp_then_filename_tiebreak"


def test_malformed_and_schema_invalid_snapshots_are_explicit_evidence(tmp_path):
    config, history = _scratch_repo(tmp_path)
    (history / "broken.json").write_text("not json", encoding="utf-8")
    _snapshot(history, "missing_timestamp.json", True, None)
    _snapshot(history, "bad_bool.json", "yes", 10.0)
    _snapshot(history, "negative_count.json", True, 20.0, test_count=-1)
    _snapshot(history, "valid.json", True, 30.0)

    result = LongitudinalTracker(config_dir=str(config)).track_longitudinal_security()
    assert len(result["historical_snapshots"]) == 1
    assert result["historical_invalid_count"] == 4
    errors = {item["file"]: item["error"] for item in result["historical_invalid_snapshots"]}
    assert "invalid JSON" in errors["broken.json"]
    assert "timestamp" in errors["missing_timestamp.json"]
    assert "build_success" in errors["bad_bool.json"]
    assert "negative" in errors["negative_count.json"]


def test_old_failure_majority_cannot_override_current_healthy_build(tmp_path):
    config, history = _scratch_repo(tmp_path, "Build complete")
    # Even an all-failure history is superseded by current healthy evidence;
    # the honest classification is recovery, not a continuing failing trend.
    for index in range(3):
        _snapshot(history, "s%d.json" % index, False, 100.0 + index)
    result = LongitudinalTracker(config_dir=str(config)).track_longitudinal_security()
    assert result["current"]["build_success"] is True
    assert result["trend_analysis"]["build_trend"] == "recovered"
    assert "recovered" in result["trend_analysis"]["assessment"]


def test_intermittent_recent_history_is_unstable_not_silent_success(tmp_path):
    config, history = _scratch_repo(tmp_path, "Build complete")
    for index, success in enumerate((False, True, False)):
        _snapshot(history, "s%d.json" % index, success, 100.0 + index)
    result = LongitudinalTracker(config_dir=str(config)).track_longitudinal_security()
    assert result["trend_analysis"]["build_trend"] == "unstable"
    assert "intermittent" in result["trend_analysis"]["assessment"]


def test_persistent_recent_failures_plus_current_failure_is_failing(tmp_path):
    config, history = _scratch_repo(tmp_path, "ERROR: exploded")
    for index in range(3):
        _snapshot(history, "s%d.json" % index, False, 100.0 + index)
    result = LongitudinalTracker(config_dir=str(config)).track_longitudinal_security()
    assert result["current"]["build_success"] is False
    assert result["trend_analysis"]["build_trend"] == "failing"


def test_isolated_current_failure_is_currently_failing_not_persistent(tmp_path):
    config, history = _scratch_repo(tmp_path, "ERROR: exploded")
    for index in range(3):
        _snapshot(history, "s%d.json" % index, True, 100.0 + index)
    result = LongitudinalTracker(config_dir=str(config)).track_longitudinal_security()
    assert result["trend_analysis"]["build_trend"] == "currently_failing"
