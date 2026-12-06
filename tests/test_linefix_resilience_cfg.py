"""LA-693/LA-694: resilience metric correctness.

LA-693: entropy_ratio/diversity_ratio were uncapped in the weighted
overall score -- the documented 0.0-1.0 contract was mathematically
unbounded.  LA-694: 'CFG entropy' and cyclomatic complexity counted
selected direct AST children as edges without constructing basic
blocks or successor edges; calls counted as branches.
"""
import ast
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_overall_score_capped():
    src = open(ROOT + "/scripts/metrics/resilience.py", encoding="utf-8").read()
    assert 'min(results["cfg_entropy"]["entropy_ratio"], 1.0)' in src
    assert 'min(results["instruction_diversity"]["diversity_ratio"], 1.0)' in src, \
        "uncapped ratios broke the 0-1 contract -- that was LA-693"


def test_cfg_constructs_real_blocks():
    from scripts.metrics.resilience import _count_blocks_and_edges
    nested = ast.parse("def f():\n    if a:\n        if b:\n            return 1\n    return 0\n")
    flat = ast.parse("def f():\n    if a:\n        return 1\n    return 0\n")
    nb, ne, _ = _count_blocks_and_edges(nested)
    fb, fe, _ = _count_blocks_and_edges(flat)
    assert len(ne) > len(fe), \
        "nested control flow was invisible past depth one -- that was LA-694"


def test_cfg_edge_kinds_real():
    from scripts.metrics.resilience import _count_blocks_and_edges
    tree = ast.parse("def f():\n    while c:\n        x = 1\n    return 0\n")
    _, _, kinds = _count_blocks_and_edges(tree)
    assert "loop" in kinds, "loops must produce loop-backedges"
    assert "terminator" in kinds, "returns must wire to the exit block"


def test_calls_not_counted_as_branches():
    from scripts.metrics.resilience import _count_blocks_and_edges
    calls = ast.parse("def f():\n    a()\n    b()\n    c()\n")
    empty = ast.parse("def f():\n    x = 1\n")
    cb, ce, _ = _count_blocks_and_edges(calls)
    eb, ee, _ = _count_blocks_and_edges(empty)
    assert len(ce) == len(ee), \
        "calls are not control-flow branches -- counting them was LA-694"
