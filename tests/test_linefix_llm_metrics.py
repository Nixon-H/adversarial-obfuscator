"""LA-688: LLM-metrics honesty labeling.

context_saturation and prompt_resistance presented static AST
heuristics as measurements of transformer attention degradation and
LLM reconstruction resistance.  No model is involved anywhere.  Every
report and docstring must now declare the structural-proxy basis.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_saturation_report_labeled():
    src = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    assert '"measurement_basis": "static_ast_heuristic_not_llm_behavior"' in src
    assert '"validated_against_llm": False' in src


def test_prompt_report_labeled():
    src = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    assert '"measurement_basis": "static_ast_comparison_not_llm_behavior"' in src


def test_module_docstrings_honest():
    cs = open(ROOT + "/scripts/metrics/context_saturation.py", encoding="utf-8").read()
    assert "NOTHING here" in cs and "measures LLM behavior" in cs
    pr = open(ROOT + "/scripts/metrics/prompt_resistance.py", encoding="utf-8").read()
    assert "no model is queried" in pr or "No LLM prompt is constructed" in pr


def test_heuristics_still_compute():
    """Positive control: the structural heuristics still compute."""
    from scripts.metrics.context_saturation import ContextSaturationMetrics
    cs = ContextSaturationMetrics()
    v = cs.measure_attention_degradation("def f():\n    if x:\n        return 1\n    return 0\n")
    assert 0.0 <= v <= 1.0, "the heuristic itself must remain functional"
