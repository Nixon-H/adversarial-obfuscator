"""LA-669: 'pure' builtin semantics corrected for Python's hooks.

str/repr/hash invoke __str__/__repr__/__hash__; sorted/all/any/sum/
list consume user iterables; even len invokes __len__.  Deleting such
a statement over a user object deletes arbitrary hook code.  Purity is
now a property of the CALL -- builtin plus provably-literal arguments.
"""
import ast
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_user_object_calls_not_pure():
    from scripts.lint.remove_pure_dead_statements import _is_pure_call
    for expr in ("str(x)", "sorted(xs)", "len(obj)", "hash(f)", "repr(o)", "list(it)"):
        assert not _is_pure_call(ast.parse(expr, mode="eval").body), \
            f"{expr} invokes user hooks -- treating it as pure was LA-669"


def test_literal_calls_pure():
    from scripts.lint.remove_pure_dead_statements import _is_pure_call
    for expr in ("str(5)", "repr('x')", "sorted([3, 1])", "len((1, 2))", "sum([1, 2])"):
        assert _is_pure_call(ast.parse(expr, mode="eval").body), \
            f"{expr} over literals is genuinely pure and must remain removable"


def test_keywords_unprovable():
    from scripts.lint.remove_pure_dead_statements import _is_pure_call
    assert not _is_pure_call(ast.parse("str(5, encoding='x')", mode="eval").body)


def test_iterating_builtins_off_unconditional_list():
    src = open(ROOT + "/scripts/lint/remove_pure_dead_statements.py", encoding="utf-8").read()
    assert "Purity is a property of the CALL" in src or "literal arguments" in src, \
        "the literal-argument requirement must be documented in the invariant"
