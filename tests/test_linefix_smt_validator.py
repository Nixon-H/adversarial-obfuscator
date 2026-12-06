"""LA-1002/1003: SMT validator semantic correctness.

LA-1002: assignments constrained the SAME z3 variable as the input, so
`if c: x = 1; return x` validated as equivalent to `return x` --
overwrite certified as no-op.  Genuine SSA versioning now: writes mint
fresh versions, reads resolve current versions, branches merge through
phi nodes.
LA-1003: constants masked to 64 bits equated Python ints differing by
2**64.  Out-of-range constants now refuse as honestly unsupported.
"""
import ast
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _v():
    from scripts.validation.mba_validator import MBAValidator
    return MBAValidator()


def _fn(src):
    return ast.parse(src).body[0]


def test_overwrite_not_certified_as_noop():
    a = _fn("def f(x, c):\n    if c:\n        x = 1\n    return x\n")
    b = _fn("def f(x, c):\n    return x\n")
    assert _v().validate(a, b) is False, \
        "overwrite-as-noop certification was LA-1002"


def test_positive_control_genuine_equivalence():
    c1 = _fn("def f(x):\n    return x + x\n")
    c2 = _fn("def f(x):\n    return 2 * x\n")
    assert _v().validate(c1, c2) is True


def test_reassignment_encodes_via_ssa():
    d1 = _fn("def f(x):\n    x = x + 1\n    return x\n")
    d2 = _fn("def f(x):\n    return x + 1\n")
    assert _v().validate(d1, d2) is True, \
        "SSA must handle reassignment, previously unencodable"


def test_out_of_range_constant_refuses():
    from scripts.validation.ast_to_smt import ASTToSMT, _SmtUnsupported
    try:
        ASTToSMT()._translate_expr(ast.parse("x + %d" % (2**64), mode="eval").body)
        raise SystemExit("silent masking was LA-1003")
    except _SmtUnsupported:
        pass


def test_positive_control_in_range_constant():
    from scripts.validation.ast_to_smt import ASTToSMT
    assert ASTToSMT()._translate_expr(ast.parse("x + 42", mode="eval").body) is not None

"""LA-1004 additions."""


def _v2():
    from scripts.validation.mba_validator import MBAValidator
    return MBAValidator()


def _fn2(src):
    return ast.parse(src).body[0]


def test_discarded_call_deletion_not_equivalent():
    a = _fn2("def f():\n    g()\n    return 1\n")
    b = _fn2("def f():\n    return 1\n")
    assert _v2().validate(a, b) is False, \
        "certifying side-effect deletion was LA-1004"


def test_positive_control_congruent_calls():
    d1 = _fn2("def f(x):\n    return h(x) + h(x)\n")
    d2 = _fn2("def f(x):\n    return 2 * h(x)\n")
    assert _v2().validate(d1, d2) is True, \
        "identical calls must share one uninterpreted result"


def test_discarded_call_declines_in_encoding():
    from scripts.validation.ast_to_smt import ASTToSMT, _SmtUnsupported
    try:
        ASTToSMT().translate(_fn2("def f():\n    g()\n    return 1\n"))
        raise SystemExit("discarded calls must decline")
    except _SmtUnsupported:
        pass
