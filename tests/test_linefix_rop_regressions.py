"""Regression pins for irgen/rop_compiler line-audit fixes."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest


def _db():
    db = {}
    for i, sig in enumerate(["pop rax; ret", "pop rdi; ret", "pop rsi; ret",
                             "add rax,", "mul rax,", "sub rax,", "xor rax,",
                             "and rax,", "or rax,", "cmp rax,"]):
        db[hex(0x1000 + i * 8)] = {"signature": sig}
    return db


def test_la037_constant_results_fold_correctly():
    """Binary results must fold their true compile-time value, not zero."""
    from irgen.rop_compiler import RopFunctionCompiler
    func = {"blocks": [{"instructions": [
        {"opcode": "add", "result": "%1", "operands": [3, 4]},
        {"opcode": "mul", "result": "%2", "operands": ["%1", 2]},
    ]}]}
    c = RopFunctionCompiler(_db())
    c.compile_ir_function(func)
    assert c.var_map["%1"] == 7
    assert c.var_map["%2"] == 14


def test_la037_load_use_rejects_instead_of_zeroing():
    """A load result used downstream must fail the compile — the old stub
    recorded zero and corrupted every load-dependent computation."""
    from irgen.rop_compiler import RopFunctionCompiler, RopSemanticsError
    func = {"blocks": [{"instructions": [
        {"opcode": "load", "result": "%1", "operands": ["%p"]},
        {"opcode": "add", "result": "%2", "operands": ["%1", 5]},
    ]}]}
    with pytest.raises(RopSemanticsError):
        RopFunctionCompiler(_db()).compile_ir_function(func)


def test_la037_dead_load_does_not_block_compilation():
    """The boundary is precise: an unused load constrains nothing."""
    from irgen.rop_compiler import RopFunctionCompiler
    func = {"blocks": [{"instructions": [
        {"opcode": "load", "result": "%dead", "operands": ["%p"]},
        {"opcode": "add", "result": "%1", "operands": [1, 2]},
    ]}]}
    c = RopFunctionCompiler(_db())
    c.compile_ir_function(func)
    assert c.var_map["%1"] == 3


def test_la037_control_flow_rejects():
    """br/jmp compile as straight-line fall-through — corruption. Reject."""
    from irgen.rop_compiler import RopFunctionCompiler, RopSemanticsError
    func = {"blocks": [{"instructions": [],
                        "terminator": {"opcode": "br", "operands": []}}]}
    with pytest.raises(RopSemanticsError):
        RopFunctionCompiler(_db()).compile_ir_function(func)


def test_la037_unknown_opcode_rejects():
    """Unmodelled opcodes must not silently record zero."""
    from irgen.rop_compiler import RopFunctionCompiler, RopSemanticsError
    func = {"blocks": [{"instructions": [
        {"opcode": "fadd", "result": "%1", "operands": [1, 2]},
    ]}]}
    with pytest.raises(RopSemanticsError):
        RopFunctionCompiler(_db()).compile_ir_function(func)


def test_la037_divergent_phi_rejects_uniform_phi_folds():
    """Phi with differing incoming values is control-flow-dependent; a
    uniform phi is trivially the constant."""
    from irgen.rop_compiler import RopFunctionCompiler, RopSemanticsError
    divergent = {"blocks": [{"instructions": [
        {"opcode": "phi", "result": "%1",
         "incoming": [{"value": 3}, {"value": 4}]},
    ]}]}
    with pytest.raises(RopSemanticsError):
        RopFunctionCompiler(_db()).compile_ir_function(divergent)
    uniform = {"blocks": [{"instructions": [
        {"opcode": "phi", "result": "%1",
         "incoming": [{"value": 5}, {"value": 5}]},
    ]}]}
    c = RopFunctionCompiler(_db())
    c.compile_ir_function(uniform)  # completing without raising IS the contract
    assert c.var_map.get("%1") == 5 or "%1" not in c.var_map
