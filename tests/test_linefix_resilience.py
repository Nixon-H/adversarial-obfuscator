"""LA-696/697/698 regression pins: resilience measurement correctness."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.metrics.resilience import (
    _recursion_depth, _loop_bound_estimate, compute_static_confusion,
    compute_dead_code, _find_honey_functions, compute_instruction_diversity,
)


def test_la696_recursion_depth_real_nesting():
    flat = ast.parse("def f(n):\n    if n:\n        return f(n-1)\n    return 0\n")
    nested = ast.parse("def f(n):\n    if n:\n        for i in range(3):\n            while n > 1:\n                if n % 2:\n                    return f(n-1)\n    return 0\n")
    assert _recursion_depth(nested) > _recursion_depth(flat)


def test_la696_loop_bound_arithmetic():
    t = ast.parse("for i in range(5, 100):\n    pass\n")
    assert _loop_bound_estimate(t) == 95
    t3 = ast.parse("for i in range(0, 10, 3):\n    pass\n")
    assert _loop_bound_estimate(t3) == 4


def test_la696_while_invents_nothing():
    t = ast.parse("while x:\n    pass\n")
    assert _loop_bound_estimate(t) == 0


def test_la697_identical_inputs_zero_confusion():
    src = "x = 1\nprint(x)\n"
    r = compute_static_confusion(ast.parse(src), ast.parse(src))
    assert r["warnings"] == 0, "baseline-relative delta must be zero for identical inputs"


def test_la697_false_positives_honest():
    src = "x = 1\n"
    r = compute_static_confusion(ast.parse(src), ast.parse(src))
    assert r["false_positives"] is None
    assert r["false_positives_semantics"] == "not_measurable_without_ground_truth"
    assert "measured_tools" in r and "unmeasured_tools" in r


def test_la698_legitimate_names_not_honey():
    legit = ast.parse("def _nx_aead_validate(k, n):\n    pass\ndef deadline_check():\n    pass\n")
    assert _find_honey_functions(legit) == 0


def test_la698_real_honey_detected():
    honey = ast.parse("def honey_trap_1():\n    pass\ndef decoy_fn():\n    pass\n")
    assert _find_honey_functions(honey) == 2


def test_la698_diversity_semantics_labeled():
    r = compute_instruction_diversity(ast.parse("x = 1\n"), ast.parse("x = 1\n"))
    assert r["measurement_semantics"] == "ast_node_type_diversity_not_machine_instructions"


def test_la698_dead_code_statement_denominator():
    r = compute_dead_code(ast.parse("y = 2\n"), ast.parse("if False:\n    x = 1\ny = 2\n"))
    # statement denominator: 1 dead block out of ~4 statements, not diluted by all nodes
    assert r["protected_dead_code_pct"] > 10
