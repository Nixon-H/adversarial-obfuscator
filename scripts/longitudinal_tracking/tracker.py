"""
longitudinal_tracking/tracker.py

Purpose:
Tracks security metrics over time by comparing current state against a
baseline report and historical snapshots. Computes deltas, trend analysis,
drift detection, and a trend score.

Architectural Role:
Called by the meta-assurance pipeline to produce a longitudinal security
tracking report (F195). Consumes baseline_report.json and historical
snapshots from config/history/.

Security Relevance:
Security posture is not static — it degrades over time without active
maintenance. Longitudinal tracking detects negative trends (declining
test coverage, failing builds, reducing CLI flags) before they become
critical.
"""
from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)


@dataclass
class BaselineMetrics:
    """
    BaselineMetrics

    Purpose:
    Stores the initial baseline measurements for longitudinal comparison.
    """
    test_pass_rate: float
    test_count: int
    test_passed: int
    test_failed: int
    build_success: bool
    cli_flags: int
    timestamp: float | None = None
    # LA-673: a missing/corrupt baseline is not a perfect baseline.
    # present=False means every numeric field is a placeholder, not
    # evidence -- consumers must not compare against it.
    present: bool = True


@dataclass
class CurrentMetrics:
    """
    CurrentMetrics

    Purpose:
    Stores the current state measurements for comparison against the baseline.
    """
    test_count: int
    cli_flag_count: int
    build_success: bool
    stage_count: int


@dataclass
class DeltaMetrics:
    """
    DeltaMetrics

    Purpose:
    Stores the computed differences between current and baseline metrics.
    """
    test_count_delta: int
    test_count_pct: float
    flag_count_delta: int
    flag_count_pct: float
    build_success_change: bool


@dataclass
class TrendAnalysis:
    """
    TrendAnalysis

    Purpose:
    Stores the qualitative trend assessment for each metric dimension.
    """
    test_trend: str
    flag_trend: str
    build_trend: str
    assessment: str


@dataclass
class SnapshotEntry:
    """
    SnapshotEntry

    Purpose:
    Represents a single schema-valid historical data point from
    config/history/.  Malformed files are reported separately rather than
    silently treated as absent evidence.
    """
    test_count: int
    cli_flags: int
    build_success: bool
    timestamp: float
    source: str = ""


