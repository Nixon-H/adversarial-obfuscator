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
        # LA-871: the pre-fix OVERRODE the caller's pass/fail decision
        # from baseline/current values -- the type could not represent
        # external or floor-based verdicts (LA-868's absolute-floor
        # failures were silently recomputed back to pass).  The caller's
        # decision is now authoritative; __post_init__ only normalizes
        # delta_ratio for informational consistency.
        if self.baseline_value > 0:
            self.delta_ratio = (self.current_value / self.baseline_value) - 1.0


@dataclass
class SecurityGate:
    name: str
    metric_name: str
    threshold_ratio: float
    severity: GateSeverity
    enabled: bool = True

    def __post_init__(self):
        # LA-1505: a zero/negative threshold makes `ratio >= threshold`
        # vacuously true for every measurement including a total collapse
        # to zero -- the gate is a no-op indistinguishable from a
        # misconfiguration, yet reports PASS. Refuse to construct one.
        if self.threshold_ratio <= 0.0:
            raise ValueError(
                f"SecurityGate '{self.name}': threshold_ratio "
                f"{self.threshold_ratio} is a no-op gate -- every measurement "
                "passes. A security gate must demand a positive fraction of "
                "its baseline or not exist.")
    # LA-868: the pre-fix enforced only ratio-to-baseline -- a weak
    # baseline made future weak measurements pass ("not much worse than
    # baseline").  absolute_minimum floors the CURRENT value itself:
    # measurements below it fail no matter how close to baseline they
    # are.  Gate success then means "meets a minimum security
    # requirement AND not regressed", not merely the latter.
    absolute_minimum: float = 0.0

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
        # LA-868: ratio-passing but absolutely-weak measurements FAIL.
        floor_failed = self.absolute_minimum > 0.0 and current_value < self.absolute_minimum
        if floor_failed:
            passed = False
        msg = (
            f"PASS: {self.name} ({current_value:.4f} >= {self.threshold_ratio * 100:.1f}% of {baseline_value:.4f})"
            if passed
            else (
                f"FAIL: {self.name} (absolute floor: {current_value:.4f} < "
                f"minimum {self.absolute_minimum} regardless of baseline ratio)"
                if floor_failed
                else f"FAIL: {self.name} ({current_value:.4f} < {self.threshold_ratio * 100:.1f}% of {baseline_value:.4f}, delta={delta * 100:+.2f}%)"
            )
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
