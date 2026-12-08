"""
checker.py

Purpose:
Regression checker that compares current metrics against a baseline
and evaluates each gate threshold. Loads baselines from JSON files,
supports fallback defaults, and generates GateReport summaries.

Architectural Role:
Gating logic for the security regression module. RegressionChecker
loads baseline metrics (from config/baseline_report.json or defaults),
checks each SecurityGate against current values, and produces a
GateReport with pass/fail status per gate.

Execution Context:
Instantiated at build completion. Metrics are collected by
MetricsCollector.collect_all_metrics() and passed to
check_all_gates(). The resulting GateReport is written to the
build directory and evaluated for BLOCKER failures.

Dependencies:
- gate (GateResult, GateSeverity, SecurityGate)
- metrics_collector (MetricsCollector)
- report (GateReport, generate_gate_report)
- Standard library (json, os, typing)

Security Relevance:
The regression gates enforce minimum security standards. Each
BLOCKER gate that fails represents a protection that has degraded
below acceptable levels. The build pipeline must reject the build
if any BLOCKER gate fails.

Maintenance Notes:
- The baseline path defaults to config/security_gate_baseline.json
  relative to the project root. If missing, every gate reports
  UNEVALUATED and fails closed; establish the baseline with
  --update-baseline after a fully measured build.
- Each gate compares the ratio current/baseline against the gate's
  threshold_ratio (e.g., 0.9 means the current value must be at
  least 90% of the baseline).
- WARNING gates are informational; BLOCKER gates cause build failure.
"""

from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Optional

from .gate import GateResult, GateSeverity, SecurityGate
from .metrics_collector import MetricsCollector  # noqa: F401 (this line binds a name used by an embedded template)
from .report import GateReport, generate_gate_report  # noqa: F401 (this line binds a name used by an embedded template)

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# There are deliberately NO fallback default baseline metrics. The previous
# 0.75-shaped constants were fabricated references: comparing a measured
# build against invented numbers produces noise, not regression evidence.
# A missing baseline means the gates are unevaluated — and unevaluated
# security gates fail closed until an operator establishes a real baseline
# with --update-baseline after a measured build.

DEFAULT_GATES: List[SecurityGate] = [
    SecurityGate("CFG Entropy", "cfg_entropy", 0.9, GateSeverity.BLOCKER),
    SecurityGate("AI Resistance", "ai_resistance", 0.85, GateSeverity.BLOCKER),
    SecurityGate("Proof Coverage", "proof_coverage", 0.9, GateSeverity.BLOCKER),
    SecurityGate("Survivability", "survivability", 0.85, GateSeverity.WARNING),
    SecurityGate("Plaintext Exposure", "plaintext_exposure", 0.8, GateSeverity.WARNING),
    SecurityGate("Semantic Leakage", "semantic_leakage", 0.85, GateSeverity.BLOCKER),
    SecurityGate("Watermark Survival", "watermark_survival", 0.9, GateSeverity.BLOCKER),
    SecurityGate("Symbolic Resistance", "symbolic_resistance", 0.85, GateSeverity.WARNING),
]

# LA-872: gate metrics are numeric evidence, not arbitrary JSON atoms.
# Normalized security scores live in [0, 1]; cfg_entropy is a ratio and is
# given a wide operational sanity ceiling rather than pretending unbounded
# values are meaningful.  NaN, infinity, booleans, negatives, and values
# outside the metric envelope invalidate the measurement instead of being
# copied into comparisons.
GATE_METRIC_MAX = {
    "cfg_entropy": 10.0,
    "ai_resistance": 1.0,
    "proof_coverage": 1.0,
    "survivability": 1.0,
    "plaintext_exposure": 1.0,
    "semantic_leakage": 1.0,
    "watermark_survival": 1.0,
    "symbolic_resistance": 1.0,
}


