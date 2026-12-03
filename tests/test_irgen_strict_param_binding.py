"""Strict-mode parameter binding in the Python-to-IR compiler.

The strict unresolved-name check exists to fail the build rather than ship
a zero for a genuinely unbound name.  The function compiler only bound
``node.args.args`` -- regular positional parameters -- so any function with
a ``*args``/``**kwargs``/keyword-only/positional-only parameter whose body
referenced it failed strict compilation with e.g. "the IR cannot represent
these names: args", even though the parameter is a bound name in Python.

The emitter's transparent wrappers (``def f(*args, **kwargs): ...``) hit
exactly that false positive.  Because wrapping is applied per-function at
random, the post-test emitter build in CI failed nondeterministically and
local reproductions usually passed.
"""
import pytest

from irgen.compile import UnresolvedNameError, compile_py_to_ir


def _strict(src):
    return compile_py_to_ir(src, strict=True)


def test_vararg_param_is_bound_in_strict_mode():
    _strict("def f(*args):\n    return args\n")


def test_kwarg_param_is_bound_in_strict_mode():
    _strict("def f(**kwargs):\n    return kwargs\n")


def test_vararg_and_kwarg_together():
    _strict("def f(*args, **kwargs):\n    return args\n")


def test_keyword_only_param_is_bound():
    _strict("def f(x, *, key):\n    return key\n")


def test_positional_only_param_is_bound():
    _strict("def f(x, /, y):\n    return x\n")


def test_mixed_signature_all_categories():
    src = (
        "def f(a, /, b, *args, key, **kwargs):\n"
        "    return (a, b, args, key, kwargs)\n"
    )
    module = _strict(src)
    param_names = [name for name, _t in module.functions[0].params]
    for expected in ("a", "b", "args", "key", "kwargs"):
        assert expected in param_names


def test_emitted_transparent_wrapper_shape_compiles_strict():
    # The shape the mutation pipeline emits when it wraps a payload function:
    # a generic-signature wrapper forwarding through ``*args``/``**kwargs``.
    src = (
        "def _impl(x):\n"
        "    return x\n"
        "def wrapped(*args, **kwargs):\n"
        "    return _impl(*args, **kwargs)\n"
    )
    _strict(src)


def test_strict_mode_still_fails_genuinely_unbound_names():
    with pytest.raises(UnresolvedNameError):
        _strict("def f():\n    return genuinely_unbound_name_xyz\n")


def test_strict_mode_still_fails_unbound_even_with_varargs_present():
    # Binding the parameters must not weaken the check for other names.
    with pytest.raises(UnresolvedNameError):
        _strict(
            "def f(*args, **kwargs):\n"
            "    return genuinely_unbound_name_xyz\n"
        )


def test_tuple_unpacking_binds_element_names():
    _strict("def f():\n    a, b = 1, 2\n    return a\n")


def test_starred_unpacking_binds_starred_name():
    _strict("def f():\n    a, *rest = [1, 2]\n    return rest\n")


def test_nested_tuple_unpacking_binds_recursively():
    _strict("def f():\n    (a, (b, c)) = (1, (2, 3))\n    return c\n")


def test_walrus_binds_target_in_strict_mode():
    _strict("def f():\n    if (n := 5) > 1:\n        return n\n")


def test_nested_function_name_is_bound_in_enclosing_scope():
    _strict("def f():\n    def inner():\n        return 1\n    return inner\n")


def test_sibling_nested_function_value_reference_across_scopes():
    # A nested def read as a value inside another nested def -- a closure
    # the IR cannot model, but the name is bound in Python and must not
    # trip the strict check.
    _strict(
        "def f():\n"
        "    def inner():\n"
        "        return 1\n"
        "    def inner2():\n"
        "        return inner\n"
        "    return inner2\n"
    )


def test_strict_still_fails_unbound_after_tuple_unpack():
    with pytest.raises(UnresolvedNameError):
        _strict("def f():\n    a, b = 1, 2\n    return c_undefined\n")


def test_annotated_assignment_binds_target():
    _strict("def f():\n    x: int = 1\n    return x\n")
