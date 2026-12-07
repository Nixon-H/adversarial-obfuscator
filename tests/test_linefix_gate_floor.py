"""LA-868/871 regression pins: absolute floors, authoritative pass status."""
import sys

sys.path.insert(0, ".")
from scripts.security_regression.gate import GateResult, GateSeverity, SecurityGate


def test_la868_floor_enforced():
    g = SecurityGate(name="t", metric_name="m", threshold_ratio=0.8,
                     severity=GateSeverity.BLOCKER, absolute_minimum=0.5)
    r = g.check(0.2, 0.19)
    assert r.passed is False
    assert "absolute floor" in r.message


def test_la868_strong_passes_floor():
    g = SecurityGate(name="t", metric_name="m", threshold_ratio=0.8,
                     severity=GateSeverity.BLOCKER, absolute_minimum=0.5)
    assert g.check(0.2, 0.6).passed is True


def test_la868_floorless_preserves_ratio():
    g = SecurityGate(name="t", metric_name="m", threshold_ratio=0.8,
                     severity=GateSeverity.BLOCKER)
    assert g.check(0.2, 0.19).passed is True


def test_la871_caller_fail_not_overridden():
    r = GateResult(gate_name="g", metric_name="m", baseline_value=1.0,
                   current_value=1.0, delta_ratio=0.0, threshold_ratio=0.5,
                   passed=False, severity=GateSeverity.BLOCKER, message="external fail")
    assert r.passed is False


def test_la871_caller_pass_not_overridden():
    r = GateResult(gate_name="g", metric_name="m", baseline_value=1.0,
                   current_value=0.1, delta_ratio=0.0, threshold_ratio=0.5,
                   passed=True, severity=GateSeverity.WARNING, message="external pass")
    assert r.passed is True


def test_la871_delta_normalized():
    r = GateResult(gate_name="g", metric_name="m", baseline_value=2.0,
                   current_value=1.0, delta_ratio=0.0, threshold_ratio=0.5,
                   passed=True, severity=GateSeverity.BLOCKER, message="")
    assert abs(r.delta_ratio - (-0.5)) < 1e-9