def valid_gate_metric(metric_name: str, value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    val = float(value)
    return math.isfinite(val) and 0.0 <= val <= GATE_METRIC_MAX.get(metric_name, 1.0)


def load_baseline(path: Optional[str] = None) -> Dict[str, float]:
    if path is None:
        # Dedicated gate baseline — NOT config/baseline_report.json, which
        # belongs to the longitudinal-tracking subsystem and never contained
        # gate metric names (every gate silently failed open on the
        # namespace mismatch).
        path = os.path.join(_ROOT, "config", "security_gate_baseline.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        data = json.load(f)
    metrics: Dict[str, float] = {}
    for k, v in data.items():
        # LA-872: malformed baseline values are absent evidence, not numbers.
        # Dropping them here leaves the corresponding gate UNEVALUATED and
        # fail-closed rather than letting NaN/infinity poison comparisons.
        if k != "timestamp" and valid_gate_metric(k, v):
            metrics[k] = float(v)
    return metrics


def update_baseline(path: str, metrics: Dict[str, float],
                    fabricated: Optional[set] = None) -> None:
    """Write the regression baseline.

    LA-869: zero-filled UNMEASURED metrics must never be institutionalized
    into the baseline -- subsequent weak builds would then compare
    equal-or-better against invalid zeros and pass.  The writer itself
    refuses fabricated keys so no caller can poison the reference even
    by mistake.
    """
    invalid = [k for k, v in metrics.items() if not valid_gate_metric(k, v)]
    if invalid:
        raise ValueError(
            "refusing to institutionalize malformed/out-of-range gate metrics "
            "into the baseline: %s" % sorted(invalid))
    data = dict(metrics)
    fab = set(fabricated or set()) & set(data)
    if fab:
        raise ValueError(
            "refusing to institutionalize unmeasured zero-filled metrics "
            "into the baseline: %s" % sorted(fab))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data["timestamp"] = __import__("time").time()
    with open(path, "w") as f:
        json.dump(data, f, indent=2)





class RegressionChecker:
    def __init__(self, baseline_path: Optional[str] = None):
        self.baseline_path = baseline_path
        self.baseline = load_baseline(baseline_path)
        # An empty baseline is an honest operational state (nothing
        # established yet): each gate then reports UNEVALUATED and fails
        # closed individually, so the report shows exactly what is missing
        # instead of crashing before the report exists.
        self.gates: List[SecurityGate] = list(DEFAULT_GATES)

    def load_baseline(self, path: str) -> Dict[str, float]:
        self.baseline = load_baseline(path)
        self.baseline_path = path
        return self.baseline

    def save_baseline(self, path: str, metrics: Dict[str, float]) -> None:
        update_baseline(path, metrics)
        self.baseline = dict(metrics)

    def check_gate(self, gate: SecurityGate, current_value: float) -> GateResult:
        # No baseline reference for this metric: fail CLOSED. The old
        # fail-open rationale ("no reference = nothing to regress from")
        # inverted the security posture: for a security control, an
        # unevaluatable gate is a failed gate, because the alternative is
        # that any build — however degraded — passes whenever the baseline
        # is absent, incomplete, or misconfigured. The honest states of a
        # regression gate are: evaluated-pass, evaluated-fail, unevaluated.
        # Unevaluated fails closed and says how to fix it.
        if gate.metric_name not in self.baseline:
            return GateResult(
                gate_name=gate.name,
                metric_name=gate.metric_name,
                baseline_value=0.0,
                current_value=current_value,
                delta_ratio=0.0,
                threshold_ratio=gate.threshold_ratio,
                passed=False,
                severity=gate.severity,
                message=(
                    f"UNEVALUATED: no baseline for '{gate.metric_name}' — "
                    "establish one with --update-baseline after a measured build"
                ),
            )
        baseline_value = self.baseline[gate.metric_name]
        return gate.check(baseline_value, current_value)

    def check_all_gates(self, current_metrics: Dict[str, float]) -> List[GateResult]:
        results: List[GateResult] = []
        for gate in self.gates:
            if not gate.enabled:
                import logging as _lg
                _lg.warning(f"Gate '{gate.name}' is disabled — skipping")
                continue
            if gate.metric_name not in current_metrics:
                # Metric absent from this run: FAIL CLOSED (passed=False,
                # current 0.0) so missing measurements are visible as
                # failures, not silently passed. The same doctrine applies
                # on the baseline side: no reference = unevaluated = fail.
                from .gate import GateResult as _GR
                results.append(_GR(
                    gate_name=gate.name,
                    metric_name=gate.metric_name,
                    baseline_value=self.baseline.get(gate.metric_name, 0.0),
                    current_value=0.0,
                    delta_ratio=0.0,
                    threshold_ratio=gate.threshold_ratio,
                    passed=False,
                    severity=gate.severity,
                    message=f"FAIL (metric '{gate.metric_name}' not measured)",
                ))
                continue
            current_value = current_metrics[gate.metric_name]
            if not valid_gate_metric(gate.metric_name, current_value):
                from .gate import GateResult as _GR
                results.append(_GR(
                    gate_name=gate.name,
                    metric_name=gate.metric_name,
                    baseline_value=self.baseline.get(gate.metric_name, 0.0),
                    current_value=0.0,
                    delta_ratio=0.0,
                    threshold_ratio=gate.threshold_ratio,
                    passed=False,
                    severity=gate.severity,
                    message=("FAIL (metric '%s' malformed or outside its "
                             "documented range: %r)" % (gate.metric_name, current_value)),
                ))
                continue
            result = self.check_gate(gate, float(current_value))
            results.append(result)
        return results

    def generate_report(self, results: List[GateResult]) -> GateReport:
        blockers = [r for r in results if r.severity == GateSeverity.BLOCKER]
        warnings = [r for r in results if r.severity == GateSeverity.WARNING]
        # LA-870: delegate to the single shared verdict computation --
        # the pre-fix reimplemented it here and DIVERGED from
        # generate_gate_report, so release verdicts depended on the
        # reporting path.
        from scripts.security_regression.report import compute_gate_verdict
        warning_failures = sum(1 for r in results if r.severity == GateSeverity.WARNING and not r.passed)
        if warning_failures > 2:
            import logging as _lg
            _lg.warning(f"{warning_failures} WARNING gates failed (threshold: >2)")
        total = len(results)
        passed = sum(1 for r in results if r.passed)
        all_passed = compute_gate_verdict(results)
        summary = f"Security Gates: {passed}/{total} passed"
        if not all_passed:
            failed_blockers = [r for r in blockers if not r.passed]
            summary += f", {len(failed_blockers)} BLOCKER(s) failed"
        return GateReport(
            all_passed=all_passed,
            gates=results,
            blockers=blockers,
            warnings=warnings,
            summary=summary,
        )

    def has_blockers(self, results: List[GateResult]) -> bool:
        return any(
            r.severity == GateSeverity.BLOCKER and not r.passed for r in results
        )


def check_regression_gates(
    current_metrics: Dict[str, float],
    baseline_path: Optional[str] = None,
    gates: Optional[List[SecurityGate]] = None,
) -> GateReport:
    checker = RegressionChecker(baseline_path)
    if gates is not None:
        checker.gates = gates
    results = checker.check_all_gates(current_metrics)
    return checker.generate_report(results)
