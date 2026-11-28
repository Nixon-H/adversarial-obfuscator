"""Regressions found by isolating single flags (scripts/ci/isolate_flags.py).

Each of these was invisible in a bundled build and appeared only when one flag
was applied alone. They share a shape: a name or a scope created in one place
and used in another, with nothing forcing the two to agree.
"""
import ast
import contextlib
import io

import pytest

from obfuscator.core.sources import apply_ast_mutation
from obfuscator.core.transforms import stego_encode, _scope_safe_insert_index


def _run(code):
    buf = io.StringIO()
    ns = {"__name__": "__main__"}
    with contextlib.redirect_stdout(buf):
        exec(compile(code, "<t>", "exec"), ns)
    return buf.getvalue()


# --- steganography round-trips BYTES, then decodes UTF-8 -------------------
@pytest.mark.parametrize("src", [
    'print("ascii only")',
    '名前 = "日本語"\nprint(名前)',
])
def test_stego_round_trips_including_non_ascii(src):
    code = stego_encode(src)
    compile(code, "<stego>", "exec")
    assert _run(code) == _run(src)


def test_stego_bootstrap_decodes_utf8_not_latin1():
    # The old bootstrap built a str of code points 0..255, so any multi-byte
    # UTF-8 character became two Latin-1 characters and the decoded source was
    # invalid for an artefact full of Unicode identifiers.
    bootstrap = stego_encode('print("x")')
    assert ".decode(\"utf-8\")" in bootstrap or ".decode('utf-8')" in bootstrap


# --- the call-graph table must not be clobbered by a second pass -----------
def test_each_call_graph_table_gets_its_own_name():
    # Contract: two sequential transform passes over the SAME module must not
    # collide table names — the later assignment would silently replace the
    # earlier one and call sites would resolve to the wrong builtin
    # (observed as "can't concat int to bytes").  Naming is deterministic and
    # input-aware: pass one binds `_nx_ftable`; pass two sees that binding in
    # its input and must choose a different name.
    import ast as _ast
    import random as _random
    from obfuscator.core.transforms import CallGraphObfuscator
    src = (
        "def work(x):\n"
        "    return sum([x, 1])\n"
        "print(work(len([1, 2])))\n"
    )
    # The transform fires per call site with p=0.3 from the global RNG, so
    # unseeded runs are inherently flaky.  Sweep seeds until pass one actually
    # indirects a call — at least one seed in this range MUST fire (a transform
    # that never fires is dead, not unlucky), then the pass-two collision
    # contract is exercised deterministically from that state.
    out1 = None
    a = None
    for seed in range(60):
        _random.seed(seed)
        tree1 = _ast.parse(src)
        a = CallGraphObfuscator()
        a.visit(tree1)
        candidate = _ast.unparse(_ast.fix_missing_locations(tree1))
        if a.table_var in candidate:
            out1 = candidate
            break
    assert out1 is not None, (
        "no seed in range(60) indirected any call — the transform is dead, "
        "not unlucky")

    tree2 = _ast.parse(out1)
    _random.seed(12345)
    b = CallGraphObfuscator()
    b.visit(tree2)
    out2 = _ast.unparse(_ast.fix_missing_locations(tree2))
    assert b.table_var != a.table_var, (
        "second pass over the same module must not reuse the first pass's "
        "table name — the later assignment would silently replace the earlier "
        "one and call sites resolve to the wrong builtin "
        "(observed as 'can't concat int to bytes')")
    assert a.table_var in out2, "first pass's table must survive the second pass"
    # Note: pass two only emits a table binding when it indirects new calls;
    # the non-collision contract is what matters — pass two RESERVED a
    # non-colliding name (`_nx_ftable_2`) even though it had nothing to emit.
    # Executability is the end-to-end contract: both tables live in one
    # namespace and the program still runs correctly.
    ns = {}
    exec(compile(out2, "<two-pass>", "exec"), ns)


# --- the JIT template must see module globals ------------------------------
def test_jit_wrapped_function_can_read_a_module_global():
    src = (
        "G = 7\n"
        "def use():\n"
        "    a = G + 1\n"
        "    b = a * 2\n"
        "    return b\n"
        "print('g:', use())\n"
    )
    # dynamic_code is probabilistic per function, but deterministic per
    # RNG seed: reseeding before each attempt makes the sweep repeatable.
    # At least one seed in this range MUST fire (6, 7, 13, 15 and 26 do
    # today) -- a transform that never fires is dead, not unlucky, so this
    # fails rather than skipping.
    import random
    fired = False
    for seed in range(40):
        random.seed(seed)
        out, _o = apply_ast_mutation(src, {"opt_level": 5, "dynamic_code": True})
        if "_nx_tmpl_" in out:
            fired = True
            assert "dict(globals())" in out, (
                "the JIT namespace must include module globals, or any function "
                "referencing a global raises NameError inside the template")
            assert _run(out) == _run(src)
    assert fired, "the JIT transform never fired in 40 seeded attempts"


# --- injected statements must not precede a scope declaration -------------
def test_insert_index_skips_scope_declarations():
    body = [
        ast.Expr(value=ast.Constant(value="docstring")),
        ast.Nonlocal(names=["count"]),
        ast.Global(names=["x"]),
        ast.Assign(targets=[ast.Name(id="count", ctx=ast.Store())],
                   value=ast.Constant(value=1)),
    ]
    idx = _scope_safe_insert_index(body)
    assert idx == 3, "a statement inserted before nonlocal/global is a SyntaxError"


def test_insert_index_keeps_docstring_first():
    body = [ast.Expr(value=ast.Constant(value="doc")), ast.Pass()]
    assert _scope_safe_insert_index(body) == 1


def test_attention_poison_keeps_closures_valid():
    src = (
        "def make():\n"
        "    count = 0\n"
        "    def bump():\n"
        "        nonlocal count\n"
        "        count += 1\n"
        "        return count\n"
        "    return bump\n"
        "print('c:', make()())\n"
    )
    out, _o = apply_ast_mutation(src, {"opt_level": 5, "attention_poison": True})
    compile(out, "<n>", "exec")
    assert _run(out) == _run(src)
