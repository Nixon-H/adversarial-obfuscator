"""Tests for the ROP compilation pipeline (scripts/rop/rop_compiler.py).

Covers:
    - GadgetFinder creates proper gadget databases (synthetic + binary)
    - RopCompiler compiles simple AST functions
    - RopCompiler handles add, subtract, compare, conditional branch
    - PayloadDisperser disperses gadget addresses (no two consecutive adjacent)
    - RopChain serialization round-trips
    - Disperser encrypt/decrypt round-trip
"""

import ast
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.rop import (
    ChainExecutionError,
    ChainExecutor,
    Gadget,
    GadgetFinder,
    IndirectedChain,
    PayloadDisperser,
    RopChain,
    RopCompiler,
)
from scripts.rop.rop_compiler import TRAP_PLACEHOLDER


# =========================================================================
# GadgetFinder tests
# =========================================================================

class TestGadgetFinder:
    """
    TestGadgetFinder
    
    Positive test cases for gadgetfinder.
    """
    def test_synthetic_database_has_gadgets(self):
        finder = GadgetFinder()
        gadgets = finder.find_gadgets()
        assert isinstance(gadgets, dict)
        assert len(gadgets) > 0
        total = sum(len(v) for v in gadgets.values())
        assert total >= 10, f"Expected >=10 synthetic gadgets, got {total}"

    def test_synthetic_database_categories(self):
        finder = GadgetFinder()
        gadgets = finder.find_gadgets()
        required_cats = {"pop", "mov", "add", "sub", "load", "store", "nop"}
        for cat in required_cats:
            assert cat in gadgets, f"Missing category: {cat}"
            assert len(gadgets[cat]) > 0, f"Empty category: {cat}"

    def test_by_category_returns_gadgets(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        pops = finder.by_category("pop")
        assert len(pops) > 0
        for g in pops:
            assert g.category == "pop"

    def test_find_by_pattern(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        g = finder.find("pop rax; ret")
        assert g is not None
        assert "pop rax" in g.signature

    def test_find_pop(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        g = finder.find_pop("rax")
        assert g is not None
        assert g.category == "pop"

    def test_find_by_nonexistent_pattern(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        g = finder.find("does_not_exist_xyz")
        assert g is None

    def test_find_alu(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        g = finder.find_alu("add", "rax", "rdi")
        assert g is not None
        assert g.category == "add"

    def test_store_gadgets_json(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = f.name
        try:
            finder.store_gadgets_json(path)
            with open(path) as f:
                data = f.read()
            assert len(data) > 0
            import json
            parsed = json.loads(data)
            assert isinstance(parsed, dict)
        finally:
            if os.path.exists(path):
                os.remove(path)

    def test_binary_scan_fallback(self):
        finder = GadgetFinder("/bin/ls")
        gadgets = finder.find_gadgets()
        total = sum(len(v) for v in gadgets.values())
        assert total > 0, "Scanner should find gadgets in /bin/ls"

    def test_binary_scan_nonexistent_falls_back_to_synthetic(self):
        finder = GadgetFinder("/nonexistent/binary.xyz")
        gadgets = finder.find_gadgets()
        total = sum(len(v) for v in gadgets.values())
        assert total > 0, "Should fall back to synthetic gadgets"

    def test_gadget_signature_property(self):
        g = Gadget(0x401000, 2, ["pop rax", "ret"], "pop")
        assert g.signature == "pop rax; ret"

    def test_gadget_repr(self):
        g = Gadget(0x401000, 2, ["pop rax", "ret"], "pop")
        r = repr(g)
        assert "0x401000" in r
        assert "pop rax" in r


# =========================================================================
# RopChain tests
# =========================================================================

class TestRopChain:
    """
    TestRopChain
    
    Positive test cases for ropchain.
    """
    def test_empty_chain(self):
        c = RopChain()
        assert c.entries == []
        assert c.size_bytes == 0
        assert c.gadget_count == 0

    def test_append_addr_and_imm(self):
        c = RopChain()
        c.append_addr(0x401000)
        c.append_imm(42)
        assert c.entries == [0x401000, 42]
        assert c.size_bytes == 16

    def test_to_bytes(self):
        c = RopChain([0x401000, 42])
        data = c.to_bytes()
        assert len(data) == 16
        assert data[:8] == b"\x00\x10\x40\x00\x00\x00\x00\x00"
        assert data[8:] == b"\x2a\x00\x00\x00\x00\x00\x00\x00"

    def test_from_bytes_roundtrip(self):
        orig = RopChain([0x401000, 0x42, 0x401002], source_func="test")
        data = orig.to_bytes()
        restored = RopChain.from_bytes(data, "test")
        assert restored.entries == orig.entries
        assert restored.source_func == "test"
        assert restored.size_bytes == orig.size_bytes

    def test_from_bytes_invalid(self):
        with pytest.raises(ValueError, match="8-byte aligned"):
            RopChain.from_bytes(b"\x01\x02\x03")

    def test_repr(self):
        c = RopChain([0x401000], source_func="foo")
        r = repr(c)
        assert "foo" in r
        assert "1 entries" in r or "1 entry" in r


# =========================================================================
# RopCompiler tests
# =========================================================================

class TestRopCompiler:
    """
    TestRopCompiler
    
    Positive test cases for ropcompiler.
    """
    def _make_compiler(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        return RopCompiler(finder=finder)

    def _compile_ast_cleanly(self, source: str):
        """Compile a zero-argument constant-data function and reject every
        poisoned or warned compilation before the chain is trusted."""
        compiler = self._make_compiler()
        func = ast.parse(source).body[0]
        assert isinstance(func, ast.FunctionDef)
        chain = compiler.compile(func)
        assert compiler.warnings == []
        assert compiler.fallback_count == 0
        assert TRAP_PLACEHOLDER not in chain.entries
        return compiler, chain

    def _assert_ast_chain_result(self, source: str, expected_rax: int):
        compiler, chain = self._compile_ast_cleanly(source)
        state = ChainExecutor(compiler.finder).execute(chain)
        assert state["registers"]["rax"] == expected_rax
        return state

    def _compile_ir_cleanly(self, ir_func: dict):
        finder = GadgetFinder()
        finder.find_gadgets()
        compiler = RopCompiler(finder=finder)
        entries = compiler.compile_ir_function(ir_func)
        assert isinstance(entries, list)
        assert entries == compiler.chain.entries
        assert compiler.warnings == []
        assert compiler.fallback_count == 0
        assert TRAP_PLACEHOLDER not in entries
        return compiler, compiler.chain

    def _assert_ir_chain_result(self, ir_func: dict, expected_rax: int):
        compiler, chain = self._compile_ir_cleanly(ir_func)
        state = ChainExecutor(compiler.finder).execute(chain)
        assert state["registers"]["rax"] == expected_rax
        return state

    def _assert_control_flow_trap(self, source: str, node_name: str):
        compiler = self._make_compiler()
        chain = compiler.compile(ast.parse(source).body[0])
        assert any("uncompilable-control-flow:%s" % node_name in w
                   for w in compiler.warnings)
        assert compiler.fallback_count >= 1
        assert TRAP_PLACEHOLDER in chain.entries
        with pytest.raises(ChainExecutionError):
            ChainExecutor(compiler.finder).execute(chain)

    def test_compile_empty_function(self):
        compiler = self._make_compiler()
        tree = ast.parse("def empty(): pass")
        func = tree.body[0]
        assert isinstance(func, ast.FunctionDef)
        chain = compiler.compile(func)
        assert isinstance(chain, RopChain)
        assert chain.source_func == "empty"

    def test_compile_simple_add(self):
        # Runtime parameters have no input model in this compiler; using
        # them here would validate the trap-poisoned path, not addition.
        # Concrete constants exercise the same gadgets with honest source
        # semantics: 7 + 5 = 12.
        self._assert_ast_chain_result("def add(): return 7 + 5", 12)

    def test_compile_simple_sub(self):
        self._assert_ast_chain_result("def sub(): return 10 - 3", 7)

    def test_compile_return_constant(self):
        compiler, chain = self._compile_ast_cleanly("def answer(): return 42")
        assert 42 in chain.entries
        state = ChainExecutor(compiler.finder).execute(chain)
        assert state["registers"]["rax"] == 42

    def test_compile_if_statement(self):
        self._assert_control_flow_trap(
            "def cond(x):\n    if x:\n        return 1\n    return 0", "If")

    def test_compile_for_loop(self):
        self._assert_control_flow_trap(
            "def loop():\n    for i in range(3):\n        pass", "For")

    def test_compile_with_assignment(self):
        self._assert_ast_chain_result(
            "def assign():\n    x = 42\n    y = x + 1\n    return y", 43)

    def test_compile_augmented_assign(self):
        self._assert_ast_chain_result(
            "def accum():\n    x = 10\n    x += 5\n    return x", 15)

    def test_compile_while_loop(self):
        self._assert_control_flow_trap(
            "def wh():\n    while False:\n        pass", "While")

    def test_compile_ir_add(self):
        ir_func = {
            "name": "@test_ir_add",
            "return_type": "i32",
            "params": [],
            "blocks": [{
                "label": "entry",
                "instructions": [
                    {"result": "%0", "opcode": "add", "type": "i32",
                     "operands": ["3", "4"]},
                ],
                "terminator": {"opcode": "ret", "void": False,
                               "type": "i32", "value": "%0"},
            }],
        }
        self._assert_ir_chain_result(ir_func, 7)

    def test_compile_ir_sub(self):
        ir_func = {
            "name": "@test_ir_sub",
            "return_type": "i32",
            "blocks": [{
                "label": "entry",
                "instructions": [
                    {"result": "%0", "opcode": "sub", "type": "i32",
                     "operands": ["10", "3"]},
                ],
                "terminator": {"opcode": "ret", "void": False,
                               "type": "i32", "value": "%0"},
            }],
        }
        self._assert_ir_chain_result(ir_func, 7)

    def test_compile_ir_xor(self):
        ir_func = {
            "name": "@test_ir_xor",
            "blocks": [{
                "label": "entry",
                "instructions": [
                    {"result": "%0", "opcode": "xor", "type": "i32",
                     "operands": ["42", "42"]},
                ],
                "terminator": {"opcode": "ret", "void": False,
                               "type": "i32", "value": "%0"},
            }],
        }
        self._assert_ir_chain_result(ir_func, 0)

    def test_compile_ir_store_and_load(self):
        # alloca has no honest chain compilation (there is no stack-frame
        # allocator in the linear chain model).  A constant memory address
        # exercises the real store/load gadgets and has exact semantics.
        ir_func = {
            "name": "@test_store",
            "blocks": [{
                "label": "entry",
                "instructions": [
                    {"opcode": "store", "value": "42", "ptr": "0x9000"},
                    {"opcode": "load", "result": "%val", "ptr": "0x9000"},
                ],
                "terminator": {"opcode": "ret", "void": False,
                               "type": "i32", "value": "%val"},
            }],
        }
        state = self._assert_ir_chain_result(ir_func, 42)
        assert state["memory"][0x9000] == 42

    def test_compile_ir_icmp(self):
        ir_func = {
            "name": "@test_icmp",
            "blocks": [{
                "label": "entry",
                "instructions": [
                    {"result": "%cmp", "opcode": "icmp", "type": "i1",
                     "operands": ["5", "5"]},
                ],
                "terminator": {"opcode": "ret", "void": False,
                               "type": "i1", "value": "%cmp"},
            }],
        }
        state = self._assert_ir_chain_result(ir_func, 1)
        assert state["flags"]["zf"] == 1

    def test_produces_valid_chain_structure(self):
        """A valid chain must be a flat list of 8-byte-aligned integers —
        and shape is necessary, not sufficient: it must also execute the
        source computation without trap poisoning."""
        compiler, chain = self._compile_ast_cleanly("def foo(): return 1 + 2")
        assert len(chain.entries) > 0
        for entry in chain.entries:
            assert isinstance(entry, int)
            assert 0 <= entry < (1 << 64)
        state = ChainExecutor(compiler.finder).execute(chain)
        assert state["registers"]["rax"] == 3


# =========================================================================
# PayloadDisperser tests
# =========================================================================

class TestPayloadDisperser:
    """
    TestPayloadDisperser
    
    Positive test cases for payloaddisperser.
    """
    def test_disperse_unsatisfiable_spacing_raises_honestly(self):
        # Pigeonhole: 10 entries spanning only 32 bytes can never all be
        # 16 apart — no permutation of the input satisfies the constraint.
        # The old implementation fabricated unrelated entries to pass;
        # the honest contract is NotImplementedError.
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain(
            [0x401000, 0x401002, 0x401004, 0x401006, 0x401008,
             0x40100A, 0x40100C, 0x40100E, 0x401010, 0x401020],
            source_func="disperse_test",
        )
        disperser = PayloadDisperser(finder)
        import pytest
        with pytest.raises(NotImplementedError):
            disperser.disperse(chain, gap_min=16)

    def test_disperse_preserves_entry_count(self):
        # A chain already satisfying the spacing constraint passes through
        # unchanged — entry count and values preserved exactly.
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 0x401020, 0x401100])
        disperser = PayloadDisperser(finder)
        out = disperser.disperse(chain)
        assert len(out.entries) == len(chain.entries)
        assert out.entries == chain.entries

    def test_disperse_single_entry_unchanged(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000])
        disperser = PayloadDisperser(finder)
        out = disperser.disperse(chain)
        assert len(out.entries) == 1

    def test_disperse_empty_chain(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([])
        disperser = PayloadDisperser(finder)
        out = disperser.disperse(chain)
        assert len(out.entries) == 0

    def test_remap_through_indirection_table(self):
        # Well-formed chain: pop rax 0x42; pop rbx 0x43; ret sink.
        # (The previous version of this test used three consecutive pop
        # gadget addresses — a structurally malformed chain whose second
        # and third entries are immediates/truncated pops under the real
        # execution model, and it asserted the old value-keyed mapping.)
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 0x42, 0x401002, 0x43, 0x4010F0])
        disperser = PayloadDisperser(finder)
        ind = disperser.remap_through_indirection_table(chain, 0x200000, seed=1)
        assert isinstance(ind, IndirectedChain)
        assert len(ind.chain.entries) == len(chain.entries)
        # Position-keyed slot map: one slot per control-flow entry
        # (positions 0, 2, 4); immediates (1, 3) are never remapped.
        assert sorted(ind.slot_map) == [0, 2, 4]
        for pos, slot in ind.slot_map.items():
            assert slot >= 0x200000
            assert ind.chain.entries[pos] == slot
        assert ind.chain.entries[1] == 0x42
        assert ind.chain.entries[3] == 0x43
        # The reversal map is faithful: resolving the thunks reproduces
        # the input chain exactly.
        assert ind.resolve_entries() == chain.entries

    def test_scatter_to_blobs(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 0x401002, 0x401004, 0x401006,
                          0x401008, 0x40100A])
        disperser = PayloadDisperser(finder)
        blobs = disperser.scatter_to_blobs(chain, chunk_size=2)
        assert len(blobs) == 3
        for base, blob in blobs:
            assert len(blob) == 16
            assert base > 0

    def test_encrypt_decrypt_roundtrip(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        orig = RopChain([0x401000, 0x42, 0x401002])
        disperser = PayloadDisperser(finder)
        encrypted, key = disperser.encrypt_chain(orig)
        assert len(encrypted) == len(orig.entries) * 8
        decrypted = PayloadDisperser.decrypt_chain(encrypted, key)
        assert decrypted == orig.entries

    def test_encrypt_with_explicit_key(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 0x42])
        disperser = PayloadDisperser(finder)
        key = b"\xAB" * 32
        enc, _ = disperser.encrypt_chain(chain, key)
        dec = PayloadDisperser.decrypt_chain(enc, key)
        assert dec == chain.entries

    def test_encrypt_different_keys_different_output(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 0x42])
        disperser = PayloadDisperser(finder)
        enc_a, _ = disperser.encrypt_chain(chain, b"\xAA" * 32)
        enc_b, _ = disperser.encrypt_chain(chain, b"\xBB" * 32)
        assert enc_a != enc_b


# =========================================================================
# ChainExecutor tests — structural execution used to prove preservation
# =========================================================================

def _compiled_chain(source: str):
    """Compile source's first FunctionDef into a RopChain."""
    finder = GadgetFinder()
    finder.find_gadgets()
    compiler = RopCompiler(finder=finder)
    tree = ast.parse(source)
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef))
    return compiler.compile(func), finder


