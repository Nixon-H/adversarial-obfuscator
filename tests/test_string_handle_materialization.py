"""Regression pin: string constants must not leak raw into call operands.

Strings are runtime objects in this IR: every string value is an i32
handle produced by __str_const.  A compile-time string constant passed
directly as a call argument (or sequence-literal element) used to leak
through as a raw ptr literal -- the lowering interned it as a
``ptr @.str.N`` global, the callee stored a pointer into what the calling
convention treats as an i32 slot, llvmgen widened the slot, and loads
came out ptr-typed while call sites still wired i32: the llc failure
"'%44' defined with type 'ptr' but expected 'i32'" behind the matrix-lane
native build failures of 2026-12-10.  Decoy/provenance code passes
attestation URLs as direct call arguments, exactly how it entered.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from irgen.compile import compile_py_to_ir, IrValue


@pytest.fixture(autouse=True)
def reset_ir():
    IrValue.reset_counter()


CALLER_SOURCE = '''
def helper(x):
    return x

def caller():
    a = helper("https://attest.nx/verify")
    b = helper("plain literal")
    items = ["elem-one", "elem-two"]
    return a
'''

KEYWORD_SOURCE = '''
def keyed(x=0):
    return x

def caller2():
    return keyed(x="keyword-string")
'''


def _ir_text(module) -> str:
    return str(module)


def _string_carrying_calls(text: str) -> list:
    """Call lines whose operands include a raw string literal."""
    bad = []
    for line in text.splitlines():
        s = line.strip()
        if "call" not in s or '"' not in s:
            continue
        if "__str_const" in s or "__builtin_concat" in s or "__builtin_repeat" in s:
            continue
        bad.append(s)
    return bad


def test_call_args_materialize_string_handles():
    mod = compile_py_to_ir(CALLER_SOURCE)
    text = _ir_text(mod)
    bad = _string_carrying_calls(text)
    assert not bad, "raw string literals in call operands: %s" % bad[:2]


def test_string_handles_actually_present():
    """Non-vacuity: the strings ARE compiled, as __str_const handles."""
    mod = compile_py_to_ir(CALLER_SOURCE)
    text = _ir_text(mod)
    assert "__str_const" in text
    assert "attest.nx" in text


def test_keyword_args_materialize():
    mod = compile_py_to_ir(KEYWORD_SOURCE)
    text = _ir_text(mod)
    bad = _string_carrying_calls(text)
    assert not bad, "raw string literals in keyword call operands: %s" % bad[:2]


def test_sequence_elements_materialize():
    mod = compile_py_to_ir(CALLER_SOURCE)
    text = _ir_text(mod)
    for line in text.splitlines():
        s = line.strip()
        if "call" in s and ("list" in s or "tuple" in s) and '"' in s \
                and "__str_const" not in s:
            pytest.fail("raw string in sequence constructor: %s" % s[:90])
