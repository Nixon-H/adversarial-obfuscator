"""Strict-mode closure free-variable binding in the Python-to-IR compiler.

The strict unresolved-name check validates lexical BOUNDNESS, not
representability: a name bound in a lexically enclosing function scope is a
bound name in Python (the E in LEGB).  The IR has no closure-cell model --
nested functions are hoisted to module-level IR functions -- so the shared
mutable binding cannot be represented.  That is the documented ceiling, the
same one class values, builtin values, and cross-scope nested-def references
already resolve through: an opaque handle, never a strict-mode rejection and
never an unrecorded silent zero.

Before the fix, EVERY non-constant closure free variable was recorded as
unresolved: lenient mode silently compiled it to the integer 0, and strict
mode raised ``UnresolvedNameError``.  The VM-dispatch emitter's threaded
handlers (``_h_del``/``_h_poph``/``_h_load`` ...) close over interpreter
state (``_missing``, ``_hs``) bound in the enclosing VM function, so every
strict IR compile of VM-dispatched pipeline output failed with::

    UnresolvedNameError: the IR cannot represent these names: _hs, _missing

The negative controls matter as much as the positive ones: the resolution is
lexical, not a global allowlist.  A name bound only in a SIBLING scope, or
only inside a nested function that does not enclose the use, is still
genuinely unresolved and must still fail strict mode.
"""
import pytest

from irgen.compile import IrCompiler, UnresolvedNameError, compile_py_to_ir
import ast


def _strict(src):
    return compile_py_to_ir(src, strict=True)


# ---------------------------------------------------------------------------
# Positive controls: lexically bound closure free variables must compile.
# ---------------------------------------------------------------------------

def test_strict_accepts_list_closure_read():
    _strict(
        "def outer():\n"
        "    xs = []\n"
        "    def inner():\n"
        "        return xs\n"
        "    return inner\n"
    )


def test_strict_accepts_object_sentinel_closure_read():
    _strict(
        "def outer():\n"
        "    missing = object()\n"
        "    def inner():\n"
        "        return missing\n"
        "    return inner\n"
    )


def test_strict_accepts_computed_value_closure_read():
    _strict(
        "def outer():\n"
        "    state = {}\n"
        "    def inner():\n"
        "        return state\n"
        "    return inner\n"
    )


def test_strict_accepts_enclosing_param_read_in_nested():
    # Parameters of the enclosing function are lexically bound there; a
    # nested function reading one reads a closure free variable.
    _strict(
        "def outer(x):\n"
        "    def inner():\n"
        "        return x\n"
        "    return inner\n"
    )


def test_strict_accepts_nonlocal_read():
    _strict(
        "def outer():\n"
        "    x = []\n"
        "    def inner():\n"
        "        nonlocal x\n"
        "        return x\n"
        "    return inner\n"
    )


def test_strict_accepts_deeply_nested_closure_read():
    # LEGB chains through every enclosing function scope, not just the
    # immediate parent.
    _strict(
        "def outer():\n"
        "    acc = []\n"
        "    def mid():\n"
        "        def inner():\n"
        "            return acc\n"
        "        return inner\n"
        "    return mid\n"
    )


