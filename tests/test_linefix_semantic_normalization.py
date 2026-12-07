"""LA-745/746 regression pins: normalization capture-safety, commutative independence."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.proofs.semantic_preservation import (
    SemanticPreservationProver, _normalize_names,
)


def test_la745_defsite_and_uses_aligned():
    before = "def f(a, b):\n    return a - b\n"
    after = "def f(x, y):\n    return x - y\n"
    _, na = _normalize_names(before, after)
    assert "def f(a, b)" in na
    assert "return a - b" in na


def test_la745_nested_rebind_never_rewritten():
    before = "def f(a):\n    return a\n"
    after = "def f(x):\n    def g(x):\n        return x + 1\n    return x\n"
    _, na = _normalize_names(before, after)
    # nested def's own parameter x is an independent binding -- must survive
    assert "def g(x)" in na
    assert "return x + 1" in na


def test_la745_lambda_rebind_protected():
    before = "def f(a):\n    return a\n"
    after = "def f(x):\n    h = lambda x: x * 2\n    return h(x)\n"
    _, na = _normalize_names(before, after)
    assert "lambda x: x * 2" in na


def test_la746_independent_commutes():
    p = SemanticPreservationProver(timeout_ms=1000)
    ind = ast.parse("a = x + 1\nb = y * 2", mode="exec").body
    assert p._are_commutative(ind[0], ind[1], "a", "b")


def test_la746_dependent_rejected():
    p = SemanticPreservationProver(timeout_ms=1000)
    dep = ast.parse("a = x + 1\nb = a * 2", mode="exec").body
    assert not p._are_commutative(dep[0], dep[1], "a", "b")


def test_la746_side_effects_rejected():
    p = SemanticPreservationProver(timeout_ms=1000)
    eff = ast.parse("a = x + 1\nb = print(a)", mode="exec").body
    assert not p._are_commutative(eff[0], eff[1], "a", "b")


def test_la746_reverse_dependence_rejected():
    p = SemanticPreservationProver(timeout_ms=1000)
    # s1 reads t2's target: reordering inverts use-before-assignment
    dep = ast.parse("a = b + 1\nb = x * 2", mode="exec").body
    assert not p._are_commutative(dep[0], dep[1], "a", "b")
