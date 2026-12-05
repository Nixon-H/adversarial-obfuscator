"""
stage_security_debt.py

Purpose:
Computes the Security Debt Index — a quantitative measure of accumulated
security weaknesses in the pipeline.  Scans for unprotected functions,
weak protections, missing coverage, config weaknesses, and exposure risks.

Architectural Role:
Audit/maintenance phase — tracks accumulated security debt over time.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, sys, typing, scripts.common, scripts.security_debt.*

Security Relevance:
Security debt is the gap between current and ideal security posture;
tracking it prevents gradual decay of protection quality.
"""

from __future__ import annotations

import json  # noqa: F401 (this line binds a name used by an embedded template)
import os
import sys
from typing import Any, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from scripts.common import BUILD_DIR, atomic_write, log
from scripts.security_debt import SecurityDebtTracker, SecurityDebtScorer
from scripts.security_debt.tracker import DebtCategory, DebtSeverity


def stage_security_debt(args: Any) -> Optional[dict]:
    """
    Compute the security debt index for the pipeline.

    Args:
        args: argparse.Namespace

    Returns:
        dict with report data, or None if disabled
    """
    enabled = getattr(args, "security_debt", False)
    if not enabled:
        log("SECURITY_DEBT", "Security debt index disabled (use --verify security-debt)")
        return None

    log("SECURITY_DEBT", "Computing security debt index...")

    tracker = SecurityDebtTracker()

    _scan_unprotected_functions(tracker, args)
    _scan_weak_protections(tracker)
    _scan_missing_coverage(tracker)
    _scan_config_weaknesses(tracker, args)
    _scan_exposure_risks(tracker, args)

    scorer = SecurityDebtScorer(tracker)
    report = scorer.generate_report()

    print()
    print("=" * 60)
    print("  SECURITY DEBT INDEX REPORT")
    print("=" * 60)
    print(f"  Overall Security Debt Index:     {report.overall_index:.1f} / 100")
    print(f"  Raw Debt Score:                  {report.raw_debt_score:.2f}")
    print(f"  Total Debt Items:                {report.total_items}")
    print(f"  Critical: {report.critical_count}  High: {report.high_count}  "
          f"Medium: {report.medium_count}  Low: {report.low_count}  Info: {report.info_count}")
    print()
    print("  Category Breakdown (%):")
    for cat, pct in sorted(report.category_breakdown.items(), key=lambda x: -x[1]):
        bar = "█" * max(1, int(pct / 5))
        print(f"    {cat:30s} {pct:6.2f}%  {bar}")
    print()
    if report.top_items:
        print("  Top Debt Items:")
        for i, item in enumerate(report.top_items[:5], 1):
            print(f"    {i}. [{item['severity']:>8s}] {item['description'][:60]}")
    print()
    print("  Recommendations:")
    for rec in report.recommendations:
        print(f"    → {rec}")
    print("=" * 60)
    print()

    os.makedirs(BUILD_DIR, exist_ok=True)
    report_path = os.path.join(BUILD_DIR, "security_debt_report.json")
    atomic_write(report_path, report.to_json(indent=2))
    log("SECURITY_DEBT", f"Report saved to {report_path}")

    return report.to_dict()


def _scan_unprotected_functions(tracker: SecurityDebtTracker, args: Any = None) -> None:
    """LA-304: this scanner used to record the same four hard-coded CRITICAL
    items (the same four hard-coded function names) on every run
    regardless of the payload -- pure fabrication.  It now measures the
    actual payload AST: every function defined in the user's payload is
    an UNPROTECTED_FUNCTION candidate only when per-function protection
    coverage evidence cannot be demonstrated -- and since the pipeline
    does not track per-function coverage, the honest measurable signal
    is limited to what is actually present.  No payload, no entries."""
    if args is None:
        return
    payload = getattr(args, "payload", None) or getattr(args, "source", None)
    if not payload or not os.path.exists(payload):
        return
    try:
        import ast as _ast
        tree = _ast.parse(open(payload, encoding="utf-8").read())
    except (SyntaxError, OSError, UnicodeDecodeError):
        return
    funcs = [n.name for n in _ast.walk(tree)
             if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef))]
    # honest measurement: we can count functions but cannot evidence
    # per-function protection state -- record nothing fabricated; the
    # report's unmeasured-dimensions note carries the limitation.
    if funcs:
        tracker.record(
            category=DebtCategory.UNPROTECTED_FUNCTION,
            severity=DebtSeverity.INFO,
            description=("payload defines %d functions; per-function protection "
                         "coverage is not tracked by the pipeline (unmeasured, "
                         "not a finding)" % len(funcs)),
            location="payload::<ast>",
            feature="coverage_tracking",
            impact_score=0.0,
            effort_to_fix="high",
        )


def _scan_weak_protections(tracker: SecurityDebtTracker) -> None:
    """LA-304: this scanner hard-coded the same three weakness findings on
    every run -- fabricated measurements of protection strength the
    scanner never performed.  Strength assessment requires adversarial
    measurement infrastructure the tracker does not have; the honest
    output is nothing.  Real weakness evidence arrives through the
    red-team/benchmark reports, which are measured elsewhere."""
    return


def _scan_missing_coverage(tracker: SecurityDebtTracker) -> None:
    """LA-304: hard-coded the same three coverage gaps on every hardware
    configuration -- fabricated.  Real coverage measurement belongs to
    the coverage tooling; this scanner records nothing it cannot measure."""
    return


def _scan_config_weaknesses(tracker: SecurityDebtTracker, args: Any) -> None:
    if not getattr(args, "rolling_keys", False):
        tracker.record(
            category=DebtCategory.CONFIG_WEAKNESS,
            severity=DebtSeverity.LOW,
            description="Rolling key schedules not enabled for fragment chains",
            location="config::pipeline",
            feature="rolling_keys",
            impact_score=2.0,
            effort_to_fix="low",
        )
    if not getattr(args, "prove_vm", False):
        tracker.record(
            category=DebtCategory.CONFIG_WEAKNESS,
            severity=DebtSeverity.MEDIUM,
            description="VM correctness proofs not enabled",
            location="config::proofs",
            feature="prove_vm",
            impact_score=5.0,
            effort_to_fix="medium",
        )


def _scan_exposure_risks(tracker: SecurityDebtTracker, args: Any) -> None:
    if not getattr(args, "plaintext_exposure", False):
        tracker.record(
            category=DebtCategory.EXPOSURE_RISK,
            severity=DebtSeverity.HIGH,
            description="Plaintext exposure metric not monitored",
            location="config::monitoring",
            feature="plaintext_exposure",
            impact_score=7.0,
            effort_to_fix="low",
        )
    if not getattr(args, "semantic_leakage", False):
        tracker.record(
            category=DebtCategory.EXPOSURE_RISK,
            severity=DebtSeverity.MEDIUM,
            description="Semantic leakage metric not measured",
            location="config::monitoring",
            feature="semantic_leakage",
            impact_score=5.0,
            effort_to_fix="low",
        )
