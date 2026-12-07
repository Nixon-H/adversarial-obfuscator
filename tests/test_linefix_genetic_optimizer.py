"""LA-895/896 regression pins: genetic determinism, hard budgets, unknown surfacing."""
import sys

sys.path.insert(0, ".")
from scripts.synthesis.engine import ProtectionCost, ProtectionPlan
from scripts.synthesis.optimizer import ProtectionOptimizer

_BASES = {"cfg_flatten", "opaque_predicates", "mba_subs",
          "bogus_exceptions", "fragment_strings", "unicode_ids"}


def _opt():
    costs = {
        "fa": ProtectionCost(name="fa", security_gain=5.0, overhead_percent=10.0, size_multiplier=1.1),
        "fb": ProtectionCost(name="fb", security_gain=7.0, overhead_percent=12.0, size_multiplier=1.15),
    }
    return ProtectionOptimizer(costs)


def test_la895_deterministic():
    targets = {"max_overhead": 60.0, "max_size": 3.0}
    p1 = _opt().optimize_with_genetic(targets, population=10, generations=15)
    p2 = _opt().optimize_with_genetic(targets, population=10, generations=15)
    assert sorted(p1.protections) == sorted(p2.protections)


def test_la895_base_protections_immune():
    targets = {"max_overhead": 60.0, "max_size": 3.0}
    for seed in range(10):
        p = _opt().optimize_with_genetic(targets, population=8, generations=10, seed=seed)
        assert _BASES.issubset(set(p.protections))


def test_la895_hard_budget():
    plan = ProtectionPlan(protections=["cfg_flatten"])
    plan.expected_overhead = 40.0
    plan.expected_size_multiplier = 1.1
    plan.expected_security_score = 50.0
    assert _opt()._score(plan, {"max_overhead": 30.0, "max_size": 3.0}) == -1e9


def test_la896_unknown_invalidates():
    plan = ProtectionPlan(protections=["cfg_flatten", "misspelled_x"])
    assert _opt()._validate(plan) is False


def test_la896_unknown_surfaced():
    plan = ProtectionPlan(protections=["cfg_flatten", "misspelled_x"])
    assert "misspelled_x" in _opt().unknown_entries(plan)
