"""Regression pins for the irgen semantic-corruption cluster (line audit LA-*).

Each test compiles Python through irgen.compile and inspects the emitted IR
for the correct semantics — these pins exist because the audit found the
compiler silently corrupting valid Python (missing kwargs, dropped for-else,
aggregate-bound destructuring, hardcoded-width inversion, dropped async).
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _render(src, strict=True):
    from irgen.compile import compile_py_to_ir
    mod = compile_py_to_ir(src, strict=strict)
    return mod.render() if hasattr(mod, "render") else str(mod)


def test_la016_destructuring_extracts_elements_by_index():
    """a, b = pair must extract elements 0 and 1 — not bind the aggregate to both."""
    txt = _render("def f():\n    pair = (3, 4)\n    a, b = pair\n    return a * 100 + b\n")
    assert "gep ptr %4, i32 0" in txt or "i32 0" in txt, txt
    assert "gep ptr %4, i32 1" in txt or "i32 1" in txt, txt
    # the corrupt form stored one load into both slots with no gep at all
    assert "gep" in txt, "no element extraction — aggregate binding regression"


def test_la016_starred_destructuring_strict_rejects():
    """a, *rest = x is unrepresentable — strict must reject, not miscompile."""
    from irgen.compile import compile_py_to_ir
    with pytest.raises(ValueError, match="starred destructuring"):
        compile_py_to_ir("def g():\n    a, *rest = (1, 2, 3)\n    return a\n", strict=True)
