"""
phase_security_gates.py

Purpose:
Runs security regression gates — collects metrics about the current
build and checks them against configured thresholds.  BLOCKER-level
failures cause the build to exit with error.

Architectural Role:
Quality-gate phase — enforces minimum security standards before
a build can proceed or be released.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, sys, typing, scripts.common, scripts.security_regression

Security Relevance:
Security gates prevent the pipeline from producing builds that fail
to meet minimum security metrics.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from scripts.common import atomic_write, log
from scripts.security_regression import (
    RegressionChecker,
    MetricsCollector,
    GateSeverity,
    generate_gate_report,
    format_report_text,
    update_baseline,
)


def phase_security_gates(args: Any) -> bool:
    """
    Run security regression gates against current metrics.

    Args:
        args: argparse.Namespace

    Returns:
        True if all gates pass, False if blockers found
    """
    log("SECURITY_GATES", "Running security regression gates...")

    collector = MetricsCollector()
    if hasattr(args, "build_dir") and getattr(args, "build_dir"):
        collector.build_dir = args.build_dir

    current_metrics = collector.collect_with_fallback(args)

    checker = RegressionChecker()

    gate_threshold = getattr(args, "gate_threshold", None)
    if gate_threshold is not None:
        for gate in checker.gates:
            gate.threshold_ratio = max(0.0, min(1.0, gate_threshold))

    results = checker.check_all_gates(current_metrics)
    # Write the report into the same build directory the metrics were
    # collected from. Writing to the global BUILD_DIR unconditionally meant
    # any invocation with a different build_dir (tests, out-of-tree probe
    # builds) overwrote the real build's gate evidence with foreign results.
    # For real builds collector.build_dir IS BUILD_DIR, so behavior there
    # is unchanged.
    report = generate_gate_report(results, collector.build_dir)

    text = format_report_text(report)
    print()
    print(text)
    print()

    log("SECURITY_GATES", report.summary)

    report_json = json.dumps(report.to_dict(), indent=2)
    report_path = os.path.join(collector.build_dir, "security_gate_report.json")
    atomic_write(report_path, report_json)
    log("SECURITY_GATES", f"Gate report saved to {report_path}")

    if getattr(args, "update_baseline", False):
        # Dedicated gate baseline — config/baseline_report.json belongs to
        # the longitudinal-tracking subsystem. Only metrics that were
        # genuinely measured may enter the baseline: recording zero-filled
        # unmeasured metrics would poison the reference with invalid zeros
        # (which then fail closed forever). Measured-zero is real evidence
        # and is recorded; unmeasured-zero is not.
        measured = {
            k: v for k, v in current_metrics.items()
            if k not in getattr(collector, "_fabricated", set())
        }
        baseline_path = os.path.join(_ROOT, "config", "security_gate_baseline.json")
        update_baseline(baseline_path, measured)
        unmeasured = sorted(set(current_metrics) - set(measured))
        log("SECURITY_GATES", f"Baseline updated at {baseline_path} ({len(measured)} measured metrics)")
        if unmeasured:
            log("SECURITY_GATES", f"WARNING: unmeasured metrics NOT recorded in baseline: {', '.join(unmeasured)}")
    has_unevaluated = any(not r.passed and "UNEVALUATED" in r.message for r in results)
    if has_unevaluated:
        log("SECURITY_GATES", "Some gates are UNEVALUATED (no valid baseline) — "
                              "run a fully measured build with --update-baseline to establish the reference")

    if checker.has_blockers(results):
        failed_blockers = [r for r in results if r.severity == GateSeverity.BLOCKER and not r.passed]
        for fb in failed_blockers:
            log("SECURITY_GATES", f"BLOCKER FAILED: {fb.gate_name} — {fb.message}")
        log("SECURITY_GATES", "BLOCKER gates failed — build will exit with error")
        return False

    return True
