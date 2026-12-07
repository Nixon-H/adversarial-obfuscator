"""LA-894 regression pins: bounded knapsack allocation."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.synthesis.engine import ProtectionCost
from scripts.synthesis.optimizer import ProtectionOptimizer


def _opt():
    costs = {
        "feat_a": ProtectionCost(name="feat_a", security_gain=5.0, overhead_percent=10.0, size_multiplier=1.2),
        "feat_b": ProtectionCost(name="feat_b", security_gain=8.0, overhead_percent=15.0, size_multiplier=1.3),
    }
    return ProtectionOptimizer(costs)


def test_la894_hostile_targets_refused():
    with pytest.raises(ValueError, match="ceiling"):
        _opt().optimize_with_knapsack({"max_overhead": 5000.0, "max_size": 50.0})


def test_la894_normal_targets_solve():
    plan = _opt().optimize_with_knapsack({"max_overhead": 20.0, "max_size": 2.0})
    assert plan is not None


def test_la894_ceiling_constant_present():
    src = open("scripts/synthesis/optimizer.py").read()
    assert "MAX_DP_CELLS" in src
