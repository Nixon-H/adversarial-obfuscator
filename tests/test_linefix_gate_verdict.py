"""LA-870 regression pins: single verdict semantics for gate reports."""
import sys

sys.path.insert(0, ".")
from scripts.security_regression.gate import GateResult, GateSeverity
from scripts.security_regression.report import compute_gate_verdict, generate_gate_report


def _mk(name, passed, sev):
    return GateResult(gate_name=name, metric_name=name, baseline_value=1.0,
                      current_value=0.1 if not passed else 1.0, delta_ratio=0.0,
                      threshold_ratio=0.5, passed=passed, severity=sev, message="")


def test_la870_three_warnings_fail():
    results = [_mk(f"w{i}", False, GateSeverity.WARNING) for i in range(3)]
    results.append(_mk("b0", True, GateSeverity.BLOCKER))
    assert compute_gate_verdict(results) is False


def test_la870_two_warnings_pass():
    results = [_mk(f"w{i}", False, GateSeverity.WARNING) for i in range(2)]
    results.append(_mk("b0", True, GateSeverity.BLOCKER))
    assert compute_gate_verdict(results) is True


def test_la870_report_path_agrees(tmp_path):
    results = [_mk(f"w{i}", False, GateSeverity.WARNING) for i in range(3)]
    results.append(_mk("b0", True, GateSeverity.BLOCKER))
    r = generate_gate_report(results, str(tmp_path))
    assert r.all_passed == compute_gate_verdict(results)


def test_la870_shared_function_used():
    src = open("scripts/security_regression/checker.py").read()
    assert "compute_gate_verdict" in src
