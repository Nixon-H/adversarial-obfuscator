"""Regression pins: VM instruction-table operands are typed by namespace.

The 2026-12-07 pkg/attr/_make artefact failure was a namespace-confusion
miscompile, not a slots/VM-dispatch failure.  Virtualization stores both
payload string DATA (CONST operands) and symbolic references (LOAD_GLOBAL /
LOAD_ATTR operands) as indistinguishable bare strings in `_code` tables.
The rename-consistency repair then rewrote every matching string in every
table position.  In attrs, the module-level comprehension variable `name`
was renamed, the unrelated instance-attribute spelling `"name"` matched
that mapping, and `bound_setattr("name", ...)` was rewritten to install a
non-existent slot `_nx_......`, dying at import with AttributeError.

These tests pin the root contract: data operands never follow renames;
global-reference operands follow only real module-global renames; and
attribute-reference operands follow only the opt-in internal-attribute
rename mapping.  Positive controls prove the two reference-renaming
channels remain active — a fix that simply disables table rewriting is
camouflage, not a root fix.
"""
import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.sources import apply_ast_mutation


_MIN_OPTS = {
    "cfg_flatten": False,
    "opaque_predicates": False,
    "exception_flow": False,
    "fragment_strings": False,
    "mba_subs": False,
    "obf_calls": False,
    "bogus_exceptions": False,
    "split_vars": False,
    "unfold_constants": False,
    "strip_meta": False,
    "dynamic_code": False,
    "enhanced_junk": False,
    "break_decompiler": False,
    "code_checksums": False,
    "unicode_ids": False,
    "symbol_rename": True,
    "temporal_redundancy": False,
}


def _run_source(code):
    ns = {"__name__": "__vm_operand_test__"}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(code, "<vm-operand-test>", "exec"), ns)
    return buf.getvalue()


def _mutate(src, family, extra=None):
    opts = dict(_MIN_OPTS)
    opts["vm_dispatch"] = family
    if extra:
        opts.update(extra)
    out, _ = apply_ast_mutation(src, opts, strict=False)  # isolated unit-test composition seam: strict mode is the fail-closed production path
    return out, opts


def test_global_reference_rewrite_remains_active():
    """Positive control: a virtualized caller resolves module globals through
    table strings invisible to the AST renamer.  Those operands must still
    follow a real module-global rename — disabling table rewriting wholesale
    would fail here with NameError and is therefore not an acceptable fix."""
    src = (
        "def name():\n"
        "    return 7\n"
        "\n"
        "def f():\n"
        "    return name() * 2\n"
        "\n"
        "print(f())\n"
    )
    ref = _run_source(src)
    assert ref.strip() == "14"
    for family in ("a", "b"):
        out, _opts = _mutate(src, family)
        assert "_code = ((" in out, (family, "caller was not virtualized")
        assert "def name(" not in out, (family, "module global was not renamed")
        assert _run_source(out) == ref, family


def test_attr_store_data_string_never_follows_comprehension_local_rename():
    """Minimal attrs/_make shape: `name` is renamed only because a module
    comprehension target uses that spelling.  It is NOT an attribute rename.
    The string argument to the bound setattr is payload data (and, here, a
    slots contract); rewriting it makes object.__setattr__ install a missing
    slot and import dies with AttributeError."""
    src = (
        "class C:\n"
        "    __slots__ = ('name',)\n"
        "    def __init__(self, name):\n"
        "        object.__setattr__(self, 'name', name)\n"
        "    def read(self):\n"
        "        return self.name\n"
        "\n"
        "items = [C(name) for name in ('x',)]\n"
        "print(items[0].read())\n"
    )
    ref = _run_source(src)
    assert ref.strip() == "x"
    for family in ("a", "b"):
        out, _opts = _mutate(src, family)
        assert out.count("_code = ((") >= 2, (
            family, "methods were not virtualized — pass-through is camouflage")
        # The collision setup must be live: the comprehension target really
        # was renamed (parameters keep `name`; only the comprehension binds
        # a `for name in` target in the original).
        assert "for name in" not in out, (
            family, "comprehension-target collision did not engage")
        assert _run_source(out) == ref, family


