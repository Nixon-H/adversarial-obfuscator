"""LA-953: matched-callable experiment equalizes the attacker universe.

Padding was driven by AST-counted module-level callables k (classes
included, imports/aliases/closures excluded) while the attacker probes
types.FunctionType bindings m -- the universes diverge, so equalizing k
left the probed candidate base mismatched across families.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_equalise_targets_attacker_universe():
    src = open(ROOT + "/scripts/transfer/matched_external.py", encoding="utf-8").read()
    assert '["m"] for f, _ in FAMILIES' in src, \
        "equalizing the AST count k rather than attacker universe m was LA-953"
    # k must not drive the pad arithmetic anywhere in equalise
    eq = src[src.index("def equalise"):src.index("def matched")]
    assert '["k"]' not in eq


def test_universes_genuinely_diverge():
    from scripts.transfer.matched_external import callable_count, probed_candidates
    code = ("from functools import lru_cache\n"
            "class C:\n    pass\n"
            "def real():\n    return 1\n"
            "alias = real\n")
    assert callable_count(code) != probed_candidates(code), \
        "the pin only means something because the universes diverge"


def test_positive_control_pads_join_attacker_universe():
    """Pad functions are module-level defs -> FunctionType -> probed."""
    from scripts.transfer.matched_external import add_pads, probed_candidates
    base = "def real():\n    return 1\n"
    padded = add_pads(base, 2)
    assert probed_candidates(padded) == probed_candidates(base) + 2
