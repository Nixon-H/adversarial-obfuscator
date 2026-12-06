"""LA-826: unresolved ROP-compiler input fails closed, never compiles to zero.

Unknown SSA values, unknown variables, unparseable operands, and
non-integer constants all silently compiled to immediate zero -- or
worse, Python's salted hash() minted nondeterministic fake constants.
Every path now routes through the trap-emission contract: warning
recorded, int3 placeholder emitted, strict mode raises.
"""
import ast
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _compiler(varmap=None, strict=False):
    from scripts.rop.rop_compiler import RopCompiler, RopChain
    c = RopCompiler.__new__(RopCompiler)
    c._var_map = varmap or {}
    c.warnings = []
    c.fallback_count = 0
    c.strict = strict
    c._chain = RopChain(entries=[], source_func="pin")
    return c


def test_unknown_variable_traps_not_zero():
    c = _compiler()
    c._resolve_expr(ast.parse("undefined_var", mode="eval").body)
    assert any("unknown-variable" in w for w in c.warnings), \
        "unknown variables compiling to silent zero was LA-826"


def test_string_constant_never_hashed():
    c = _compiler()
    c._resolve_expr(ast.parse('"str"', mode="eval").body)
    assert any("non-int-constant" in w for w in c.warnings), \
        "hashing constants into fake integers was nondeterministic fabrication"


def test_unknown_ssa_value_traps():
    c = _compiler()
    c._var_val("%undefined")
    assert any("unknown-ssa" in w for w in c.warnings)


def test_strict_mode_raises():
    import pytest
    c = _compiler(strict=True)
    with pytest.raises(NotImplementedError):
        c._resolve_expr(ast.parse("nope", mode="eval").body)


def test_positive_control_known_names_resolve():
    """Genuine known values must compile cleanly with no warnings."""
    c = _compiler({"x": 42})
    assert c._resolve_expr(ast.parse("x", mode="eval").body) == 42
    assert not c.warnings
    assert c._resolve_expr(ast.parse("7", mode="eval").body) == 7
