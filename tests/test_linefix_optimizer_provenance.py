"""LA-701/LA-704: optimizer provenance honesty.

LA-701: protection costs, execution frequencies, and classifications
are invented static heuristics -- no measurement anywhere.  LA-704:
proof confidence is a hand-written constant map; booleans select
invented gradient precision.  Both must be labeled for what they are.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_cost_table_labeled():
    src = open(ROOT + "/scripts/optimizer/cost_optimizer.py", encoding="utf-8").read()
    assert "PROTECTION_COSTS_ESTIMATE_BASIS" in src
    assert "expert_estimate_unmeasured_unvalidated" in src


def test_frequency_labeled():
    src = open(ROOT + "/scripts/optimizer/profiler.py", encoding="utf-8").read()
    assert "not a measured execution frequency" in src, \
        "name-prefix frequency guesses must not read as measurements"


def test_proof_confidence_labeled():
    src = open(ROOT + "/scripts/optimizer/proof_aware.py", encoding="utf-8").read()
    assert "CONFIDENCE_VALUES_BASIS" in src
    assert "invented_gradient_constants" in src


def test_optimizer_still_functions():
    """Positive control: frequency estimation still computes."""
    import ast
    from scripts.optimizer.profiler import FunctionProfiler
    p = FunctionProfiler()
    node = ast.parse("def main_loop():\n    pass\n").body[0]
    v = p._estimate_frequency(node)
    assert isinstance(v, float) and v > 0, \
        "frequency estimation machinery must remain functional"
