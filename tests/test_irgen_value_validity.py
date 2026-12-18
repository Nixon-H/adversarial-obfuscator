"""A bare string constant is never a valid LLVM integer operand.

The shadow-build/build-linux lanes died at llc with "expected value
token" (2026-11-30) because irgen emitted string constants as operands
of numeric instructions -- the GEP index class first (`i32 ""`), then
the same shape in arithmetic, branch conditions, returns, boolean
contexts and phis.  Each class is pinned here at the irgen level, and
the module-entry dominance wiring is pinned because it silently never
fired for module-level code.
"""

from irgen.compile import compile_py_to_ir, ir_module_to_text


def _ir(src):
    return ir_module_to_text(compile_py_to_ir(src))


def _no_string_in_numeric_position(ir_text):
    """No numeric instruction may carry a bare string literal operand."""
    bad = []
    for line in ir_text.splitlines():
        s = line.strip()
        for op in ("add", "sub", "mul", "div", "mod", "and", "or", "xor",
                   "shl", "shr", "eq", "ne", "lt", "le", "gt", "ge"):
            if s.startswith("%") and f"= {op} " in s and '"' in s:
                bad.append(s)
        if s.startswith("ret i32") and '"' in s:
            bad.append(s)
        if s.startswith("br i1") and '"' in s:
            bad.append(s)
        if "gep" in s and '"' in s:
            bad.append(s)
    return bad


def test_string_multiplication_folds_or_calls_runtime():
    out = _ir('x = "ab" * 3\n')
    assert not _no_string_in_numeric_position(out)
    # exact constant folding: the repetition is decidable at compile time
    assert '"ababab"' in out


def test_string_multiplication_runtime_count_is_a_runtime_call():
    out = _ir('n = 3\nx = "ab" * n\n')
    assert not _no_string_in_numeric_position(out)
    assert "__builtin_repeat" in out


def test_string_constant_in_if_condition_folds():
    out = _ir('if "abc":\n    x = 1\n')
    assert not _no_string_in_numeric_position(out)


def test_empty_string_condition_folds_false():
    out = _ir('if "":\n    x = 1\nelse:\n    x = 2\n')
    assert not _no_string_in_numeric_position(out)
    assert "br i1 0" in out


def test_nonempty_string_condition_folds_true():
    out = _ir('if "abc":\n    x = 1\nelse:\n    x = 2\n')
    assert "br i1 1" in out


def test_string_return_materializes_handle():
    out = _ir('def f():\n    return "abc"\n')
    assert not _no_string_in_numeric_position(out)
    assert "__str_const" in out


def test_string_not_folds():
    assert not _no_string_in_numeric_position(_ir('x = not "abc"\n'))
    assert not _no_string_in_numeric_position(_ir('x = not ""\n'))


def test_boolop_string_operands_materialize():
    out = _ir('x = "a" or "b"\n')
    assert not _no_string_in_numeric_position(out)
    assert "__str_const" in out


def test_or_default_pattern_materializes():
    # the realistic customer shape: `name = given or "default"`
    out = _ir('x = 0\ny = x or "default"\n')
    assert not _no_string_in_numeric_position(out)


def test_while_string_condition_folds():
    assert not _no_string_in_numeric_position(_ir('while "x":\n    break\n'))


def test_typeerror_arithmetic_still_emits_valid_ir():
    # `"a" - 1` raises TypeError in Python but parses fine; the IR must
    # not carry the literal into integer arithmetic regardless
    assert not _no_string_in_numeric_position(_ir('x = "a" - 1\n'))


def test_module_level_conditional_first_assignment_dominates():
    """A module-level conditional first assignment must not strand SSA.

    Module-level names are Python globals, so x must materialise as a
    module global: the stores in either branch then reference storage
    that dominates every use by construction, and the module cannot
    hit llc "input module cannot be verified" on pure-integer customer
    code.  (An earlier design pinned an alloca in the entry block; the
    global materialisation is the current dominance-safe mechanism.)
    """
    out = _ir('c = 1\nif c:\n    x = 1\nelse:\n    x = 2\n')
    assert "__nx_modvar" in out, "module-level x must materialise as a module global"
    store_lines = [ln.strip() for ln in out.splitlines()
                   if ln.strip().startswith("store") and "__nx_modvar" in ln]
    assert len(store_lines) >= 2, (
        "both branches must store x through the module global, got: %r" % store_lines)


def test_function_level_conditional_first_assignment_dominates():
    out = _ir('def f():\n    if 1:\n        z = 1\n    else:\n        z = 2\n    return z\n')
    assert not _no_string_in_numeric_position(out)


def _no_float_in_integer_position(ir_text):
    """No integer-typed instruction may carry a float constant operand."""
    bad = []
    for line in ir_text.splitlines():
        s = line.strip()
        for op in ("add", "sub", "mul", "div", "mod", "eq", "ne", "lt",
                   "le", "gt", "ge"):
            if (f" {op} i32 " in s or f"= {op} i32 " in s) and \
                    any(c in s for c in (".0", ".1", ".5", ".9")) and '"' not in s:
                bad.append(s)
    return bad


def test_float_constant_in_int_arith_promotes():
    out = _ir('x = 1.5 + 2\n')
    assert not _no_float_in_integer_position(out)
    # promotion is Python's semantics: sitofp the integer side
    assert "sitofp" in out


def test_mixed_compare_promotes_to_double():
    out = _ir('x = 1\nif x < 1.5:\n    y = 2\n')
    assert not _no_float_in_integer_position(out)
    # the comparison must be double-typed so llvmgen emits fcmp, not
    # the invalid `icmp slt double` nor a float constant in icmp
    assert "lt double" in out


def test_unary_minus_float_uses_float_type():
    out = _ir('x = -0.0\n')
    assert "sub i32 0, 0.0" not in out


def test_float_var_negation_assembles_type_consistently():
    out = _ir('a = 1.5\nx = -a\n')
    # LA-1339: the trailing `or "sub" in out` accepted ANY output
    # containing the substring -- including invalidly-typed IR. Measured
    # real emission: the float is truncated at store time (fptosi), the
    # negation subtracts the i32-typed load. Pin that type-consistency
    # contract exactly: no float constant in integer subtraction, and the
    # negation operand must be the integer load.
    assert "sub i32 0, 0.0" not in out, (
        "float constant in integer subtraction -- invalid IR")
    assert "fptosi double" in out, (
        "the integer compilation model truncates floats at store time; "
        "a missing conversion means the type discipline changed")
    import re as _re
    m = _re.search(r"sub i32 0, (%\d+)", out)
    assert m, "variable negation must subtract an i32 operand, got: " + \
        "\n".join(l for l in out.splitlines() if "sub" in l)
