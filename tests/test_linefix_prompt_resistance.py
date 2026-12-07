"""LA-691/692 regression pins: prompt-resistance naming/docstring measurement."""
import sys

sys.path.insert(0, ".")
from scripts.metrics.prompt_resistance import PromptResistanceMetrics


def test_la691_scrambled_names_lower_than_words():
    m = PromptResistanceMetrics()
    scrambled = "def xqz():\n    return 1\ndef wvk():\n    return 2\n"
    meaningful = "def compute_total():\n    return 1\ndef render_output():\n    return 2\n"
    assert m.measure_semantic_recoverability(meaningful) > m.measure_semantic_recoverability(scrambled)


def test_la691_uses_not_counted_as_definitions():
    # one meaningful function referenced many times must not inflate clarity
    m = PromptResistanceMetrics()
    heavy_use = "def compute_total():\n    return compute_total_helper()\n" + "".join(
        "x%d = compute_total\n" % i for i in range(20))
    ratio = m.measure_semantic_recoverability(heavy_use)
    assert ratio < 1.0, "use-counting inflation must be gone"


def test_la692_doc_ratio_bounded():
    m = PromptResistanceMetrics()
    classy = 'class A:\n    """doc"""\n    pass\nclass B:\n    """doc"""\n    pass\n'
    assert m.measure_semantic_recoverability(classy) <= 1.0


def test_la692_denominator_includes_classdefs():
    src = open("scripts/metrics/prompt_resistance.py").read()
    assert "ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))" in src
