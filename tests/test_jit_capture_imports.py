"""Regression pin: JIT template replay must inject import-alias captures.

DynamicCodeGenerator replays a function's source in a fresh exec namespace
at call time.  Names captured from the enclosing scope are injected -- but
the capture analysis collected bindings only from Name/FunctionDef/except
nodes, never from ast.Import/ast.ImportFrom.  A nested function closing
over `import builtins as _nxv_bi` (the shape every VM-dispatch handler has
after namespace hygiene rewriting) replayed without the alias and died at
first call: NameError inside <jit__nx_tmpl_N>.  Measured 2026-12-09 on a
VM-B range loop: the artifact crashed in _h_range.
"""
import ast
import random
import textwrap

from obfuscator.core.transforms import DynamicCodeGenerator, _bound_names


def test_bound_names_include_import_aliases():
    src = ast.parse(textwrap.dedent("""
        def outer():
            import builtins as _nxv_bi
            import sys
            from os import sep as _sep, getcwd
            x = 1
    """))
    fn = src.body[0]
    bound = _bound_names(fn)
    assert "_nxv_bi" in bound
    assert "sys" in bound
    assert "_sep" in bound
    assert "getcwd" in bound
    assert "x" in bound


def test_jit_roundtrip_preserves_import_capture():
    """End-to-end: a nested function reading an import alias from its
    enclosing scope executes exactly after the JIT transform."""
    src = textwrap.dedent("""
        def outer():
            import builtins as _nxv_bi
            def inner(n):
                if len(n) >= 3:
                    return _nxv_bi.len(n) + 1
                return 0
            return inner
        f = outer()
        print("result", f([1, 2, 3, 4]))
    """)
    tree = ast.parse(src)
    random.seed(0)  # deterministic; scan for a seed that fires the 0.2 gate
    for seed in range(200):
        random.seed(seed)
        tr = DynamicCodeGenerator()
        out_tree = tr.visit(ast.parse(src))
        ast.fix_missing_locations(out_tree)
        if "_nx_tmpl" in ast.unparse(out_tree):
            break
    else:
        raise AssertionError("no seed triggered the JIT transform")
    ns = {}
    exec(compile(out_tree, "<t>", "exec"), ns)
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out_tree, "<t>", "exec"), ns)
    assert "result 5" in buf.getvalue()
