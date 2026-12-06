"""LA-1612: ROP compiler positive coverage is executable semantic evidence.

A nonempty integer list is not evidence of compilation: unsupported control
flow deliberately emits an int3 placeholder, and runtime-dependent loads
cannot be folded to zero.  These pins execute compiled chains and compare
machine state with the source computation in both directions.
"""
import ast
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.rop import ChainExecutionError, ChainExecutor, GadgetFinder, RopCompiler
from scripts.rop.rop_compiler import TRAP_PLACEHOLDER


def _compiler():
    finder = GadgetFinder()
    finder.find_gadgets()
    return RopCompiler(finder=finder)


def _execute(compiler):
    return ChainExecutor(compiler.finder).execute(compiler.chain)


def test_ast_positive_compile_executes_source_semantics():
    compiler = _compiler()
    compiler.compile(ast.parse(
        "def f():\n"
        "    x = 7 + 5\n"
        "    y = x ^ 0xFF\n"
        "    return y\n"
    ).body[0])
    assert compiler.warnings == []
    assert compiler.fallback_count == 0
    assert TRAP_PLACEHOLDER not in compiler.chain.entries
    assert _execute(compiler)["registers"]["rax"] == ((7 + 5) ^ 0xFF)


def test_control_flow_is_not_accepted_as_positive_compile():
    compiler = _compiler()
    compiler.compile(ast.parse(
        "def f(x):\n"
        "    if x:\n"
        "        return 1\n"
        "    return 0\n"
    ).body[0])
    assert any("uncompilable-control-flow:If" in w for w in compiler.warnings)
    assert TRAP_PLACEHOLDER in compiler.chain.entries
    with pytest.raises(ChainExecutionError):
        _execute(compiler)


def test_ir_constant_store_load_returns_stored_value_not_zero():
    compiler = _compiler()
    compiler.compile_ir_function({
        "name": "@mem",
        "blocks": [{
            "label": "entry",
            "instructions": [
                {"opcode": "store", "value": "42", "ptr": "0x9000"},
                {"opcode": "load", "result": "%val", "ptr": "0x9000"},
            ],
            "terminator": {"opcode": "ret", "void": False,
                           "type": "i32", "value": "%val"},
        }],
    })
    assert compiler.warnings == []
    assert TRAP_PLACEHOLDER not in compiler.chain.entries
    state = _execute(compiler)
    assert state["memory"][0x9000] == 42
    assert state["registers"]["rax"] == 42


def test_ir_unknown_memory_load_trap_poisons_instead_of_zero_folding():
    compiler = _compiler()
    compiler.compile_ir_function({
        "name": "@unknown_mem",
        "blocks": [{
            "label": "entry",
            "instructions": [
                {"opcode": "load", "result": "%val", "ptr": "0x9000"},
            ],
            "terminator": {"opcode": "ret", "void": False,
                           "type": "i32", "value": "%val"},
        }],
    })
    assert any("runtime-memory-load:%val" in w for w in compiler.warnings)
    assert TRAP_PLACEHOLDER in compiler.chain.entries
    with pytest.raises(ChainExecutionError):
        _execute(compiler)


def test_nested_call_expression_trap_poisons_instead_of_zero_folding():
    compiler = _compiler()
    compiler.compile(ast.parse(
        "def f():\n"
        "    return helper() + 1\n"
    ).body[0])
    assert any("unsupported-expression-call:helper" in w
               for w in compiler.warnings)
    assert TRAP_PLACEHOLDER in compiler.chain.entries
    with pytest.raises(ChainExecutionError):
        _execute(compiler)