def test_symbolic_attr_operands_never_follow_unrelated_local_rename():
    """Even real LOAD_ATTR/STORE_ATTR operands must not use the ordinary
    local-variable rename mapping: attributes are a different namespace.
    Here both slots access legs share spelling `name` with the renamed
    comprehension target, but neither may be rewritten."""
    src = (
        "class D:\n"
        "    __slots__ = ('name',)\n"
        "    def __init__(self, name):\n"
        "        self.name = name\n"
        "    def read(self):\n"
        "        return self.name\n"
        "\n"
        "items = [D(name) for name in ('y',)]\n"
        "print(items[0].read())\n"
    )
    ref = _run_source(src)
    assert ref.strip() == "y"
    for family in ("a", "b"):
        out, _opts = _mutate(src, family)
        assert out.count("_code = ((") >= 2, (
            family, "methods were not virtualized — pass-through is camouflage")
        assert _run_source(out) == ref, family


def test_internal_method_rename_still_rewrites_virtualized_attr_reference():
    """Positive control: the opt-in internal-renamer channel must remain
    real.  `helper` is proven internal, its def is renamed, and the
    virtualized `compute` body's attribute reference must follow it.  If the
    table rewrite is simply disabled this test fails — exactly as it should."""
    src = (
        "class Worker:\n"
        "    def compute(self, x):\n"
        "        return self.helper(x) * 2\n"
        "    def helper(self, x):\n"
        "        return x + 1\n"
        "w = Worker()\n"
        "print(w.compute(5))\n"
    )
    ref = _run_source(src)
    assert ref.strip() == "12"
    for family in ("a", "b"):
        out, opts = _mutate(src, family, {"rename_internal": True})
        assert out.count("_code = ((") >= 1, (
            family, "compute was not virtualized — pass-through is camouflage")
        assert "helper" in (opts.get("_internal_rename_names") or []), (
            family, "internal-method proof did not engage")
        assert "def helper(" not in out, (
            family, "proven-internal method was not renamed")
        assert _run_source(out) == ref, family


def test_nested_default_capture_refuses_instead_of_miscompiling():
    """Exactness guard for the attrs closure shape exposed downstream of the
    operand defect: `def getter(self, i=i)` inside a loop evaluates the
    default eagerly in the enclosing frame.  The hoisted nested-dispatcher
    signature cannot express that per-construction value, so the outer
    function must pass through unvirtualized rather than emit a bare-name
    default that raises NameError.  This is not a semantic workaround: the
    unvirtualized original is bit-exact by construction."""
    from obfuscator.vm_dispatch import virtualize_source

    src = (
        "def make():\n"
        "    body = {}\n"
        "    for i, attr_name in enumerate(('x',)):\n"
        "        def getter(self, i=i):\n"
        "            return self[i]\n"
        "        body[attr_name] = property(getter)\n"
        "    return type('C', (tuple,), body)\n"
        "C = make()\n"
        "print(C((41,)).x)\n"
    )
    ref = _run_source(src)
    assert ref.strip() == "41"
    for family in ("a", "b"):
        code, stats = virtualize_source(src, seed=7, family=family)
        assert stats["virtualized"] == 0, (family, stats)
        assert _run_source(code) == ref, family


def test_nested_default_global_reference_still_virtualizes():
    """Positive control for the refusal boundary: a default that resolves
    through the module namespace does not depend on outer-frame construction
    state and remains virtualizable."""
    from obfuscator.vm_dispatch import virtualize_source

    src = (
        "BASE = 6\n"
        "def make():\n"
        "    def inner(x=BASE):\n"
        "        return x + 1\n"
        "    return inner\n"
        "print(make()() )\n"
    )
    ref = _run_source(src)
    assert ref.strip() == "7"
    for family in ("a", "b"):
        code, stats = virtualize_source(src, seed=7, family=family)
        assert stats["virtualized"] >= 1, (family, stats)
        assert _run_source(code) == ref, family
