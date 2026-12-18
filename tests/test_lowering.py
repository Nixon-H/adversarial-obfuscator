"""Tests for semantic lowering registry + AST pass + shim (V10 headline)."""
import pytest

from obfuscator import lowering, lowering_shim


def test_registry_shape():
    assert len(lowering.FAMILIES) == 20
    on = {n for n, f in lowering.FAMILIES.items() if f["default_on"]}
    assert on == {"io", "scalar", "string", "container", "service",
                  "protocol", "function", "import", "fusion",
                  "list", "dict", "set", "tuple", "bytes", "range"}
    assert set(lowering.FAMILIES) - on == {"arithmetic", "truth", "slice",
                                           "format", "augassign"}


def test_resolve_families():
    assert lowering.resolve_families("") == frozenset()
    assert lowering.resolve_families("all") == frozenset(lowering.FAMILIES)
    assert lowering.resolve_families("none") == frozenset()
    assert "io" in lowering.resolve_families("io")
    assert "arithmetic" in lowering.resolve_families("+arithmetic")
    assert "io" not in lowering.resolve_families("-io")
    with pytest.raises(ValueError):
        lowering.resolve_families("nope")


def test_lower_calls_semantics_preserved():
    src = "x = len([1, 2, 3])\ny = sorted([3, 1])\n"
    out, n = lowering.lower_source(src, "container")
    assert n >= 2 and "_nxk_len" in out and "_nxk_sorted" in out
    ns: dict = {}
    for name in ("_nxk_len", "_nxk_sorted"):
        ns[name] = getattr(lowering_shim, name)
    exec(compile(out, "<t>", "exec"), ns)
    assert ns["x"] == 3 and ns["y"] == [1, 3]


def test_empty_spec_no_rewrite():
    src = "print('hi')\n"
    out, n = lowering.lower_source(src, "")
    assert n == 0 and out.strip() == src.strip()


def test_shim_covers_registry():
    missing = []
    for fam, info in lowering.FAMILIES.items():
        for op in info["ops"]:
            if "." in op or op in ("BinOp", "Compare", "BoolOp", "Not",
                                   "Subscript", "JoinedStr", "FormattedValue",
                                   "AugAssign"):
                continue
            token = "_nxk_" + op
            if not hasattr(lowering_shim, token):
                missing.append((fam, op))
    assert not missing, missing


def test_fusion_shim():
    calls = []
    out = lowering_shim._nxk_fuse(lambda: calls.append(1),
                                  lambda: calls.append(2))
    assert calls == [1, 2] and out is None


def test_lower_source_self_contained_executes_without_module_import():
    """Pipeline artifacts do not ship a top-level lowering_shim module."""
    from obfuscator.lowering import lower_source_self_contained
    src = "xs = [1, 2, 3]\nout = len(xs)\nprint(out)\n"
    lowered, n = lower_source_self_contained(src, "container")
    assert n >= 1
    assert "from lowering_shim import" not in lowered
    assert "def _nxk_len" in lowered
    ns = {"__name__": "__main__"}
    exec(compile(lowered, "<lowered-self-contained>", "exec"), ns)


def test_apply_ast_mutation_wires_lowering_into_real_build_path():
    """Regression: --lowering must not be a parsed-but-inert pipeline flag."""
    from obfuscator.core.sources import apply_ast_mutation
    src = "xs = [1, 2, 3]\nout = len(xs)\n"
    out, _meta = apply_ast_mutation(src, {"lowering": "container", "opt_level": 0}, strict=True)
    # The semantic kernel spelling is deliberately obscured before the output
    # is emitted; the wiring proof is the inlined builtin-backed shim body.
    assert "_nxk_len" not in out
    assert "return _bi.len" in out
    assert "lowering_shim" not in out
    ns = {"__name__": "__main__"}
    exec(compile(out, "<mutated-lowering>", "exec"), ns)
    assert ns["out"] == 3


def test_native_build_option_subset_forwards_lowering():
    """Static wiring regression for the exact native-only defect found in audit.

    build_local_cython receives a deliberately small native AST option subset;
    omitting lowering there makes the flag active only in the Python fallback
    and completely absent in native-only artifacts.
    """
    from pathlib import Path
    text = Path("obfuscator/core/pipeline.py").read_text(encoding="utf-8")
    native_start = text.index("_native_ast_opts = {")
    native_end = text.index("if _native_ast_opts.get('vm_dispatch')", native_start)
    native_block = text[native_start:native_end]
    assert "'lowering': str(getattr(args, 'lowering', '') or '')," in native_block


class TestDottedRootShadowing:
    """Regression: a dotted registry op whose ROOT name is shadowed anywhere
    in the source must not be rewritten -- str.join inside ``def f(str)``
    is the parameter's attribute, not the type's unbound method.  The op-set
    filter only ever guarded bare builtins; dotted roots sailed through the
    ``"." in op`` short-circuit."""

    def _lower(self, src):
        from obfuscator.lowering import lower_source, resolve_families
        return lower_source(src, resolve_families("all"))

    def test_shadowed_dotted_root_not_rewritten(self):
        out, n = self._lower('def f(str):\n    return str.join("-", ["a"])\n')
        assert n == 0
        assert "_nxk_" not in out

    def test_unshadowed_dotted_root_still_rewritten(self):
        out, n = self._lower('def f(sep):\n    return str.join(sep, ["a"])\n')
        assert n == 1
        assert "_nxk_" in out

    def test_shadow_in_unrelated_scope_is_conservative(self):
        """Union-of-binding-sites semantics: even a shadow in a sibling
        function declines the rewrite -- sound by conservatism, matching
        the documented bare-name policy."""
        src = ('def g(str):\n    pass\n'
               'def f(sep):\n    return str.join(sep, ["a"])\n')
        out, n = self._lower(src)
        assert n == 0

    def test_method_dispatch_unaffected_by_root_shadow(self):
        """Receiver-prefixed method rewrites never resolve through the root
        binding, so shadowing str must not cost them coverage."""
        src = 'def f(str):\n    s = "x,y"\n    return s.split(",")\n'
        out, n = self._lower(src)
        assert n == 1

    def test_import_aliased_root_shadow_blocks(self):
        src = 'import str as str\n' if False else 'str = type("x", (), {})\ndef f(sep):\n    return str.join(sep, [])\n'
        out, n = self._lower(src)
        assert n == 0
