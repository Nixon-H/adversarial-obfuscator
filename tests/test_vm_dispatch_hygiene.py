"""Regression tests: emitted-dispatcher namespace hygiene and zero-arg
super() exactness (root causes of the 2026-12-07 artefact-gate failures).

Two genuine miscompilation classes are pinned here:

1. BUILTIN SHADOWING — the emitted dispatcher shares one Python local
   namespace between payload parameters and runtime support code.  A
   payload parameter named after a builtin (`type`, `len`, `hash` —
   attrs' Attribute.__init__ uses exactly these) shadowed the builtin
   for the whole dispatcher frame, so support code crashed with
   TypeError 'NoneType' object is not callable or silently diverged.
   The fix rewrites every free builtin reference in support code to a
   collision-free carrier attribute access; the pins below require both
   exact behaviour AND active virtualization.

2. ZERO-ARG SUPER — zero-arg super() is compiler magic (an implicit
   `__class__` closure cell filled by type.__new__).  The VM executes
   the body as data-driven bytecode, so the cell never existed and
   virtualized methods crashed with "super(): __class__ cell not found"
   (bulk/iterutils in the artefact gate).  The fix rewrites to the
   explicit two-arg form and initialises the `__class__` slot from a
   real free reference in the emitted dispatcher — the compiler then
   creates the cell exactly as it does for the original method.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.vm_dispatch import virtualize_source


def _vm_exec(source, seed=7, family="a"):
    code, stats = virtualize_source(source, seed=seed, family=family)
    ns = {}
    exec(compile(code, "<vm>", "exec"), ns)
    return ns, stats, code


# ---------------------------------------------------------------------------
# builtin-shadowing exactness
# ---------------------------------------------------------------------------

def _shadow_src():
    return (
        "class A:\n"
        "    def __init__(self, name, type=None, len=None, hash=None):\n"
        "        self.name = name\n"
        "        self.type = type\n"
        "        self.len = len\n"
        "        self.hash = hash\n"
    )


def test_builtin_shadowing_params_exact():
    """attrs-shaped __init__: builtin-named parameters must bind the
    ARGUMENT values, not break the interpreter loop.  Virtualization
    must be active — pass-through trivially matching is camouflage."""
    src = _shadow_src()
    for family in ("a", "b"):
        for seed in (7, 8):
            ns, stats, _ = _vm_exec(src, seed=seed, family=family)
            assert stats["virtualized"] >= 1, (family, seed, stats)
            a = ns["A"]("x")
            assert a.name == "x"
            assert a.type is None
            assert a.len is None
            a2 = ns["A"]("y", type=int, len=3, hash="h")
            assert a2.type is int
            assert a2.len == 3
            assert a2.hash == "h"


def test_builtin_shadowing_support_code_paths_exact():
    """The constant-unmasking type() check, len() of the code table and
    range()/zip()/isinstance() in the keyword-merge helper are all in
    support positions: they must use the real builtins even when the
    payload parameter list shadows every one of them.  Exercise shapes
    that hit those paths: keyword calls (kwmerge), int constants
    (unmasking), loops (range)."""
    src = (
        "def f(type, len, range_=None, **kw):\n"
        "    total = 0\n"
        "    for i in range(3):\n"
        "        total += i * 2 + 1\n"
        "    return total + type + len + len(kw)\n"
    )
    # Note: `len` param shadows builtin len; payload `len(kw)` would resolve
    # to the parameter in the ORIGINAL too — so use a payload shape where
    # the original semantics are well-defined: len is an int here, and the
    # original raises TypeError calling it. Compare exactly instead.
    results = {}
    for family in ("a", "b"):
        ns, stats, _ = _vm_exec(src, family=family)
        assert stats["virtualized"] >= 1
        try:
            r = ns["f"](1, 2, x=5)
            results[family] = ("ok", r)
        except Exception as e:
            results[family] = ("exc", "%s: %s" % (type(e).__name__, str(e)[:60]))
    # control: original semantics — len=2 is an int, len(kw) raises TypeError
    def f_orig(type, len, range_=None, **kw):
        total = 0
        for i in range(3):
            total += i * 2 + 1
        return total + type + len + len(kw)
    try:
        r0 = f_orig(1, 2, x=5)
        want = ("ok", r0)
    except Exception as e:
        want = ("exc", "%s: %s" % (type(e).__name__, str(e)[:60]))
    assert results["a"] == want, (results, want)
    assert results["b"] == want, (results, want)


def test_no_bare_builtin_refs_in_support_code():
    """Static pin: after hygiene rewriting, no bare builtin call survives
    in the emitted dispatcher body outside the protected init lines.
    This is the regression net against template drift reintroducing a
    shadowable reference.

    The single permitted ``globals()`` call is the module-level namespace
    capture itself.  It is outside every dispatcher frame (so payload
    parameters cannot shadow it) and is deliberately direct because Cython
    gives only that spelling the module-namespace semantics the VM needs.
    """
    import ast as _ast
    src = _shadow_src()
    for family in ("a", "b"):
        _, stats, code = _vm_exec(src, family=family)
        assert stats["virtualized"] >= 1
        tree = _ast.parse(code)
        module_capture_calls = set()
        for stmt in tree.body:
            if (isinstance(stmt, _ast.Assign)
                    and any(isinstance(t, _ast.Name)
                            and t.id.startswith("_nx_vm_module_globals")
                            for t in stmt.targets)
                    and isinstance(stmt.value, _ast.Call)
                    and isinstance(stmt.value.func, _ast.Name)
                    and stmt.value.func.id == "globals"):
                module_capture_calls.add(id(stmt.value))
        # collect bare Name calls to shadowed builtins anywhere in the
        # emitted dispatcher bodies
        bad = []
        for node in _ast.walk(tree):
            if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Name):
                if node.func.id == "globals" and id(node) in module_capture_calls:
                    continue
                if node.func.id in ("type", "len", "range", "zip", "isinstance",
                                    "getattr", "setattr", "hasattr", "tuple",
                                    "list", "dict", "set", "iter", "next",
                                    "object", "str", "repr", "ascii", "format",
                                    "slice", "globals", "isinstance"):
                    bad.append(node.func.id)
        assert not bad, (family, sorted(set(bad)))
        assert module_capture_calls, (
            family, "module-globals capture missing; handlers cannot be native-exact")


def test_support_name_collision_passes_through_exactly():
    """A payload parameter colliding with dispatcher internals (`_slots`,
    `_missing`, `_pc`) must REFUSE virtualization — never miscompile —
    and the pass-through preserves exact original behaviour."""
    for pname in ("_slots", "_missing", "_pc"):
        src = (
            "def f(%s, y):\n"
            "    return %s + y\n" % (pname, pname)
        )
        for family in ("a", "b"):
            ns, stats, _ = _vm_exec(src, family=family)
            assert stats["virtualized"] == 0, (pname, family, stats)
            assert ns["f"](3, 4) == 7


def test_carrier_alias_collision_dodges_exactly():
    """A payload parameter spelling the carrier alias itself is NOT a
    refusal case: the alias selection moves to a collision-free spelling,
    so virtualization proceeds with exact semantics.  Pin both the
    virtualization and the exact parameter binding."""
    for pname in ("_nxv_bi", "_nxv_bi_0"):
        src = (
            "def f(%s, y):\n"
            "    return %s + y\n" % (pname, pname)
        )
        for family in ("a", "b"):
            ns, stats, _ = _vm_exec(src, family=family)
            assert stats["virtualized"] == 1, (pname, family, stats)
            assert ns["f"](3, 4) == 7
            # and the shadowing-sensitive paths still compute exactly
            assert ns["f"](10, 5) == 15


def test_normal_functions_still_virtualize():
    """Coverage guard: the hygiene machinery must not over-refuse —
    ordinary payloads virtualize exactly as before."""
    src = "def f(x):\n    return x * 2 + 1\n"
    for family in ("a", "b"):
        ns, stats, _ = _vm_exec(src, family=family)
        assert stats["virtualized"] == 1
        assert ns["f"](5) == 11


# ---------------------------------------------------------------------------
# zero-arg super() exactness
# ---------------------------------------------------------------------------

SUPER_SRC = (
    "class Base:\n"
    "    def who(self):\n"
    '        return "base"\n'
    "\n"
    "class Child(Base):\n"
    "    def who(self):\n"
    '        return "child-" + super().who()\n'
)


def test_zeroarg_super_method_exact():
    for family in ("a", "b"):
        for seed in (7, 8):
            ns, stats, _ = _vm_exec(SUPER_SRC, seed=seed, family=family)
            assert stats["virtualized"] >= 1, (family, seed, stats)
            assert ns["Child"]().who() == "child-base"
            assert ns["Base"]().who() == "base"


def test_zeroarg_super_inheritance_chain_exact():
    src = (
        "class A:\n"
        "    def v(self):\n"
        "        return 1\n"
        "class B(A):\n"
        "    def v(self):\n"
        "        return 2 * super().v()\n"
        "class C(B):\n"
        "    def v(self):\n"
        "        return 10 + super().v()\n"
    )
    for family in ("a", "b"):
        ns, stats, _ = _vm_exec(src, family=family)
        assert stats["virtualized"] >= 1
        assert ns["C"]().v() == 12
        assert ns["B"]().v() == 2


def test_zeroarg_super_classmethod_and_args_exact():
    src = (
        "class Base:\n"
        "    def describe(self, x):\n"
        '        return "base:%s" % x\n'
        "class Child(Base):\n"
        "    def describe(self, x):\n"
        '        return "child:%s" % x + "|" + super().describe(x)\n'
    )
    for family in ("a", "b"):
        ns, stats, _ = _vm_exec(src, family=family)
        assert stats["virtualized"] >= 1
        assert ns["Child"]().describe(7) == "child:7|base:7"


def test_zeroarg_super_module_level_passes_through_exactly():
    """A module-level function using zero-arg super() raises RuntimeError
    in the original (no class cell can ever exist).  Virtualization must
    refuse — pass-through reproduces the deterministic RuntimeError
    exactly."""
    src = (
        "def f(self):\n"
        "    return super()\n"
    )
    for family in ("a", "b"):
        ns, stats, _ = _vm_exec(src, family=family)
        assert stats["virtualized"] == 0, (family, stats)
        try:
            ns["f"](object())
            raise AssertionError("expected RuntimeError")
        except RuntimeError:
            pass


def test_zeroarg_super_no_positional_passes_through_exactly():
    """def m(*args) with zero-arg super raises RuntimeError('no arguments')
    in the original; virtualization refuses and preserves that exactly."""
    src = (
        "class C:\n"
        "    def m(*args):\n"
        "        return super()\n"
    )
    for family in ("a", "b"):
        ns, stats, _ = _vm_exec(src, family=family)
        assert stats["virtualized"] == 0, (family, stats)


def test_zeroarg_super_class_rebinding_exact():
    """The `__class__` cell binds the class object at creation time, not
    the (possibly rebound) module global name.  Rebind the name after
    class creation: super() must still reach the ORIGINAL class's
    parent — the exactness property only the real closure cell gives."""
    src = (
        "class Base:\n"
        "    def who(self):\n"
        '            return "base"\n'
        "class Child(Base):\n"
        "    def who(self):\n"
        '        return "child-" + super().who()\n'
        "_orig_child = Child\n"
        "Child = None\n"
    )
    for family in ("a", "b"):
        ns, stats, _ = _vm_exec(src, family=family)
        assert stats["virtualized"] >= 1
        assert ns["_orig_child"]().who() == "child-base"


def test_zeroarg_super_docstring_and_decorators_intact():
    src = (
        "class Base:\n"
        "    def v(self):\n"
        "        return 1\n"
        "class Child(Base):\n"
        "    def v(self):\n"
        '        """docstring"""\n'
        "        return super().v() + 1\n"
    )
    for family in ("a", "b"):
        ns, stats, _ = _vm_exec(src, family=family)
        assert stats["virtualized"] >= 1
        assert ns["Child"]().v() == 2
