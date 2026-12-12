"""Regression pins for the VM-B closure-capture excision.

VM-B handlers used to close over the enclosing dispatcher frame's mutable
interpreter state (``_hs`` exception-handler stack, ``_missing`` sentinel).
Two consequences, both measured as production defects:

1. Strict IR compilation of VM-dispatched output failed with
   "the IR cannot represent these names: _hs, _missing" -- nested functions
   are hoisted to module-level IR functions and the IR has no closure-cell
   model.
2. Lenient compilation silently emitted the fallback zero for those reads,
   so native-compiled VM-B handlers never operated on the real interpreter
   state.

The root fix threads the shared state through the dispatcher state list
(``_st``) -- the mechanism the architecture already uses for ``_slots``,
``_stack``, ``_code`` and ``_ret`` -- so handlers capture nothing.
"""
import ast
import subprocess
import sys
import textwrap

import pytest

from obfuscator.vm_dispatch import virtualize_source


def _vm_b_source():
    src = textwrap.dedent("""
        def fib(n):
            a, b = 0, 1
            for _ in range(n):
                a, b = b, a + b
            return a
    """)
    out, stats = virtualize_source(src, seed=7, family="b")
    assert stats["virtualized"] >= 1
    return out


def test_handlers_unpack_threaded_state():
    """Every emitted handler unpacks the shared state from the state list
    instead of closing over the dispatcher frame."""
    # ast.unparse parenthesises tuple-unpack targets on some python
    # versions and not others; the machinery being pinned is identical
    # either way, so match whitespace- and paren-normalised text.
    out = (_vm_b_source()
           .replace(" ", "").replace("(", "").replace(")", ""))
    assert "_st=[_slots,_stack,_code,0,_ret,_hs,_missing]" in out
    assert "_s,_k,_c,_p,_r,_hs,_missing=st" in out
    assert "_s,_k,_c,_p,_r=st\n" not in out


def test_handlers_have_no_enclosing_frame_captures():
    """Structural proof: no nested handler reads a name bound only in the
    dispatcher frame. Import aliases and nested helper defs are resolvable
    through the IR's import/global machinery; mutable locals are not -- and
    none may appear as a free variable."""
    tree = ast.parse(_vm_b_source())
    scaffold = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and any(
                        isinstance(c, ast.Assign) for c in n.body))
    frame_locals = set()
    for st in ast.walk(scaffold):
        if isinstance(st, ast.Name) and isinstance(st.ctx, ast.Store):
            frame_locals.add(st.id)
    nested_defs = {n.name for n in ast.walk(scaffold)
                   if isinstance(n, ast.FunctionDef) and n is not scaffold}
    handlers = [n for n in scaffold.body if isinstance(n, ast.FunctionDef)
                and n.name.startswith("_h_")]
    assert handlers, "expected emitted handlers in the dispatcher body"
    for h in handlers:
        own = {n.id for n in ast.walk(h)
               if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        own |= {a.arg for a in h.args.args}
        loads = {n.id for n in ast.walk(h)
                 if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        free = loads - own - nested_defs
        # Mutable dispatcher-frame state must not be captured.  Immutable
        # write-once bindings may be: a copy of an immutable value is exact
        # (``_slotnames``/``_code`` are constant tuples the IR materialises
        # in place; ``_vmfacs`` is the write-once factory tuple, read-only
        # in every handler).
        mutable = {"_hs", "_missing", "_stack", "_slots", "_exc", "_ret",
                   "_st"}
        captured = free & mutable
        assert not captured, f"{h.name} captures {captured}"


def test_virtualized_exception_semantics_exact():
    """End-to-end: try/except/finally plus loop semantics survive the
    threaded-state dispatcher bit-for-bit (the _hs/_missing paths)."""
    payload = textwrap.dedent("""
        def risky(x):
            try:
                if x == 0:
                    raise ValueError("zero")
                return 10 // x
            except ValueError:
                return -1
            finally:
                pass
        out = []
        for i in [2, 0, 5]:
            out.append(risky(i))
        print("results", out)
    """)
    expected = subprocess.run(
        [sys.executable, "-c", payload],
        capture_output=True, text=True, timeout=60).stdout
    virt, stats = virtualize_source(payload, seed=11, family="b")
    assert stats["virtualized"] >= 1
    got = subprocess.run(
        [sys.executable, "-c", virt],
        capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-400:]
    assert got.stdout == expected == "results [5, -1, 2]\n"


def test_virtualized_output_compiles_strict():
    """The strict IR binder accepts VM-B output: every name a handler reads
    is either threaded through the state list or representable.  No binder
    special-casing is needed or wanted -- the output is simply closure-free."""
    pytest.importorskip("irgen.compile")
    from irgen.compile import compile_py_to_ir
    virt, stats = virtualize_source(textwrap.dedent("""
        def f(n):
            total = 0
            for i in range(n):
                try:
                    total += 10 // (i - 1)
                except ZeroDivisionError:
                    total -= 1
            return total
    """), seed=3, family="b")
    stats2 = stats
    assert stats2["virtualized"] >= 1
    compile_py_to_ir(virt, strict=True)
