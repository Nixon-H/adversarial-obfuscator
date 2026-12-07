"""LA-702/703/704 regression pins: optimizer correctness and honesty."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.optimizer.cost_optimizer import CostOptimizer, FunctionInfo, PROTECTION_COSTS
from scripts.optimizer.profiler import FunctionProfiler
from scripts.optimizer.proof_aware import ProofAwareOptimizer


def test_la702_strict_budget_no_inflation():
    src = open("scripts/optimizer/cost_optimizer.py").read()
    assert "<= cpu_budget * 1.1" not in src
    assert "<= size_budget * 1.1" not in src


def test_la702_min_security_enforced_or_honestly_unmet():
    opt = CostOptimizer(max_overhead_pct=5.0, min_security=0.5)
    fns = [FunctionInfo(name="f1", lines_of_code=10, exec_frequency=1.0, category="crypto")]
    passes = list(PROTECTION_COSTS.keys())[:8]
    assignment = opt.optimize(fns, passes)
    sec = min(1.0, sum(PROTECTION_COSTS.get(p, {}).get("security", 0) for p in assignment["f1"]))
    if sec < 0.5:
        assert opt.last_min_security_unmet, "violation must be honestly reported"
        assert opt.last_min_security_unmet[0]["function"] == "f1"
    else:
        assert not opt.last_min_security_unmet


def test_la702_security_capped():
    src = open("scripts/optimizer/cost_optimizer.py").read()
    assert "min(1.0" in src, "additive security must cap at 1.0"


def test_la703_async_functions_profiled():
    p = FunctionProfiler()
    tree = ast.parse("async def af():\n    return 1\ndef sf():\n    return 2\n")
    fns = p.profile(tree)
    assert len(fns) == 2


def test_la703_syntax_error_fails_closed():
    p = FunctionProfiler()
    try:
        p.profile_from_source("def broken(:")
        raise AssertionError("must raise")
    except ValueError:
        pass


def test_la704_available_passes_honored():
    opt = ProofAwareOptimizer()
    fns = [FunctionInfo(name="f1", lines_of_code=10, exec_frequency=1.0, category="crypto")]
    a = opt.optimize(fns, ["ast_rename"])
    assert all(p == "ast_rename" for p in a["f1"])
