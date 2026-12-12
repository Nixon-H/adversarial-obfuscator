"""Strict-binder regression pins: module-level compound-statement bindings.

Python has no block scope -- a name bound in a module-level ``for`` target,
``with`` item, ``if``/``try`` body, walrus or match capture is a module
global exactly like a bare top-level assignment.  The pre-scan in
``_register_module_global_bindings`` used to see only simple top-level
assigns, so a function reading such a name was misclassified unresolved
and strict mode rejected valid programs.  This was the vm-dispatch
matrix-lane failure of 2026-12-10: the scrambled spelling ``v_8b0f2ba7``
reported by CI was a module-level binding of exactly this shape, renamed
by the variant-pool scramble (which legitimately renames every non-fixed
bound name, including module-level compound-statement bindings).

Negative pins matter as much as positive ones here: the fix must not
over-approximate.  Names bound only inside nested function/lambda scopes
are NOT module globals, and genuinely unbound names must still fail
strict compilation -- that check is the entire point of strict mode.
"""

import pytest

from irgen.compile import UnresolvedNameError, compile_py_to_ir


def _strict(src):
    return compile_py_to_ir(src, strict=True)


def test_module_for_target_visible_in_function():
    _strict("for x in [1, 2]:\n    pass\ndef f():\n    return x\n")


def test_module_if_body_assign_visible_in_function():
    _strict("if True:\n    y = 5\ndef f():\n    return y\n")


def test_module_try_body_assign_visible_in_function():
    _strict("try:\n    z = 1\nexcept Exception:\n    pass\ndef f():\n    return z\n")


def test_module_with_item_visible_in_function():
    _strict("import io\nwith io.BytesIO() as w:\n    pass\ndef f():\n    return w\n")


def test_module_walrus_visible_in_function():
    _strict("if (q := 5):\n    pass\ndef f():\n    return q\n")


def test_module_nested_compound_assign_visible_in_function():
    _strict("if True:\n    for n in [1]:\n        pass\ndef f():\n    return n\n")


def test_module_tuple_unpack_in_if_visible_in_function():
    _strict("if True:\n    a, b = 1, 2\ndef f():\n    return (a, b)\n")


def test_module_while_body_assign_visible_in_function():
    _strict("while False:\n    u = 3\ndef f():\n    return u\n")


def test_genuinely_unbound_name_still_rejected():
    with pytest.raises(UnresolvedNameError):
        _strict("def f():\n    return never_defined\n")


def test_function_local_binding_does_not_leak_to_module():
    with pytest.raises(UnresolvedNameError):
        _strict("def g():\n    h = 1\ndef f():\n    return h\n")


def test_nested_function_walrus_does_not_leak_to_module():
    with pytest.raises(UnresolvedNameError):
        _strict("if True:\n    def g():\n        return (m := 1)\ndef f():\n    return m\n")


def test_lambda_local_binding_does_not_leak_to_module():
    with pytest.raises(UnresolvedNameError):
        _strict("cb = lambda: (lam_v := 1)\ndef f():\n    return lam_v\n")


# ── Try-scope-aware strictness (v_8b0f2ba7 evidence, 2026-12-11) ─────────
#
# CI flag-matrix evidence (failing---optimize-ubuntu-latest-py3.10): the
# pipeline's own output did not compile strict because intentionally
# injected crash-and-catch noise reads names that are genuinely unbindable
# -- inside a try body the NameError is exactly what the handler exists to
# catch, which is valid Python.  The IR has no exception mechanism at all
# (try bodies compile inline as if they always succeed), so the opaque-zero
# substitution there is consistent with the existing model.  Outside a try
# the same read is scaffolding loss or a crashing program and must still
# fail strict compilation.


def test_try_wrapped_unresolvable_read_compiles_strict():
    _strict(
        "def noise():\n"
        "    try:\n"
        "        x = len('a') / 8 / v_8b0f2ba7\n"
        "    except Exception:\n"
        "        pass\n"
    )


def test_opaque_guarded_try_noise_compiles_strict():
    # The exact captured shape: MBA-identity opaque guards over a
    # try-wrapped read of a name bound only inside an unrelated function.
    _strict(
        "def other():\n"
        "    for v_8b0f2ba7 in range(4):\n"
        "        y = v_8b0f2ba7\n"
        "\n"
        "def noise():\n"
        "    if 20 * (185 + 40) == 20 * 185 + 20 * 40:\n"
        "        try:\n"
        "            x = len('a') / 8 / v_8b0f2ba7\n"
        "        except Exception:\n"
        "            pass\n"
    )


def test_bare_unresolvable_read_still_fails_strict():
    with pytest.raises(UnresolvedNameError):
        _strict("def noise():\n    x = len('a') / 8 / v_8b0f2ba7\n")


def test_one_unprotected_read_anywhere_still_fails_strict():
    # A name read inside a try in one place but bare in another must
    # still reject: the unprotected read is the defect signal.
    with pytest.raises(UnresolvedNameError):
        _strict(
            "def noise():\n"
            "    try:\n"
            "        x = v_8b0f2ba7\n"
            "    except Exception:\n"
            "        pass\n"
            "    y = v_8b0f2ba7\n"
        )


def test_handler_internal_unresolvable_read_compiles_strict():
    _strict(
        "def noise():\n"
        "    try:\n"
        "        pass\n"
        "    except Exception:\n"
        "        x = v_8b0f2ba7\n"
    )


# ── TryStar (except*) dispatch — silent-drop miscompile fixed 2026-12-11 ──
#
# ast.TryStar is not a subclass of ast.Try, and no dispatch matched it:
# the whole statement was silently skipped, so body statements vanished
# from the IR while lexically pre-registered locals read back as the
# opaque zero — a fail-open miscompile.  These pins require 3.11+.


def test_trystar_body_statements_compile():
    pytest.importorskip("ast", minversion=None)  # ast always present
    import sys as _sys
    if _sys.version_info < (3, 11):
        pytest.skip("except* requires Python 3.11+")
    import irgen.compile as C
    seen = []
    orig = C.IrCompiler._compile_stmt
    def traced(self, stmt):
        seen.append(type(stmt).__name__)
        return orig(self, stmt)
    C.IrCompiler._compile_stmt = traced
    try:
        _strict(
            "def f():\n"
            "    try:\n"
            "        x = 1\n"
            "    except* Exception:\n"
            "        pass\n"
            "    return x\n"
        )
    finally:
        C.IrCompiler._compile_stmt = orig
    assert "Assign" in seen, "except* body statements still dropped from the IR"


def test_trystar_unresolvable_read_inside_compiles_strict():
    import sys as _sys
    if _sys.version_info < (3, 11):
        pytest.skip("except* requires Python 3.11+")
    _strict(
        "def f():\n"
        "    try:\n"
        "        x = v_foreign_ts\n"
        "    except* Exception:\n"
        "        pass\n"
        "    return 1\n"
    )
