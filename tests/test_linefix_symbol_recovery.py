"""LA-327 regression pins: symbol recovery credit requires structural
identification — prose occurrences of common words are not recovery."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ALB = os.path.join(os.path.dirname(__file__), "..", "scripts", "benchmark",
                   "ai_layer_bench.py")


def test_no_prose_union():
    src = open(ALB).read()
    assert "prose_recovered" not in src
    assert "set(recovered) | set(" not in src


def test_prose_noise_zero_behavioral():
    from scripts.benchmark.ai_layer_bench import _score
    r = _score("the main function seems to classify and deliver cached data", None)
    assert r["recall"] == 0.0


def test_structural_credit_behavioral():
    from scripts.benchmark.ai_layer_bench import _score, GROUND_TRUTH
    r = _score("", {"names": ["main", "classify"], "purpose": "", "secrets": []})
    assert abs(r["recall"] - 2.0 / len(GROUND_TRUTH)) < 1e-3  # score rounds to 4dp


def test_negation_not_credited():
    # the audit's key case: negation/explanation is not recovery even
    # when the word appears in the names field context-free prose
    from scripts.benchmark.ai_layer_bench import _score
    r = _score("I could not recover main or any other symbols", None)
    assert r["recall"] == 0.0
