"""A gep with a missing operand must fail where it is produced.

A build once emitted `i32 ` as a GEP index, which llc reported far away as
"expected value token" -- and llvmgen deleted the temp .ll, so the evidence
went with it. Two rounds were spent finding that. Both ends now refuse with
a message that names the instruction: the lowering (llvmgen/lower.py) and
the generator (irgen/compile.py) -- this file covers the generator.
"""

import pytest

from irgen.compile import IrInstruction


def test_gep_with_empty_index_is_rejected():
    ins = IrInstruction("gep", operands=["%p", ""])
    with pytest.raises(ValueError, match="missing operand"):
        str(ins)


def test_gep_with_missing_operand_is_rejected():
    ins = IrInstruction("gep", operands=["%p"])
    with pytest.raises(ValueError, match="missing operand"):
        str(ins)


def test_well_formed_gep_still_renders():
    ins = IrInstruction("gep", operands=["%p", "0"])
    assert "gep ptr %p, i32 0" in str(ins)


def test_string_keyed_subscript_is_not_memory_indexing():
    """d["k"] lowers to a runtime helper call, never a GEP.

    A string constant emitted as a GEP index renders as `i32 "k"` --
    invalid LLVM that llc rejects with "expected value token" far from
    the cause (the shadow-build lane failure of 2026-11-30, where the
    obfuscator's own decoy `{}['']` killed the native stage).
    """
    from irgen.compile import compile_py_to_ir, ir_module_to_text
    out = ir_module_to_text(compile_py_to_ir('d = {}\nx = d["key"]\n'))
    assert "__getitem_str" in out
    assert 'i32 "key"' not in out
    assert not any('gep' in line and '"' in line for line in out.splitlines())


def test_empty_string_key_subscript_compiles():
    """The exact repro: `{}['']` -- decoy exception-trigger code."""
    from irgen.compile import compile_py_to_ir, ir_module_to_text
    out = ir_module_to_text(compile_py_to_ir("x = {}['']\n"))
    assert 'i32 ""' not in out
    assert "__getitem_str" in out


def test_string_keyed_store_is_not_memory_indexing():
    """d["k"] = v lowers to __setitem_str, not a GEP store."""
    from irgen.compile import compile_py_to_ir, ir_module_to_text
    out = ir_module_to_text(compile_py_to_ir('d = {}\nd["key"] = 5\n'))
    assert "__setitem_str" in out
    assert not any('gep' in line and '"' in line for line in out.splitlines())


def test_integer_keyed_subscript_still_uses_gep():
    """The normal memory-indexing path must not regress."""
    from irgen.compile import compile_py_to_ir, ir_module_to_text
    out = ir_module_to_text(compile_py_to_ir('x = a[0]\n'))
    assert "gep" in out
    assert "__getitem_str" not in out