def test_strict_accepts_vm_handler_scaffolding_shape():
    # The distilled shape the VM-dispatch emitter generates: threaded
    # handlers closing over interpreter state bound in the enclosing
    # function.  This is the exact ``_hs``/``_missing`` failure shape of
    # the seeded-pipeline reproduction.
    src = (
        "def vmexec(a, b):\n"
        "    missing = object()\n"
        "    hs = []\n"
        "    slots = [missing] * 2\n"
        "    slots[0] = a\n"
        "    slots[1] = b\n"
        "    def h_del(st):\n"
        "        s, k, c, p, r = st\n"
        "        if s[c[p][1]] is missing:\n"
        "            raise RuntimeError('unbound')\n"
        "        s[c[p][1]] = missing\n"
        "        return p + 1\n"
        "    def h_poph(st):\n"
        "        s, k, c, p, r = st\n"
        "        hs.pop()\n"
        "        return p + 1\n"
        "    handlers = {34: h_del, 112: h_poph}\n"
        "    st = [slots, [], (), 0, [None]]\n"
        "    n = 0\n"
        "    while st[3] < n:\n"
        "        op = 34\n"
        "        h = handlers.get(op)\n"
        "        if h is None:\n"
        "            raise RuntimeError('bad opcode')\n"
        "        try:\n"
        "            st[3] = h(st)\n"
        "        except BaseException:\n"
        "            if hs:\n"
        "                pc, d = hs.pop()\n"
        "                st[3] = pc\n"
        "            else:\n"
        "                raise\n"
        "    return st[4][0]\n"
    )
    _strict(src)


def test_closure_constant_still_resolves_exactly():
    # Scalar constants in the enclosing scope already resolved exactly
    # before the fix; that channel must not regress to opaque.
    module = _strict(
        "def outer():\n"
        "    mask = 255\n"
        "    def inner():\n"
        "        return mask\n"
        "    return inner\n"
    )
    text = str(module)
    assert "255" in text


def test_nested_local_shadows_enclosing():
    # A name bound in the nested function itself is ITS local in Python;
    # the enclosing binding is shadowed.  Binding must not fail either way.
    _strict(
        "def outer():\n"
        "    x = []\n"
        "    def inner():\n"
        "        x = 1\n"
        "        return x\n"
        "    return inner\n"
    )


def test_enclosing_binding_shadows_module_global_per_python():
    # LEGB: the enclosing binding wins over the module global.  Strict mode
    # must accept -- the name is bound -- regardless of which binding the
    # IR's documented ceiling materializes.
    _strict(
        "state = 0\n"
        "def outer():\n"
        "    state = []\n"
        "    def inner():\n"
        "        return state\n"
        "    return inner\n"
    )


def test_lenient_mode_still_compiles_closures():
    module = compile_py_to_ir(
        "def outer():\n"
        "    xs = []\n"
        "    def inner():\n"
        "        return xs\n"
        "    return inner\n",
        strict=False,
    )
    assert module is not None


def test_closure_read_is_opaque_handle_not_unresolved_record():
    # The compiler must not even RECORD a lexically bound closure read as
    # unresolved -- strict mode reads that list verbatim.
    compiler = IrCompiler(strict=True)
    compiler.compile(ast.parse(
        "def outer():\n"
        "    xs = []\n"
        "    def inner():\n"
        "        return xs\n"
        "    return inner\n"
    ))
    assert compiler.unresolved == []


# ---------------------------------------------------------------------------
# Negative controls: names bound nowhere along the lexical chain must still
# fail strict mode.  The resolution is lexical, not a global allowlist.
# ---------------------------------------------------------------------------

def test_strict_still_rejects_name_bound_only_in_sibling_scope():
    with pytest.raises(UnresolvedNameError):
        _strict(
            "def a():\n"
            "    hidden = []\n"
            "def b():\n"
            "    def inner():\n"
            "        return hidden\n"
            "    return inner\n"
        )


def test_strict_still_rejects_name_bound_only_inside_nested_scope():
    # A nested function's own locals do not leak into the enclosing scope.
    with pytest.raises(UnresolvedNameError):
        _strict(
            "def outer():\n"
            "    def inner():\n"
            "        y = []\n"
            "        return y\n"
            "    return y\n"
        )


def test_strict_still_rejects_genuinely_unbound_name_in_nested():
    with pytest.raises(UnresolvedNameError):
        _strict(
            "def outer():\n"
            "    xs = []\n"
            "    def inner():\n"
            "        return genuinely_unbound_xyz\n"
            "    return inner\n"
        )


def test_strict_still_rejects_unbound_in_flat_function():
    with pytest.raises(UnresolvedNameError):
        _strict("def f():\n    return genuinely_unbound_xyz\n")
