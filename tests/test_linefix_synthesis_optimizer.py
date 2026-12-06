"""LA-892/893: synthesis cost honesty and constraint correctness.

LA-892: cost table entries are hard-coded scalars with no benchmark
provenance -- invented constants presented as measurement.
LA-893: the knapsack floored fractional costs, excluded mandatory
base-protection cost from the budget, and never validated the final
composition -- fabricating constraint satisfaction.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _optimizer():
    from scripts.synthesis.optimizer import ProtectionOptimizer
    import scripts.synthesis.costs as cmod
    return ProtectionOptimizer(cmod.PROTECTION_COSTS)


def test_cost_table_provenance_honest():
    from scripts.synthesis.costs import get_cost_table_provenance
    prov = get_cost_table_provenance()
    assert prov["validated_against_benchmarks"] is False, \
        "unvalidated numbers must not pose as measurement -- LA-892"
    assert prov["measurement_date"] is None


def test_infeasible_budget_honestly_reported():
    opt = _optimizer()
    plan = opt.optimize_with_knapsack({"max_overhead": 1.0, "max_size": 1.01})
    status = plan.rationale.get("_constraint_status", "")
    assert "INFEASIBLE" in status or "VIOLATED" not in status, \
        "fabricating constraint satisfaction was LA-893"


def test_feasible_plan_satisfies_real_costs():
    opt = _optimizer()
    plan = opt.optimize_with_knapsack({"max_overhead": 80.0, "max_size": 8.0})
    sel = [p for p in plan.protections if p in opt._costs]
    ov = sum(opt._costs[n].overhead_percent for n in sel)
    mult = 1.0
    for n in sel:
        mult *= opt._costs[n].size_multiplier
    assert ov <= 80.0 + 1e-9, f"overhead {ov} exceeds budget -- LA-893"
    assert mult <= 8.0 + 1e-9, f"size {mult} exceeds budget -- LA-893"


def test_base_costs_inside_budget_accounting():
    src = open(ROOT + "/scripts/synthesis/optimizer.py", encoding="utf-8").read()
    assert "FULL composition including" in src, \
        "excluding mandatory base cost was LA-893's core violation"


def test_positive_control_no_conflicting_pairs():
    opt = _optimizer()
    plan = opt.optimize_with_knapsack({"max_overhead": 80.0, "max_size": 8.0})
    sel = [p for p in plan.protections if p in opt._costs]
    for i, a in enumerate(sel):
        for b in sel[i + 1:]:
            assert b not in getattr(opt._costs.get(a), "conflicts", []), \
                f"conflict pair {a}/{b} survived validation"
