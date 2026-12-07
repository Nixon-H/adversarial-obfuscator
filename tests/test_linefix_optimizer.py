"""LA-702/703 regression pins: optimizer budget strictness and profiler honesty."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.optimizer.cost_optimizer import CostOptimizer, PROTECTION_COSTS
from scripts.optimizer.profiler import FunctionProfiler

FNS_SRC = "def a():\n    return 1\ndef b():\n    return 2\n"


def test_la702_budget_strict_never_exceeded():
    fp = FunctionProfiler()
    fns = fp.profile_from_source(FNS_SRC)
    opt = CostOptimizer(max_overhead_pct=50, max_size_mult=1.5, min_security=0.3)
    asg = opt.optimize(fns, list(PROTECTION_COSTS.keys()))
    total_weight = len(fns)
    cpu_budget = 0.5 * total_weight
    total_cpu = sum((PROTECTION_COSTS[p]["cpu"] - 1.0)
                    for ps in asg.values() for p in ps if p in PROTECTION_COSTS)
    assert total_cpu <= cpu_budget + 1e-9


def test_la702_min_security_enforced_and_unmet_recorded():
    fp = FunctionProfiler()
    fns = fp.profile_from_source(FNS_SRC)
    generous = CostOptimizer(max_overhead_pct=5000, max_size_mult=50.0,
                             min_security=0.5)
    generous.optimize(fns, list(PROTECTION_COSTS.keys()))
    assert generous.last_min_security_unmet == []
    tight = CostOptimizer(max_overhead_pct=1, max_size_mult=1.01,
                          min_security=0.95)
    tight.optimize(fns, ["string_encoding"])
    assert len(tight.last_min_security_unmet) > 0


def test_la703_async_functions_profiled():
    r = FunctionProfiler().profile_from_source(
        "async def awork(x):\n    return x + 1\n")
    assert len(r) == 1


def test_la703_syntax_error_fails_closed():
    with pytest.raises(ValueError):
        FunctionProfiler().profile_from_source("def broken(:\n")
