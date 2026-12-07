"""LA-689/690 regression pins: context-saturation measurement correctness."""
import sys

sys.path.insert(0, ".")
from scripts.metrics.context_saturation import ContextSaturationMetrics


def test_la689_negation_not_opaque():
    m = ContextSaturationMetrics()
    import ast
    tree = ast.parse("if not ready:\n    x = 1\n")
    if_node = tree.body[0]
    assert not m._is_opaque_predicate(if_node.test), "plain negation is ordinary logic"


def test_la689_underscore_comparison_not_opaque():
    m = ContextSaturationMetrics()
    import ast
    tree = ast.parse("if _count == 0:\n    x = 1\n")
    if_node = tree.body[0]
    assert not m._is_opaque_predicate(if_node.test)


def test_la689_constant_tautology_still_detected():
    m = ContextSaturationMetrics()
    import ast
    tree = ast.parse("if 1 == 1:\n    x = 1\n")
    if_node = tree.body[0]
    assert m._is_opaque_predicate(if_node.test), "constant tautology must still count"


def test_la689_no_double_counting():
    m = ContextSaturationMetrics()
    # a noise-prefixed assignment must count once, not twice
    src = "_noise_zz = 1\n"
    ratio = m.measure_token_utilization(src)
    tree_src_len = sum(1 for _ in __import__("ast").walk(__import__("ast").parse(src)))
    # counted once out of total nodes, not twice
    assert ratio <= 2.0 / max(tree_src_len, 1) + 0.01


def test_la690_distinct_similar_lines_not_collapse():
    m = ContextSaturationMetrics()
    distinct = "".join("value_%d = compute_something_with_long_name(%d)\n" % (i, i) for i in range(10))
    assert m.measure_context_collapse(distinct) < 0.3


def test_la690_exact_duplicates_count_as_collapse():
    m = ContextSaturationMetrics()
    dup = "if a:\n" + "".join("    x = 1\n" for _ in range(10))
    distinct = "".join("value_%d = compute_something_with_long_name(%d)\n" % (i, i) for i in range(10))
    assert m.measure_context_collapse(dup) > m.measure_context_collapse(distinct)
