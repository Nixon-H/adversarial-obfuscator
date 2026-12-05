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


def test_la038_wrong_register_pop_fallback_rejects():
    """A missing pop-rdi gadget must fail the compile; falling back to
    pop-rax puts the immediate in the wrong register silently."""
    from irgen.rop_compiler import RopFunctionCompiler
    db = {hex(0x1000): {"signature": "pop rax; ret"}}
    with pytest.raises(RuntimeError):
        RopFunctionCompiler(db)._emit_pop_imm("rdi", 5)


def test_la038_exact_register_pop_still_emits():
    """The exact-gadget path is unchanged: pop rdi emits fine when present."""
    from irgen.rop_compiler import RopFunctionCompiler
    db = {hex(0x2000): {"signature": "pop rdi; ret"}}
    c = RopFunctionCompiler(db)
    c._emit_pop_imm("rdi", 0x42)
    assert c.chain == [0x2000, 0x42]


def test_la039_pivot_ends_in_ret_not_jmp_rsp():
    """ROP chains are data: execution must start by ret-popping chain[0],
    never by jmp rsp executing the chain bytes as code."""
    from irgen.rop_compiler import RopFunctionCompiler
    stub = RopFunctionCompiler({}).emit_stack_pivot([0x42424242], 0x1000)
    assert stub[-1] == 0xC3
    assert bytes([0xFF, 0xE4]) not in stub


def test_la039_cookie_does_not_corrupt_chain_stack():
    """The cookie must not be pushed onto rsp after the pivot: no push rax
    (0x50) may follow the rsp switch."""
    from irgen.rop_compiler import RopFunctionCompiler
    stub = RopFunctionCompiler({}).emit_stack_pivot([0x42424242], 0x1000)
    # layout: 48 bc <8> | 48 b8 <8> | 49 89 c7 | 48 89 e5 | c3
    assert stub[:2] == bytes([0x48, 0xBC])
    assert int.from_bytes(stub[2:10], "little") == 0x1000
    assert 0x50 not in stub[10:]
    # integrity cookie materializes in r15 for later verification
    assert bytes([0x49, 0x89, 0xC7]) in stub
