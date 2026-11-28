"""
gate.py

Purpose:
Defines the security gate data model: GateSeverity (BLOCKER, WARNING,
INFO), GateResult (computed comparison outcome), and SecurityGate
(a gate definition with name, metric, threshold, and severity).

Architectural Role:
Foundation types for the security regression module. SecurityGate
defines what is being measured and the threshold. GateResult captures
the computed comparison between baseline and current values.

Execution Context:
SecurityGate instances are created in DEFAULT_GATES (checker.py) and
evaluated by RegressionChecker.check_gate(). The GateResult is
produced by SecurityGate.check().

Dependencies:
- Standard library (enum, dataclasses, typing)

Security Relevance:
Each SecurityGate encodes a security requirement. The threshold_ratio
(e.g., 0.9) means the current metric must be at least 90% of the
baseline. A BLOCKER gate failure means the build must be rejected.

Maintenance Notes:
- GateResult.delta_ratio is computed as (current/baseline) - 1.
  A negative delta means regression (current < baseline).
- The threshold_ratio is compared as a ratio, not an absolute
  difference. This scales naturally for metrics at different orders
  of magnitude.
- The `enabled` flag on SecurityGate allows temporarily disabling
  gates without removing their definitions.
- Gates fail CLOSED on invalid references: a missing, zero, or negative
  baseline makes the gate unevaluatable, and unevaluatable is failed.
  Establish baselines with --update-baseline after a measured build.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass


class GateSeverity(enum.Enum):
    BLOCKER = "blocker"
    WARNING = "warning"
    INFO = "info"


@dataclass
class GateResult:
    gate_name: str
    metric_name: str
    baseline_value: float
    current_value: float
    delta_ratio: float
    threshold_ratio: float
    passed: bool
    severity: GateSeverity
    message: str = ""

    def __post_init__(self):
        # Explicit FAIL (passed=False) always wins: callers like
        # check_all_gates construct unevaluated-metric failures with
        # baseline 0.0, and __post_init__ must not flip them to pass.
        if self.passed is False and self.delta_ratio == 0.0 and self.current_value == 0.0:
            return
        if self.baseline_value > 0:
            self.delta_ratio = (self.current_value / self.baseline_value) - 1.0
            self.passed = (self.current_value / self.baseline_value) >= self.threshold_ratio
        # Non-positive baseline is an invalid reference for a ratio gate:
        # the comparison is unevaluatable. passed is left exactly as the
        # caller constructed it — security gates fail CLOSED on missing
        # references, so correct callers construct passed=False. There is
        # no legitimate path in which an unevaluatable gate passes.


@dataclass
class SecurityGate:
    name: str
    metric_name: str
    threshold_ratio: float
    severity: GateSeverity
    enabled: bool = True

    def check(self, baseline_value: float, current_value: float) -> GateResult:
        if baseline_value <= 0:
            # Fail CLOSED on invalid baseline. A ratio gate with a
            # non-positive reference cannot be evaluated; for a security
            # control, unevaluatable means unsafe. The baseline is reported
            # honestly (not overwritten with the current value).
            return GateResult(
                gate_name=self.name,
                metric_name=self.metric_name,
                baseline_value=baseline_value,
                current_value=current_value,
                delta_ratio=0.0,
                threshold_ratio=self.threshold_ratio,
                passed=False,
                severity=self.severity,
                message=(
                    f"UNEVALUATED: invalid baseline ({baseline_value}) for "
                    f"'{self.metric_name}' — re-establish with --update-baseline "
                    "after a fully measured build"
                ),
            )
        ratio = current_value / baseline_value
        delta = ratio - 1.0
        passed = ratio >= self.threshold_ratio
        msg = (
            f"PASS: {self.name} ({current_value:.4f} >= {self.threshold_ratio * 100:.1f}% of {baseline_value:.4f})"
            if passed
            else f"FAIL: {self.name} ({current_value:.4f} < {self.threshold_ratio * 100:.1f}% of {baseline_value:.4f}, delta={delta * 100:+.2f}%)"
        )
        return GateResult(
            gate_name=self.name,
            metric_name=self.metric_name,
            baseline_value=baseline_value,
            current_value=current_value,
            delta_ratio=delta,
            threshold_ratio=self.threshold_ratio,
            passed=passed,
            severity=self.severity,
            message=msg,
        )
