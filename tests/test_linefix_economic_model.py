"""LA-500/501 regression pins: break-even boundary, scenario state restoration."""
import sys

sys.path.insert(0, ".")
from scripts.evaluation.economic_model import EconomicAttackModel


def test_la500_zero_cost_is_profitable():
    m = EconomicAttackModel()
    be = m._compute_break_even(0.0, {"software_value": 50000, "ip_value": 100000})
    assert be["break_even"] is True, "a free attack against positive value trivially profits"
    assert be["cost_vs_value_ratio"] == 0.0


def test_la500_zero_cost_decision_not_marginal():
    m = EconomicAttackModel()
    decision = m._attacker_decision(0.0, m._compute_break_even(0.0, {}))
    assert decision == "profitable"


def test_la500_positive_control():
    m = EconomicAttackModel()
    be = m._compute_break_even(100.0, {"software_value": 50000, "ip_value": 100000})
    assert be["break_even"] is True
    assert 0 < be["cost_vs_value_ratio"] < 1


def test_la500_expensive_attack_not_profitable():
    m = EconomicAttackModel()
    be = m._compute_break_even(999999.0, {"software_value": 100, "ip_value": 100})
    assert be["break_even"] is False


def test_la501_scenario_analysis_restores_state():
    import json
    m = EconomicAttackModel()
    m.analyze({"total_hours": 5.0})
    before = json.dumps(m.assumptions, sort_keys=True, default=str)
    m.scenario_analysis({"total_hours": 5.0})
    after = json.dumps(m.assumptions, sort_keys=True, default=str)
    assert before == after, "caller-visible assumptions must survive scenario analysis"