class TestChainExecutor:
    """The executor simulates ret-driven chain execution against the
    gadget database.  It exists so dispersion transforms can be proven
    semantics-preserving rather than assumed."""

    def test_execute_simple_chain(self):
        # pop rax 0x2A; ret sink — final state must hold rax=0x2A.
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 0x2A, 0x4010F0])
        state = ChainExecutor(finder).execute(chain)
        assert state["registers"]["rax"] == 0x2A
        assert state["steps"] == 2

    def test_execute_compiled_chain(self):
        chain, finder = _compiled_chain(
            # LA-826: was f(a, b) with runtime parameters silently zeroed --
            # (0+0)^0xFF is not a compilation of a+b.  Concrete constants
            # exercise the same executor machinery honestly.
            "def f():\n    x = 0x10 + 0x20\n    y = x ^ 0xFF\n    return y")
        state = ChainExecutor(finder).execute(chain)
        # (0x10+0x20)^0xFF = 0x30^0xFF = 0xCF in rax; rdi retains the
        # xor's second operand 0xFF.
        assert state["registers"]["rax"] == 0xCF
        assert state["registers"]["rdi"] == 0xFF

    def test_execute_load_store(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        compiler = RopCompiler(finder=finder)
        ir_func = {
            "name": "@mem",
            "blocks": [{
                "label": "entry",
                "instructions": [
                    {"opcode": "store", "value": "0x55", "ptr": "0x9000"},
                    {"opcode": "load", "result": "%v", "ptr": "0x9000"},
                ],
                "terminator": {"opcode": "ret", "void": True,
                               "type": "void"},
            }],
        }
        compiler.compile_ir_function(ir_func)
        state = ChainExecutor(finder).execute(compiler.chain)
        assert state["memory"].get(0x9000) == 0x55

    def test_execute_unknown_target_fails_loud(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 1, 0xDEADBEEF])
        with pytest.raises(ChainExecutionError) as ei:
            ChainExecutor(finder).execute(chain)
        assert ei.value.position == 2

    def test_execute_pivot_gadget_fails_loud(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        # xchg rax, rsp is a stack pivot: outside the linear chain model.
        chain = RopChain([0x4010C0, 0x4010F0])
        with pytest.raises(ChainExecutionError):
            ChainExecutor(finder).execute(chain)


# =========================================================================
# Indirection table tests — X3 dispersion mechanism
# =========================================================================

class TestIndirection:
    """remap_through_indirection_table: the honest dispersion mechanism.

    Properties under test:
      a) semantics — original and indirected chains execute to identical
         machine states (ChainExecutor decodes the real thunk bytes).
      b) dispersion — no gadget address survives in the indirected chain
         bytes; slot order is decorrelated from execution order; output
         varies with the seed.
      c) fail-closed — malformed chains, un-encodable distances, and
         stack pivots raise instead of producing corrupt output.
    """

    def test_semantics_preserved_compiled_chain(self):
        chain, finder = _compiled_chain(
            "def f():\n    x = 0x10 + 0x20\n    y = x ^ 0xFF\n    return y")
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=7)
        ex = ChainExecutor(finder)
        before = ex.execute(chain)
        after = ex.execute(ind.chain, indirection=ind)
        # Machine-state equality modulo step accounting.
        for key in ("registers", "memory", "flags", "events"):
            assert after[key] == before[key], f"{key} diverged"

    def test_semantics_preserved_ir_chain(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        compiler = RopCompiler(finder=finder)
        ir_func = {
            "name": "@work",
            "blocks": [{
                "label": "entry",
                "instructions": [
                    {"result": "%0", "opcode": "mul", "type": "i32",
                     "operands": ["6", "7"]},
                    {"result": "%1", "opcode": "add", "type": "i32",
                     "operands": ["%0", "5"]},
                    {"result": "%2", "opcode": "sub", "type": "i32",
                     "operands": ["%1", "2"]},
                ],
                "terminator": {"opcode": "ret", "void": False,
                               "type": "i32", "value": "%2"},
            }],
        }
        compiler.compile_ir_function(ir_func)
        chain = compiler.chain
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=11)
        ex = ChainExecutor(finder)
        before = ex.execute(chain)
        after = ex.execute(ind.chain, indirection=ind)
        assert after["registers"] == before["registers"]
        # 6*7+5-2 = 45
        assert after["registers"]["rax"] == 45

    def test_roundtrip_resolve_exact(self):
        chain, finder = _compiled_chain(
            "def f():\n    x = 10\n    x += 5\n    return x")
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=3)
        assert ind.resolve_entries() == chain.entries

    def test_no_gadget_addresses_in_chain_bytes(self):
        # The dispersion claim: byte-signature matching on the chain
        # fails because NO original control-flow value survives.
        chain, finder = _compiled_chain(
            "def f():\n    x = 0x10 + 0x20\n    y = x ^ 0xFF\n    return y")
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=5)
        blob = ind.chain.to_bytes()
        for pos, kind in enumerate(ind.kinds):
            if kind == RopChain.KIND_ADDR:
                orig = chain.entries[pos].to_bytes(8, "little")
                assert orig not in blob, (
                    f"control-flow value {chain.entries[pos]:#x} still "
                    f"present in indirected chain")
        # Stronger: no synthetic gadget address appears anywhere in the
        # emitted chain bytes (immediates here are small values).
        for g in finder.all_gadgets:
            assert g.address.to_bytes(8, "little") not in blob

    def test_every_thunk_decodes_to_original_gadget(self):
        chain, finder = _compiled_chain("def f():\n    return 42")
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=9)
        for pos, slot in ind.slot_map.items():
            target = IndirectedChain.decode_thunk(
                ind.table_bytes, ind.table_base, slot)
            assert target == chain.entries[pos]

    def test_immediates_never_remapped(self):
        chain, finder = _compiled_chain(
            "def f():\n    x = 0x10 + 0x20\n    return x")
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=2)
        for pos, kind in enumerate(ind.kinds):
            if kind == RopChain.KIND_IMM:
                assert ind.chain.entries[pos] == chain.entries[pos]
                assert pos not in ind.slot_map

    def test_repeated_gadgets_get_distinct_slots(self):
        # The old value-keyed mapping collapsed repeated gadget addresses
        # and could not be reversed.  Position-keyed slots must not.
        finder = GadgetFinder()
        finder.find_gadgets()
        # pop rax 1; pop rax 2; ret — the pop rax gadget repeats.
        chain = RopChain([0x401000, 1, 0x401000, 2, 0x4010F0])
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=4)
        slots = [ind.slot_map[0], ind.slot_map[2]]
        assert slots[0] != slots[1]
        # Both resolve to the same original gadget; the repetition is
        # preserved faithfully.
        for pos in (0, 2):
            target = IndirectedChain.decode_thunk(
                ind.table_bytes, ind.table_base, ind.slot_map[pos])
            assert target == 0x401000
        assert ind.resolve_entries() == chain.entries

    def test_slot_order_decorrelated_from_execution_order(self):
        # If slots were allocated in chain order the chain would be a
        # monotonically increasing run of table pointers — a signature of
        # its own.  Shuffled assignment must break that.
        chain, finder = _compiled_chain(
            "def f():\n    x = 0x10 + 0x20\n    y = x ^ 0xFF\n    return y")
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=7)
        assert len(ind.slot_map) >= 4, "test needs several cf entries"
        ordered_slots = [ind.slot_map[p] for p in sorted(ind.slot_map)]
        assert ordered_slots != sorted(ordered_slots), (
            "slot sequence still ordered — dispersion incomplete")
        # And the set of slots is exactly one per cf position.
        assert len(set(ind.slot_map.values())) == len(ind.slot_map)

    def test_seed_determinism_and_diversity(self):
        chain, finder = _compiled_chain(
            "def f():\n    x = 0x10 + 0x20\n    y = x ^ 0xFF\n    return y")
        d = PayloadDisperser(finder)
        a = d.remap_through_indirection_table(chain, seed=17)
        b = d.remap_through_indirection_table(chain, seed=17)
        c = d.remap_through_indirection_table(chain, seed=18)
        assert a.chain.entries == b.chain.entries
        assert a.table_bytes == b.table_bytes
        # Different seed => different byte signature, same semantics.
        assert a.chain.entries != c.chain.entries
        assert c.resolve_entries() == chain.entries

    def test_table_bytes_are_real_jmp_thunks(self):
        chain, finder = _compiled_chain("def f():\n    return 1")
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=0)
        for pos, slot in ind.slot_map.items():
            off = slot - ind.table_base
            assert ind.table_bytes[off] == 0xE9  # jmp rel32 opcode
            # Padding bytes are int3 traps — landing mid-slot faults.
            for pad in range(off + 5, off + ind.slot_size):
                assert ind.table_bytes[pad] == TRAP_PLACEHOLDER

    def test_kinds_inference_on_untracked_chain(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        d = PayloadDisperser(finder)
        chain = RopChain([0x401000, 0x42, 0x401002, 0x43, 0x4010F0])
        assert not chain.kinds_valid()  # built without tracking
        assert d.infer_entry_kinds(chain) == [
            "addr", "imm", "addr", "imm", "addr"]
        ind = d.remap_through_indirection_table(chain, seed=6)
        assert ind.resolve_entries() == chain.entries

    def test_compiler_tracked_kinds_match_inference(self):
        # Compile-time kind tracking and structural inference must agree
        # on chains where both apply — the two mechanisms cross-check.
        chain, finder = _compiled_chain(
            "def f():\n    x = 0x10 + 0x20\n    return x")
        assert chain.kinds_valid()
        inferred = PayloadDisperser(finder).infer_entry_kinds(chain)
        assert inferred == chain.kinds

    def test_fail_closed_unknown_control_flow(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 1, 0xDEADBEEF])
        with pytest.raises(ValueError, match="not a gadget"):
            PayloadDisperser(finder).remap_through_indirection_table(chain)

    def test_fail_closed_truncated_chain(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        # pop rax consumes a word past the end — structurally malformed.
        chain = RopChain([0x401000])
        with pytest.raises(ValueError, match="truncated"):
            PayloadDisperser(finder).infer_entry_kinds(chain)

    def test_fail_closed_rel32_range(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 1, 0x4010F0])
        with pytest.raises(ValueError, match="jmp rel32 range"):
            PayloadDisperser(finder).remap_through_indirection_table(
                chain, table_base=0x7F00000000)

    def test_fail_closed_slot_too_small(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        chain = RopChain([0x401000, 1, 0x4010F0])
        with pytest.raises(ValueError, match="jmp rel32 thunk"):
            PayloadDisperser(finder).remap_through_indirection_table(
                chain, slot_size=4)

    def test_fail_closed_stack_pivot_gadget(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        # xchg rax, rsp pivots: inference cannot model the cursor.
        chain = RopChain([0x4010C0, 0x401002])
        with pytest.raises(ValueError, match="linear chain model"):
            PayloadDisperser(finder).infer_entry_kinds(chain)

    def test_trap_poisoned_chain_fails_identically(self):
        # A chain poisoned by uncompilable constructs must fail loud at
        # the SAME position whether indirected or not — indirection
        # preserves the fail-loud contract, it does not launder it.
        chain, finder = _compiled_chain(
            "def f():\n    x = 1\n    import os\n    return x")
        assert TRAP_PLACEHOLDER in chain.entries
        ind = PayloadDisperser(finder).remap_through_indirection_table(
            chain, seed=8)
        ex = ChainExecutor(finder)
        with pytest.raises(ChainExecutionError) as e1:
            ex.execute(chain)
        with pytest.raises(ChainExecutionError) as e2:
            ex.execute(ind.chain, indirection=ind)
        assert e1.value.position == e2.value.position

    def test_runtime_source_indirected(self):
        chain, finder = _compiled_chain("def f():\n    return 7")
        d = PayloadDisperser(finder)
        ind = d.remap_through_indirection_table(chain, seed=1)
        source = d.generate_indirected_runtime_source(ind, b"k" * 32)
        assert "rop_exec.h" in source
        assert "rop_load_and_exec_indirect" in source
        assert "_rop_enc_table" in source
        assert "_ROP_TABLE_BASE" in source

    def test_indirected_table_slots_not_in_chain_order(self):
        # Two remaps of the same chain with different seeds share no
        # slot sequence: diversity across builds.
        chain, finder = _compiled_chain(
            "def f():\n    x = 0x10 + 0x20\n    y = x ^ 0xFF\n    return y")
        d = PayloadDisperser(finder)
        a = d.remap_through_indirection_table(chain, seed=21)
        b = d.remap_through_indirection_table(chain, seed=22)
        assert a.chain.to_bytes() != b.chain.to_bytes()
        assert a.resolve_entries() == b.resolve_entries() == chain.entries


# =========================================================================
# Integration tests
# =========================================================================

class TestIntegration:
    """
    TestIntegration
    
    Positive test cases for integration.
    """
    def test_full_pipeline_compiles_and_disperses(self):
        finder = GadgetFinder()
        finder.find_gadgets()
        compiler = RopCompiler(finder=finder)
        # LA-826: runtime parameter seed was silently zeroed -- concrete
        # constants compile the same machinery honestly.
        tree = ast.parse("def keygen():\n    x = 0x11 + 42\n    y = x ^ 0xFF\n    return y")
        chain = compiler.compile(tree.body[0])
        assert chain.gadget_count > 0, "Compiler should produce a chain"

        disperser = PayloadDisperser(finder)
        dispersed = disperser.disperse(chain, gap_min=16)
        assert len(dispersed.entries) == len(chain.entries)

        # The default strengthening path: indirection-table dispersion.
        # Executing both forms must yield identical machine state, and
        # the indirected chain bytes must carry no gadget signature.
        ind = disperser.remap_through_indirection_table(chain, seed=13)
        ex = ChainExecutor(finder)
        before = ex.execute(chain)
        after = ex.execute(ind.chain, indirection=ind)
        for state_key in ("registers", "memory", "flags", "events"):
            assert after[state_key] == before[state_key]
        for g in finder.all_gadgets:
            assert g.address.to_bytes(8, "little") not in ind.chain.to_bytes()

        encrypted, key = disperser.encrypt_chain(chain)
        decrypted = PayloadDisperser.decrypt_chain(encrypted, key)
        assert decrypted == chain.entries

    def test_build_path_indirection_is_semantics_preserving(self):
        """Mirror of the build.py default --rop path: compile -> remap
        through the indirection table -> runtime source.  The artifact
        bytes (chain + table) contain no gadget addresses."""
        finder = GadgetFinder()
        finder.find_gadgets()
        compiler = RopCompiler(finder=finder)
        # LA-826: runtime parameter user_key was silently zeroed.
        tree = ast.parse("def license_check():\n    return 0x1234 ^ 0xABCD")
        chain = compiler.compile(tree.body[0])

        disperser = PayloadDisperser(finder)
        ind = disperser.remap_through_indirection_table(chain)
        src = disperser.generate_indirected_runtime_source(
            ind, b"\xAA" * 32)
        assert "rop_load_and_exec_indirect" in src

        ex = ChainExecutor(finder)
        assert (ex.execute(ind.chain, indirection=ind)["registers"]
                == ex.execute(chain)["registers"])

    def test_sample_rop_chain_produced(self):
        """Produce a sample ROP chain for a simple constant-data function
        and verify both structure and executed result."""
        finder = GadgetFinder()
        finder.find_gadgets()
        compiler = RopCompiler(finder=finder)
        tree = ast.parse("def license_check():\n    key = 0x1234\n    return key ^ 0xABCD")
        chain = compiler.compile(tree.body[0])
        assert chain.gadget_count > 0
        assert compiler.warnings == []
        assert TRAP_PLACEHOLDER not in chain.entries
        assert chain.gadget_count >= 3, (
            f"Expected at least 3 entries, got {chain.gadget_count}"
        )
        for e in chain.entries:
            assert isinstance(e, int)
        state = ChainExecutor(finder).execute(chain)
        assert state["registers"]["rax"] == (0x1234 ^ 0xABCD)
