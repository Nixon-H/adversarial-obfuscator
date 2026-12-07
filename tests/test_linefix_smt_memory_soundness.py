"""LA-1591 regression pins: SMT coverage must reach its unsound edges.

The narrow straight-line arithmetic suite missed overwritten state, boundary
constants, exception paths, calls, and memory aliasing.  Earlier pins cover the
AST overwrite/constant/call dimensions; these pins close the IR memory edge and
keep the honest-decline boundaries behavioral in both directions.
"""

import ast

import pytest
from irgen.compile import IrFunction, IrModule, IrType, IrValue, compile_py_to_ir

from scripts.validation.ast_to_smt import ASTToSMT, _SmtUnsupported as AstUnsupported
from scripts.validation.equivalence import EquivalenceChecker
from scripts.validation.ir_to_smt import IRToSMT, _SmtUnsupported as IrUnsupported
from scripts.validation.mba_validator import MBAValidator
from scripts.validation.smt_validator import SMTValidator


def _memory_module(overwrite_through_zero_alias=False):
    module = IrModule("memory_probe")
    function = IrFunction("f", IrType.i32())
    module.functions.append(function)
    block = function.new_block("entry")
    function.entry_block = block

    cell = block.alloca(IrType.i32())
    block.store(IrType.i32(), IrValue.const_int(1), cell.result)
    if overwrite_through_zero_alias:
        # In this IR all slots are integer-valued bitvectors, so p+0 is the
        # same pointer-shaped value as p.  The pre-fix memory model keyed
        # cells by hash(str(z3-pointer)) and treated the alias as a second
        # cell, making the overwrite invisible.
        alias = block.add(IrType.i32(), cell.result, IrValue.const_int(0))
        block.store(IrType.i32(), IrValue.const_int(2), alias.result)
    loaded = block.load(IrType.i32(), cell.result)
    block.set_terminator("ret", operands=[IrType.i32(), loaded.result])
    return module


def _translate_ir(module):
    translator = IRToSMT()
    return translator, translator.translate(module)


def _check_ir_pair(left_module, right_module):
    left, left_formula = _translate_ir(left_module)
    right, right_formula = _translate_ir(right_module)
    return EquivalenceChecker().check_with_formulas(
        left_formula, right_formula,
        left.get_output_var(), right.get_output_var(), [])


def test_simple_source_vs_ir_memory_spill_remains_positive_control():
    source = "def f(x, y):\n    return x + y\n"
    result = SMTValidator().validate_source_vs_ir(source, compile_py_to_ir(source))
    assert result.equivalent is True, result.error


def test_zero_alias_overwrite_is_not_certified_away():
    correct = _memory_module(False)
    corrupted = _memory_module(True)

    result = _check_ir_pair(correct, corrupted)
    assert result.equivalent is False
    assert result.counterexample is not None
    assert result.counterexample["original_output"] == 1
    assert result.counterexample["obfuscated_output"] == 2


def test_distinct_allocas_do_not_alias_positive_control():
    module = IrModule("distinct_allocas")
    function = IrFunction("f", IrType.i32())
    module.functions.append(function)
    block = function.new_block("entry")
    function.entry_block = block
    first = block.alloca(IrType.i32())
    second = block.alloca(IrType.i32())
    block.store(IrType.i32(), IrValue.const_int(1), first.result)
    block.store(IrType.i32(), IrValue.const_int(2), second.result)
    loaded = block.load(IrType.i32(), first.result)
    block.set_terminator("ret", operands=[IrType.i32(), loaded.result])

    result = _check_ir_pair(module, _memory_module(False))
    assert result.equivalent is True


def test_store_through_unknown_pointer_provenance_declines():
    module = IrModule("unknown_pointer")
    function = IrFunction("f", IrType.i32())
    module.functions.append(function)
    block = function.new_block("entry")
    function.entry_block = block
    opaque_pointer = IrValue(IrType.i32(), "%opaque_pointer")
    block.store(IrType.i32(), IrValue.const_int(1), opaque_pointer)
    block.set_terminator("ret", operands=[IrType.i32(), IrValue.const_int(0)])

    with pytest.raises(IrUnsupported, match="unmodeled provenance"):
        IRToSMT().translate(module)


def test_uninitialized_load_declines_instead_of_inventing_a_value():
    module = IrModule("uninitialized")
    function = IrFunction("f", IrType.i32())
    module.functions.append(function)
    block = function.new_block("entry")
    function.entry_block = block
    cell = block.alloca(IrType.i32())
    loaded = block.load(IrType.i32(), cell.result)
    block.set_terminator("ret", operands=[IrType.i32(), loaded.result])

    with pytest.raises(IrUnsupported, match="before any modeled store"):
        IRToSMT().translate(module)


def test_ir_call_declines_instead_of_becoming_an_unconstrained_result():
    module = IrModule("call_probe")
    function = IrFunction("f", IrType.i32())
    module.functions.append(function)
    block = function.new_block("entry")
    function.entry_block = block
    block.call("externally_visible", [], IrType.i32())
    block.set_terminator("ret", operands=[IrType.i32(), IrValue.const_int(0)])

    with pytest.raises(IrUnsupported, match="call side effects"):
        IRToSMT().translate(module)


def test_exception_paths_decline_instead_of_being_erased():
    source = "def f(x):\n    try:\n        return x\n    except ValueError:\n        return 0\n"
    with pytest.raises(AstUnsupported, match="unsupported statement: Try"):
        ASTToSMT().translate(ast.parse(source))

    original = ast.parse("def f(x):\n    try:\n        return x\n    except ValueError:\n        return 0\n").body[0]
    erased = ast.parse("def f(x):\n    return x\n").body[0]
    assert MBAValidator().validate(original, erased) is not True


def test_ast_boundary_constant_still_refuses_positive_control():
    too_wide = ast.parse("def f(x):\n    return x + %d\n" % (2 ** 64)).body[0]
    assert MBAValidator().validate(
        too_wide, ast.parse("def f(x):\n    return x\n").body[0]) is not True

    in_range = ast.parse("def f(x):\n    return x + 42\n").body[0]
    same = ast.parse("def f(x):\n    return 42 + x\n").body[0]
    assert MBAValidator().validate(in_range, same) is True