class LongitudinalTracker:
    """
    LongitudinalTracker

    Purpose:
    Tracks security-relevant metrics over time by comparing current
    measurements against a stored baseline and historical snapshots.

    Lifecycle:
    Created on demand; track_longitudinal_security() drives the analysis.
    """
    def __init__(self, config_dir: str | None = None):
        self._default_config = config_dir is None
        self.config_dir = config_dir or os.path.join(_ROOT, "config")
        self._snapshot_issues: list[dict[str, str]] = []

    # LA-674 measurement semantics: this tracker counts FILES and STRING
    # OCCURRENCES, never executed outcomes.  test_count is the number of
    # test_*.py files, not tests run or passed; cli_flags counts textual
    # parser.add_argument occurrences, not wired flags; build success is
    # a log-string heuristic.  Consumers must read these as structural
    # proxies, honestly labeled in the report.
    def track_longitudinal_security(self) -> dict[str, Any]:
        """
        track_longitudinal_security

        Purpose:
        Main entry point — loads baseline, loads historical snapshots,
        computes current metrics, calculates deltas and trends, detects
        drift, and produces a trend score.

        Inputs:
        None

        Outputs:
        Dict with baseline, current, deltas, trend_analysis, drift_detected,
        trend_score, historical_snapshots.
        """
        baseline = self._load_baseline()
        historical = self._load_historical_snapshots()
        snapshot_issues = list(self._snapshot_issues)
        current = self._compute_current_metrics()
        deltas = self._compute_deltas(baseline, current)
        trends = self._compute_trend_analysis(current, deltas, historical)
        drift = self._detect_drift(baseline, current, deltas)
        trend_score = self._compute_trend_score(current, deltas, drift)

        return {
            # LA-673/674: consumers must know what these numbers ARE.
            "measurement_semantics": "structural_file_and_string_counts_not_execution",
            "baseline_present": baseline.present,
            "baseline": {
                "test_pass_rate": baseline.test_pass_rate,
                "test_count": baseline.test_count,
                "test_passed": baseline.test_passed,
                "test_failed": baseline.test_failed,
                "build_success": baseline.build_success,
                "cli_flags": baseline.cli_flags,
                "timestamp": baseline.timestamp,
            },
            "current": {
                "test_count": current.test_count,
                "cli_flag_count": current.cli_flag_count,
                "build_success": current.build_success,
                "stage_count": current.stage_count,
            },
            "deltas": {
                "test_count_delta": deltas.test_count_delta,
                "test_count_pct_change": round(deltas.test_count_pct, 2),
                "flag_count_delta": deltas.flag_count_delta,
                "flag_count_pct_change": round(deltas.flag_count_pct, 2),
                "build_success_change": deltas.build_success_change,
            },
            "trend_analysis": {
                "test_trend": trends.test_trend,
                "flag_trend": trends.flag_trend,
                "build_trend": trends.build_trend,
                "assessment": trends.assessment,
            },
            "drift_detected": drift,
            "trend_score": round(trend_score, 2),
            # LA-675: the score weighs structural quantity signals only --
            # it is NOT protection-effectiveness evidence
            "trend_score_semantics": "structural_quantity_growth_not_effectiveness",
            "historical_snapshots": [
                {
                    "test_count": s.test_count,
                    "cli_flags": s.cli_flags,
                    "build_success": s.build_success,
                    "timestamp": s.timestamp,
                    "source": s.source,
                }
                for s in historical
            ],
            # LA-677: malformed history is explicit inconclusive evidence,
            # never silently absent.  Valid snapshots are ordered by their
            # validated timestamps (then filename only as a deterministic
            # tie-breaker), not by filename lexical order.
            "historical_ordering": "validated_timestamp_then_filename_tiebreak",
            "historical_invalid_count": len(snapshot_issues),
            "historical_invalid_snapshots": snapshot_issues,
            "build_trend_semantics": (
                "current_build_health_dominant; history classifies persistence,"
                " recovery, or intermittency only"
            ),
        }

    def _load_baseline(self) -> BaselineMetrics:
        """
        _load_baseline

        Purpose:
        Loads the baseline report from config/baseline_report.json.

        Inputs:
        None

        Outputs:
        BaselineMetrics dataclass (defaults on failure).
        """
        baseline_path = os.path.join(self.config_dir, "baseline_report.json")
        try:
            with open(baseline_path, encoding="utf-8") as f:
                data = json.load(f)
            return BaselineMetrics(
                test_pass_rate=data.get("test_pass_rate", 1.0),
                test_count=data.get("test_count", 0),
                test_passed=data.get("test_passed", 0),
                test_failed=data.get("test_failed", 0),
                build_success=data.get("build_success", True),
                cli_flags=data.get("cli_flags", 0),
                timestamp=data.get("timestamp"),
            )
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            # LA-673: absent baseline evidence fails CLOSED -- the
            # pre-fix returned pass-rate 1.0 / build-success True for a
            # baseline that never existed.
            return BaselineMetrics(
                test_pass_rate=0.0, test_count=0, test_passed=0,
                test_failed=0, build_success=False, cli_flags=0,
                present=False,
            )

    @staticmethod
    def _snapshot_schema_error(data: Any) -> str | None:
        """Return None for valid snapshot schema, otherwise a stable reason."""
        if not isinstance(data, dict):
            return "top-level value is not an object"
        timestamp = data.get("timestamp")
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
            return "timestamp missing or not numeric"
        if not math.isfinite(float(timestamp)):
            return "timestamp is not finite"
        for field in ("test_count", "cli_flags"):
            value = data.get(field)
            if isinstance(value, bool) or not isinstance(value, int):
                return "%s missing or not an integer" % field
            if value < 0:
                return "%s is negative" % field
        if not isinstance(data.get("build_success"), bool):
            return "build_success missing or not boolean"
        return None

    def _load_historical_snapshots(self) -> list[SnapshotEntry]:
        """
        _load_historical_snapshots

        Purpose:
        Loads schema-valid historical snapshot files from config/history/.

        Outputs:
        List of SnapshotEntry sorted by validated timestamp, with filename
        only as a deterministic tie-breaker.  Invalid/unreadable entries are
        recorded in self._snapshot_issues and surfaced in the report rather
        than silently dropped (LA-677).
        """
        self._snapshot_issues = []
        snapshots: list[SnapshotEntry] = []
        hist_dir = os.path.join(self.config_dir, "history")
        if not os.path.isdir(hist_dir):
            return snapshots
        for fname in sorted(os.listdir(hist_dir)):
            if not fname.endswith(".json"):
                continue
            path = os.path.join(hist_dir, fname)
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except json.JSONDecodeError as exc:
                self._snapshot_issues.append(
                    {"file": fname, "error": "invalid JSON: %s" % exc.msg})
                continue
            except OSError as exc:
                self._snapshot_issues.append(
                    {"file": fname, "error": "unreadable: %s" % exc})
                continue
            schema_error = self._snapshot_schema_error(data)
            if schema_error is not None:
                self._snapshot_issues.append({"file": fname, "error": schema_error})
                continue
            snapshots.append(SnapshotEntry(
                test_count=data["test_count"],
                cli_flags=data["cli_flags"],
                build_success=data["build_success"],
                timestamp=float(data["timestamp"]),
                source=fname,
            ))
        snapshots.sort(key=lambda entry: (entry.timestamp, entry.source))
        return snapshots

    def _compute_current_metrics(self) -> CurrentMetrics:
        """
        _compute_current_metrics

        Purpose:
        Computes current test count, CLI flag count, build success, and
        phase count from the filesystem.

        Inputs:
        None

        Outputs:
        CurrentMetrics dataclass.
        """
        if self._default_config:
            scripts_dir = os.path.join(_ROOT, "scripts")
        else:
            # LA-676: for a scratch layout <root>/config, scripts live at
            # <root>/scripts -- not at dirname(config_dir) (which is the
            # root itself, producing zero/missing metrics for valid
            # layouts).  Prefer the conventional scripts sibling; fall
            # back to the root only when it genuinely IS the scripts
            # directory (build.py directly inside it).
            root = os.path.dirname(self.config_dir)
            sibling = os.path.join(root, "scripts")
            if os.path.isdir(sibling):
                scripts_dir = sibling
            elif os.path.exists(os.path.join(root, "build.py")):
                scripts_dir = root
            else:
                scripts_dir = sibling  # conventional even if absent: counts honestly zero
        test_count = self._count_tests(scripts_dir)

        cli_flag_count = self._count_cli_flags(scripts_dir)

        build_success = self._check_build_success(scripts_dir)

        stage_count = self._count_phases(scripts_dir)

        return CurrentMetrics(
            test_count=test_count,
            cli_flag_count=cli_flag_count,
            build_success=build_success,
            stage_count=stage_count,
        )

    def _count_tests(self, scripts_dir: str) -> int:
        """
        _count_tests

        Purpose:
        Counts test_*.py files in the tests/ directory.

        Inputs:
        scripts_dir — path to scripts/ directory

        Outputs:
        Integer count.
        """
        tests_dir = os.path.join(os.path.dirname(scripts_dir), "tests")
        if not os.path.isdir(tests_dir):
            return 0
        count = 0
        for root, _dirs, files in os.walk(tests_dir):
            for fname in files:
                if fname.startswith("test_") and fname.endswith(".py"):
                    count += 1
        return count

    def _count_cli_flags(self, scripts_dir: str) -> int:
        """
        _count_cli_flags

        Purpose:
        Counts parser.add_argument() calls in build.py as a proxy for
        CLI feature flags.

        Inputs:
        scripts_dir — path to scripts/ directory

        Outputs:
        Integer count.
        """
        build_path = os.path.join(scripts_dir, "build.py")
        if not os.path.exists(build_path):
            return 0
        try:
            with open(build_path, encoding="utf-8") as f:
                content = f.read()
            count = content.count("parser.add_argument(")
            count += content.count("parser.add_argument (")
            return count
        except OSError:
            return 0

    def _check_build_success(self, scripts_dir: str) -> bool:
        """
        _check_build_success

        Purpose:
        Checks build.log for error/failure indicators to determine build status.

        Inputs:
        scripts_dir — path to scripts/ directory

        Outputs:
        True if the build appears successful.
        """
        build_log = os.path.join(os.path.dirname(scripts_dir), "build.log")
        # LA-673: absent or unreadable build evidence is not success --
        # the pre-fix returned True when the log was missing, when no
        # outcome marker existed, and when the read failed, so a build
        # that never ran tracked as successful.  Success now requires
        # positive completion evidence; failure markers dominate.
        if not os.path.exists(build_log):
            return False
        try:
            with open(build_log, encoding="utf-8", errors="replace") as f:
                content = f.read()
            if "ERROR" in content or "FAILED" in content or "Traceback" in content:
                return False
            if "Build complete" in content or "BUILD SUCCESS" in content:
                return True
            # log exists but records no outcome -- in-progress or dead
            # build, honestly not-successful
            return False
        except OSError:
            return False

    def _count_phases(self, scripts_dir: str) -> int:
        """
        _count_phases

        Purpose:
        Counts phase_*.py files in the scripts/stages/ directory.

        Inputs:
        scripts_dir — path to scripts/ directory

        Outputs:
        Integer count.
        """
        stages_dir = os.path.join(scripts_dir, "stages")
        if not os.path.isdir(stages_dir):
            return 0
        return sum(
            1 for f in os.listdir(stages_dir)
            if f.startswith("stage") and f.endswith(".py")
        )

    def _compute_deltas(
        self, baseline: BaselineMetrics, current: CurrentMetrics
    ) -> DeltaMetrics:
        """
        _compute_deltas

        Purpose:
        Computes the difference between current and baseline metrics.

        Inputs:
        baseline — BaselineMetrics from baseline_report.json
        current — CurrentMetrics from filesystem scan

        Outputs:
        DeltaMetrics with absolute and percentage changes.
        """

        test_delta = current.test_count - baseline.test_count
        test_pct = round(
            (test_delta / max(baseline.test_count, 1)) * 100, 2
        ) if baseline.test_count > 0 else 0.0

        flag_delta = current.cli_flag_count - baseline.cli_flags
        flag_pct = round(
            (flag_delta / max(baseline.cli_flags, 1)) * 100, 2
        ) if baseline.cli_flags > 0 else 0.0

        build_change = current.build_success != baseline.build_success

        return DeltaMetrics(
            test_count_delta=test_delta,
            test_count_pct=test_pct,
            flag_count_delta=flag_delta,
            flag_count_pct=flag_pct,
            build_success_change=build_change,
        )

    def _compute_trend_analysis(
        self,
        current: CurrentMetrics,
        deltas: DeltaMetrics,
        historical: list[SnapshotEntry],
    ) -> TrendAnalysis:
        """
        _compute_trend_analysis

        Purpose:
        Analyzes deltas and historical data to assign qualitative trends
        (growing/declining/stable) to each metric dimension.

        Inputs:
        current — CurrentMetrics
        deltas — DeltaMetrics
        historical — list of historical SnapshotEntry

        Outputs:
        TrendAnalysis with trend strings and assessment text.
        """

        test_trend = "stable"
        if deltas.test_count_delta > 0:
            test_trend = "growing"
        elif deltas.test_count_delta < 0:
            test_trend = "declining"

        flag_trend = "stable"
        if deltas.flag_count_delta > 0:
            flag_trend = "growing"
        elif deltas.flag_count_delta < 0:
            flag_trend = "declining"

        # LA-677: current build health is the strongest evidence and cannot
        # be overridden by a majority of arbitrarily old snapshots.  History
        # is already timestamp-ordered and schema-validated.  It distinguishes
        # persistent failure from recovery/intermittency using the most recent
        # bounded window; no severity metadata exists in this boolean schema,
        # so no stronger severity claim is made.
        build_trend = "stable"
        outcomes = [s.build_success for s in historical]
        recent_window = outcomes[-3:]
        if not current.build_success:
            if recent_window and recent_window.count(False) > len(recent_window) / 2:
                build_trend = "failing"
            else:
                build_trend = "currently_failing"
        elif any(not outcome for outcome in outcomes):
            recent_failures = recent_window.count(False)
            recent_successes = recent_window.count(True)
            if recent_failures and recent_successes:
                build_trend = "unstable"
            else:
                build_trend = "recovered"

        assessments = []
        if test_trend == "growing":
            assessments.append("Test coverage is improving")
        elif test_trend == "declining":
            assessments.append("Test coverage is declining")

        if flag_trend == "growing":
            assessments.append("Security feature flags are increasing")
        elif flag_trend == "declining":
            assessments.append("Security feature flags are decreasing")

        if build_trend == "failing":
            assessments.append("Build stability is degrading")
        elif build_trend == "currently_failing":
            assessments.append("Current build has errors")
        elif build_trend == "unstable":
            assessments.append("Build outcomes are intermittent")
        elif build_trend == "recovered":
            assessments.append("Build health recovered after historical failures")

        if not assessments:
            assessments.append("All security metrics are stable")

        assessment = "; ".join(assessments)

        return TrendAnalysis(
            test_trend=test_trend,
            flag_trend=flag_trend,
            build_trend=build_trend,
            assessment=assessment,
        )

    def _detect_drift(
        self,
        baseline: BaselineMetrics,
        current: CurrentMetrics,
        deltas: DeltaMetrics,
    ) -> bool:
        """
        _detect_drift

        Purpose:
        Detects significant drift from baseline: build failures, large
        changes in test count (>50%), or large changes in flag count (>50%).

        Inputs:
        baseline — BaselineMetrics
        current — CurrentMetrics
        deltas — DeltaMetrics

        Outputs:
        True if drift is detected.
        """

        if not baseline.test_count and not baseline.cli_flags:
            return False
        if deltas.build_success_change and not current.build_success:
            return True
        if abs(deltas.test_count_pct) > 50:
            return True
        if abs(deltas.flag_count_pct) > 50:
            return True
        return False

    def _compute_trend_score(
        self,
        current: CurrentMetrics,
        deltas: DeltaMetrics,
        drift: bool,
    ) -> float:
        """
        _compute_trend_score

        Purpose:
        Computes a 0-200 trend score based on build success, test count
        changes, flag count changes, drift presence, and phase count.

        Inputs:
        current — CurrentMetrics
        deltas — DeltaMetrics
        drift — whether drift was detected

        Outputs:
        Float between 0.0 and 200.0.
        """

        score = 100.0

        if current.build_success:
            score += 10
        else:
            score -= 30

        # LA-675: quantity growth is not effectiveness evidence.  New
        # test files reward the score ONLY when the build is healthy --
        # growth inside a broken build is not improvement.  Flag-count
        # growth rewards nothing at all: an added flag may be inert, and
        # this tool cannot measure liveness; only flag LOSS is a negative
        # signal (something that existed was removed).
        if deltas.test_count_delta > 0 and current.build_success:
            score += min(deltas.test_count_delta * 2, 20)
        elif deltas.test_count_delta < 0:
            score -= min(abs(deltas.test_count_delta) * 5, 30)

        if deltas.flag_count_delta < 0:
            score -= min(abs(deltas.flag_count_delta) * 2, 20)

        if drift:
            score -= 20

        if current.stage_count > 0:
            score += min(current.stage_count * 0.5, 15)

        return max(0.0, min(200.0, score))
