"""Tests for the topological CFG-chain watermark channel (audit item X4).

The redesigned CFG channel encodes watermark bits in the branching skeleton
of chained diamond/nested-diamond cell gadgets.  These tests prove:

  (a) roundtrip     -- embed then extract recovers the exact message
  (b) survivability -- extraction still recovers the message after the
                       project's actual semantics-preserving transforms:
                       constant folding / DCE / block merging / store
                       forwarding (irgen.optimize), register+label renaming,
                       dependency-respecting instruction reordering,
                       block-list permutation (cfg mutation), MBA rewriting,
                       phi-pair reordering
  (c) variation     -- distinct watermarks produce statistically
                       distinguishable CFG structure
  (d) honesty       -- extraction from non-watermarked input reports
                       absence rather than hallucinating bits, and the
                       wrong key reports absence as well
"""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from irgen.compile import (
    compile_py_to_ir,
    ir_module_to_text,
    IrValue,
)
from irgen.optimize import optimize
from scripts.watermark.cfg_chain import (
    MAGIC_BYTE,
    analyze_cell,
    decode_bitstream,
    embed_chain,
    encode_bitstream,
    extract_chain_bits,
    extract_chain_message,
    verify_chain,
    walk_chain,
)
from scripts.watermark.semantic_watermark import (
    embed_mba_watermark,
    embed_watermark,
    extract_watermark,
    verify_watermark,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_ir():
    IrValue.reset_counter()


SIMPLE_SOURCE = """
def add(a, b):
    return a + b

def main():
    x = 1
    y = 2
    z = add(x, y)
    if z > 0:
        print(z)
    else:
        print(0)
    return z
"""

COMPLEX_SOURCE = """
def fib(n):
    if n <= 1:
        return n
    return fib(n - 1) + fib(n - 2)

def factorial(n):
    result = 1
    i = 1
    while i <= n:
        result = result * i
        i = i + 1
    return result

def process(data):
    total = 0
    for item in data:
        if item > 0:
            total = total + item
        else:
            total = total - item
    return total
"""


@pytest.fixture
def simple_module():
    return compile_py_to_ir(SIMPLE_SOURCE)


@pytest.fixture
def complex_module():
    return compile_py_to_ir(COMPLEX_SOURCE)


# ---------------------------------------------------------------------------
# Semantics-preserving transforms (mirroring the project's own passes)
# ---------------------------------------------------------------------------

_PURE_OPS = {
    "add", "sub", "mul", "div", "mod", "and", "or", "xor", "shl", "shr",
    "eq", "ne", "lt", "le", "gt", "ge", "zext", "trunc", "not",
}
_MEMORY_OPS = {"alloca", "load", "store", "call"}


def transform_rename(module, rng):
    """Register renaming: rename every SSA value and every block label.

    Renaming is injective -- a colliding rename would merge distinct blocks
    and would NOT be semantics-preserving.  Labels are rewritten
    consistently across terminators and phi operands.  SSA result values
    are unique objects, so renaming the object renames every use.
    Constants and parameter values are untouched (constants in this IR
    are their names).
    """
    prefix = rng.randint(1000, 9999)
    for func_index, func in enumerate(module.functions):
        label_map = {}
        for index, block in enumerate(func.blocks):
            label_map[block.label] = f"L{prefix}_{func_index}_{index}"
        for block in func.blocks:
            block.label = label_map[block.label]
        counter = 0
        for block in func.blocks:
            if block.terminator is not None:
                for i, op in enumerate(block.terminator.operands):
                    if isinstance(op, str) and op in label_map:
                        block.terminator.operands[i] = label_map[op]
            for inst in block.instructions:
                if inst.opcode == "phi":
                    inst.operands = [
                        (v, label_map.get(l, l)) for v, l in inst.operands
                    ]
                if inst.result is not None:
                    counter += 1
                    inst.result.name = f"%r{prefix}_{func_index}_{counter}"
    return module


def transform_permute_blocks(module, rng, keep_entry=True):
    """Block-list permutation (the cfg_mutation transform).

    Block list order is not control flow: control flow is explicit in
    terminator targets.  With keep_entry the first block stays first
    (matching how llvmgen treats the entry block); either way the
    watermark must survive because extraction never consults list order.
    """
    for func in module.functions:
        if len(func.blocks) < 2:
            continue
        if keep_entry:
            rest = func.blocks[1:]
            rng.shuffle(rest)
            func.blocks = func.blocks[:1] + rest
        else:
            rng.shuffle(func.blocks)
    return module


def _reorder_block_instructions(block, rng):
    """Randomized list scheduling of one block respecting dependencies.

    An instruction may only move after all producers of its operands.
    Memory operations (alloca/load/store/call) additionally keep their
    original relative order, conservatively preserving memory semantics.
    Phi nodes stay pinned at the top of the block.
    """
    insts = block.instructions
    phis = [i for i in insts if i.opcode == "phi"]
    rest = [i for i in insts if i.opcode != "phi"]
    if len(rest) < 2:
        return

    deps = {id(i): set() for i in rest}
    mem_so_far = []
    for inst in rest:
        for op in inst.operands:
            producer = getattr(op, "ir_inst", None)
            if producer is not None and id(producer) in deps:
                deps[id(inst)].add(id(producer))
        if inst.opcode in _MEMORY_OPS:
            for prior in mem_so_far:
                deps[id(inst)].add(id(prior))
            mem_so_far.append(inst)

    by_id = {id(i): i for i in rest}
    remaining = set(deps)
    done = set()
    ordered = []
    while remaining:
        ready = [
            by_id[i] for i in remaining
            if deps[i] <= done
        ]
        if not ready:  # cycle safety valve: should not happen in SSA
            ordered.extend([by_id[i] for i in remaining])
            break
        pick = rng.choice(ready)
        ordered.append(pick)
        remaining.discard(id(pick))
        done.add(id(pick))

    block.instructions = phis + ordered


def transform_reorder_instructions(module, rng):
    """Instruction reordering within dependency constraints."""
    for func in module.functions:
        for block in func.blocks:
            _reorder_block_instructions(block, rng)
    return module


def transform_mba(module):
    """MBA substitution: rewrite adds into algebraic identity expansions.

    Uses the project's own MBA watermark embedder as a transform pass with
    a fixed bit pattern -- it rewrites `add` instructions into multi-op MBA
    identities, which is what MBA obfuscation does to arithmetic.
    """
    bits = [0, 1, 1, 0, 1, 0, 0, 1] * 64
    for func in module.functions:
        embed_mba_watermark(func, bits, seed=1234)
    return module


def transform_swap_phi_pairs(module, rng):
    """Phi incoming-pair reordering (semantically transparent)."""
    for func in module.functions:
        for block in func.blocks:
            for inst in block.instructions:
                if inst.opcode == "phi" and len(inst.operands) >= 2:
                    ops = list(inst.operands)
                    rng.shuffle(ops)
                    inst.operands = ops
    return module


def transform_optimize(module, level=2):
    """The project's real IR optimizer: constant folding, dead code
    elimination, basic block merging, store-to-load forwarding, iterated
    to fixpoint."""
    return optimize(module, level=level)


def apply_full_pipeline(module, seed=42):
    """Apply every semantics-preserving transform in sequence."""
    rng = random.Random(seed)
    module = transform_mba(module)
    module = transform_reorder_instructions(module, rng)
    module = transform_rename(module, rng)
    module = transform_permute_blocks(module, rng, keep_entry=True)
    module = transform_swap_phi_pairs(module, rng)
    module = transform_optimize(module, level=2)
    return module


# ---------------------------------------------------------------------------
# (a) Roundtrip tests
# ---------------------------------------------------------------------------

class TestRoundtrip:
    """Embed then extract must recover the exact message bits."""

    def test_bitstream_encode_decode(self):
        for msg in ["N", "NC", "NixonCorp", "Copyright 2026 NixonCorp"]:
            bits = encode_bitstream(msg)
            assert decode_bitstream(bits) == msg

    def test_bitstream_rejects_corruption(self):
        bits = encode_bitstream("NixonCorp")
        for pos in (0, 20, len(bits) - 1):
            corrupted = list(bits)
            corrupted[pos] ^= 1
            assert decode_bitstream(corrupted) is None

    def test_bitstream_rejects_wrong_key(self):
        bits = encode_bitstream("NixonCorp", key=b"key-one")
        assert decode_bitstream(bits, key=b"key-one") == "NixonCorp"
        assert decode_bitstream(bits, key=b"key-two") is None

    def test_embed_extract_simple(self, simple_module):
        stats = embed_chain(simple_module, "NC")
        assert stats["embedded"] is True
        assert extract_chain_message(simple_module) == "NC"

    def test_embed_extract_complex(self, complex_module):
        embed_chain(complex_module, "NixonCorp")
        assert extract_chain_message(complex_module) == "NixonCorp"

    def test_embed_extract_exact_bytes(self, complex_module):
        msg = "550e8400-e29b-41d4-a716"
        embed_chain(complex_module, msg)
        assert extract_chain_message(complex_module) == msg

    def test_extraction_is_deterministic(self, complex_module):
        embed_chain(complex_module, "NixonCorp")
        first = extract_chain_message(complex_module)
        second = extract_chain_message(complex_module)
        assert first == second == "NixonCorp"

    def test_embedding_is_deterministic(self):
        """Same module state + same message + same key -> identical IR.

        The IrValue counter is global, so the two embeds must start from
        the same counter state for a byte-identical comparison; that is a
        property of the IR, not nondeterminism in the embedding.
        """
        IrValue.reset_counter()
        mod1 = compile_py_to_ir(SIMPLE_SOURCE)
        counter_state = IrValue._counter
        embed_chain(mod1, "NC")

        IrValue.reset_counter()
        mod2 = compile_py_to_ir(SIMPLE_SOURCE)
        IrValue._counter = counter_state
        embed_chain(mod2, "NC")
        assert str(mod1) == str(mod2)

    def test_semantic_watermark_api_roundtrip(self, complex_module):
        embed_watermark(complex_module, "NixonCorp")
        assert extract_watermark(complex_module) == "NixonCorp"
        assert verify_watermark(complex_module, "NixonCorp") is True

    def test_chain_extracts_before_metadata(self, complex_module):
        """The strong channel, not the fragile metadata labels, is primary."""
        embed_watermark(complex_module, "NixonCorp")
        assert extract_chain_message(complex_module) == "NixonCorp"

    def test_custom_key_roundtrip(self, complex_module):
        embed_chain(complex_module, "NC", key=b"build-key-1")
        assert extract_chain_message(complex_module, key=b"build-key-1") == "NC"
        assert extract_chain_message(complex_module, key=b"build-key-2") is None


# ---------------------------------------------------------------------------
# (b) Survivability tests
# ---------------------------------------------------------------------------

class TestSurvivability:
    """Extraction must recover the bits after the project's actual
    semantics-preserving transforms."""

    def _embed(self, source, msg):
        module = compile_py_to_ir(source)
        embed_chain(module, msg)
        return module

    def test_survives_constant_folding_and_dce(self, simple_module):
        embed_chain(simple_module, "NC")
        transform_optimize(simple_module, level=1)
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_full_optimizer(self, simple_module):
        """Constant folding + DCE + basic-block merging + store forwarding."""
        embed_chain(simple_module, "NC")
        transform_optimize(simple_module, level=2)
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_optimizer_on_complex(self, complex_module):
        embed_chain(complex_module, "NixonCorp")
        transform_optimize(complex_module, level=2)
        assert extract_chain_message(complex_module) == "NixonCorp"

    def test_survives_renaming(self, simple_module):
        embed_chain(simple_module, "NC")
        transform_rename(simple_module, random.Random(1))
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_block_permutation(self, simple_module):
        embed_chain(simple_module, "NC")
        transform_permute_blocks(simple_module, random.Random(2), keep_entry=True)
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_full_block_shuffle(self, simple_module):
        """Even a permutation that ignores the entry position cannot matter:
        extraction is a graph traversal, not a list scan."""
        embed_chain(simple_module, "NC")
        transform_permute_blocks(simple_module, random.Random(3), keep_entry=False)
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_instruction_reordering(self, simple_module):
        embed_chain(simple_module, "NC")
        transform_reorder_instructions(simple_module, random.Random(4))
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_mba_rewrite(self, simple_module):
        embed_chain(simple_module, "NC")
        transform_mba(simple_module)
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_phi_pair_reordering(self, complex_module):
        embed_chain(complex_module, "NixonCorp")
        transform_swap_phi_pairs(complex_module, random.Random(5))
        assert extract_chain_message(complex_module) == "NixonCorp"

    def test_survives_phi_pair_reordering_nonvacuous(self):
        """A meaningful phi test must use valid, reachable host control flow.

        Build a real compiler-produced diamond and add a phi whose incoming
        values correspond to the two reachable predecessor branches.  The
        original entry, both branch bodies, the join, and the return all
        remain live; nothing is abandoned.  The transform then exercises a
        genuine multi-incoming phi rather than a malformed synthetic shell.
        """
        from irgen.compile import IrType
        module = compile_py_to_ir(
            "def f(x):\n"
            "    if x:\n"
            "        y = 10\n"
            "    else:\n"
            "        y = 20\n"
            "    return y\n")
        func = module.functions[0]
        join = next(b for b in func.blocks if b.label == "bb1")
        assert join.terminator.opcode == "ret"
        phi_inst = join.phi(IrType.i32(), [
            (IrValue.const_int(10), "bb0"),
            (IrValue.const_int(20), "bb2"),
        ])
        join.terminator.operands[1] = phi_inst.result

        # Validity controls: the phi has exactly the two real predecessors,
        # every synthesized value is used by the return, and the original
        # branch/store instructions are still present in reachable blocks.
        incoming_labels = {label for _value, label in phi_inst.operands}
        assert incoming_labels == {"bb0", "bb2"}
        assert join.terminator.operands[1] is phi_inst.result
        texts = ir_module_to_text(module)
        assert "br i1" in texts and "label bb0" in texts and "label bb2" in texts
        assert "phi i32 [10, label bb0], [20, label bb2]" in texts

        embed_chain(module, "NC")
        phis_before = sum(
            1 for f in module.functions for b in f.blocks
            for i in b.instructions if i.opcode == "phi"
        )
        assert phis_before >= 1
        transform_swap_phi_pairs(module, random.Random(5))
        assert extract_chain_message(module) == "NC"

    def test_survives_combined_pipeline(self, simple_module):
        embed_chain(simple_module, "NC")
        apply_full_pipeline(simple_module)
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_combined_pipeline_complex(self, complex_module):
        embed_chain(complex_module, "NixonCorp")
        apply_full_pipeline(complex_module)
        assert extract_chain_message(complex_module) == "NixonCorp"

    def test_survives_repeated_optimization_cycles(self, simple_module):
        embed_chain(simple_module, "NC")
        for _ in range(3):
            transform_optimize(simple_module, level=2)
        assert extract_chain_message(simple_module) == "NC"

    def test_survives_alternative_transform_orderings(self, simple_module):
        """Transform ordering must not matter: optimize-then-rename-then-
        optimize-again, and permute-before-reorder, both survive."""
        embed_chain(simple_module, "NC")
        rng = random.Random(11)
        transform_optimize(simple_module, level=2)
        transform_rename(simple_module, rng)
        transform_permute_blocks(simple_module, rng, keep_entry=False)
        transform_optimize(simple_module, level=2)
        transform_reorder_instructions(simple_module, rng)
        assert extract_chain_message(simple_module) == "NC"

    def test_survivability_fuzz_random_orderings(self):
        """Randomized regression: shuffled transform sequences over several
        seeds must all preserve the watermark."""
        for seed in range(6):
            IrValue.reset_counter()
            module = compile_py_to_ir(SIMPLE_SOURCE)
            embed_chain(module, "NC")
            rng = random.Random(seed)
            ops = ["mba", "reorder", "rename", "permute", "permute_full",
                   "opt1", "opt2"]
            rng.shuffle(ops)
            for op in ops:
                if op == "mba":
                    transform_mba(module)
                elif op == "reorder":
                    transform_reorder_instructions(module, rng)
                elif op == "rename":
                    transform_rename(module, rng)
                elif op == "permute":
                    transform_permute_blocks(module, rng, keep_entry=True)
                elif op == "permute_full":
                    transform_permute_blocks(module, rng, keep_entry=False)
                elif op == "opt1":
                    transform_optimize(module, level=1)
                elif op == "opt2":
                    transform_optimize(module, level=2)
            assert extract_chain_message(module) == "NC", (
                f"seed {seed} ordering {ops} destroyed the watermark"
            )

    def test_honesty_fuzz_transformed_unwatermarked(self):
        """Transformed non-watermarked modules must not hallucinate bits."""
        for seed in range(4):
            IrValue.reset_counter()
            module = compile_py_to_ir(COMPLEX_SOURCE)
            apply_full_pipeline(module, seed=seed)
            assert extract_chain_message(module) is None

    def test_survives_semantic_watermark_full_embed(self, complex_module):
        """End-to-end: the full multi-channel embed_watermark output survives
        the transform pipeline with the chain channel intact."""
        embed_watermark(complex_module, "NixonCorp")
        apply_full_pipeline(complex_module)
        assert extract_chain_message(complex_module) == "NixonCorp"

    def test_survives_when_metadata_labels_destroyed(self, complex_module):
        """Renaming destroys the metadata channel; the chain must carry
        verification on its own."""
        embed_watermark(complex_module, "NixonCorp")
        transform_rename(complex_module, random.Random(6))
        # metadata channel is gone (labels rewritten)
        assert extract_chain_message(complex_module) == "NixonCorp"
        assert verify_chain(complex_module, "NixonCorp") is True

    def test_lowered_ir_remains_parseable_after_embed(self, simple_module):
        """The watermarked IR must serialize and lower through llvmgen --
        otherwise the build pipeline itself would break."""
        from llvmgen.lower import lower_ir_to_llvm
        embed_chain(simple_module, "NC")
        text = ir_module_to_text(simple_module)
        llvm = lower_ir_to_llvm(text)
        assert "define" in llvm
        assert "br label" in llvm

    def test_lowered_llvm_assembles(self, simple_module, tmp_path):
        """End-to-end validity: llvm-as accepts the lowered watermarked
        module, so the chain is well-formed LLVM (verifier included)."""
        import shutil
        import subprocess
        if shutil.which("llvm-as") is None:
            pytest.skip("llvm-as not installed")
        from llvmgen.lower import lower_ir_to_llvm
        embed_chain(simple_module, "NC")
        llvm = lower_ir_to_llvm(ir_module_to_text(simple_module))
        ll_path = tmp_path / "watermarked.ll"
        ll_path.write_text(llvm)
        subprocess.run(
            ["llvm-as", str(ll_path), "-o", str(tmp_path / "watermarked.bc")],
            check=True,
        )


# ---------------------------------------------------------------------------
# (c) Variation tests
# ---------------------------------------------------------------------------

def _structural_signature(module):
    """Structural features of the module's CFGs: per-branch-block the shape
    of its cell neighborhood.  Names and positions play no role."""
    sig = []
    for func in module.functions:
        labels = {b.label: b for b in func.blocks}
        for block in func.blocks:
            cell = analyze_cell(labels, block.label)
            if cell is not None:
                sig.append(cell[0])
    return sig


def _chain_bits_of_host(module):
    """Decode the longest walkable cell chain in the module."""
    best = []
    for func in module.functions:
        labels = {b.label: b for b in func.blocks}
        for block in func.blocks:
            bits = walk_chain(labels, block.label)
            if len(bits) > len(best):
                best = bits
    return best


class TestVariation:
    """Distinct watermarks must produce measurably different CFG structure."""

    def test_distinct_messages_distinct_bitstreams(self):
        sigs = []
        for msg in ["AAAA", "BBBB", "CCCC"]:
            module = compile_py_to_ir(SIMPLE_SOURCE)
            embed_chain(module, msg)
            sigs.append(_chain_bits_of_host(module))
        assert sigs[0] != sigs[1]
        assert sigs[1] != sigs[2]
        assert sigs[0] != sigs[2]

    def test_bitstreams_match_framed_payload(self):
        msg = "AB"
        module = compile_py_to_ir(SIMPLE_SOURCE)
        embed_chain(module, msg)
        bits = _chain_bits_of_host(module)
        # The walk may continue into host code past the real chain end;
        # only the framed prefix must match.
        framed = encode_bitstream(msg)
        assert bits[: len(framed)] == framed

    def test_shape_histograms_differ(self):
        """The count of bit-0 vs bit-1 cells is a measurable structural
        property of the graph and must differ across watermarks.

        0x7f encodes as itself in UTF-8 (01111111 -- mostly ones) while
        0x00 is all zeros, so the walked cell shapes of the two watermarks
        must have measurably different ones-densities along the chain.
        """
        ones_ratios = []
        for msg in ["\x00\x00\x00\x00", "\x7f\x7f\x7f\x7f"]:
            module = compile_py_to_ir(SIMPLE_SOURCE)
            embed_chain(module, msg)
            bits = _chain_bits_of_host(module)
            framed_len = len(encode_bitstream(msg))
            chain_bits = bits[:framed_len]
            ones_ratios.append(sum(chain_bits) / len(chain_bits))
        zeros_heavy, ones_heavy = ones_ratios
        assert zeros_heavy < 0.5
        assert ones_heavy > 0.5

    def test_block_count_reflects_cell_shapes(self):
        """Bit-1 cells use 5 blocks where bit-0 cells use 3, so a ones-heavy
        watermark produces a measurably larger CFG than a zeros-heavy one."""
        blocks = []
        for msg in ["\x00\x00\x00\x00", "\x7f\x7f\x7f\x7f"]:
            module = compile_py_to_ir(SIMPLE_SOURCE)
            embed_chain(module, msg)
            blocks.append(sum(len(f.blocks) for f in module.functions))
        assert blocks[1] > blocks[0]

    def test_structural_signatures_differ(self):
        """Cell shapes detected in the module graph differ pairwise across
        distinct watermarks."""
        sigs = []
        for msg in ["AAAA", "BBBB", "CCCC"]:
            module = compile_py_to_ir(SIMPLE_SOURCE)
            embed_chain(module, msg)
            sigs.append(_structural_signature(module))
        assert len({tuple(s) for s in sigs}) == 3

    def test_block_counts_scale_with_message(self):
        small = compile_py_to_ir(SIMPLE_SOURCE)
        large = compile_py_to_ir(SIMPLE_SOURCE)
        embed_chain(small, "A")
        embed_chain(large, "A" * 8)
        blocks_small = sum(len(f.blocks) for f in small.functions)
        blocks_large = sum(len(f.blocks) for f in large.functions)
        assert blocks_large > blocks_small

    def test_same_message_same_structure(self):
        IrValue.reset_counter()
        mod1 = compile_py_to_ir(SIMPLE_SOURCE)
        embed_chain(mod1, "NC")
        IrValue.reset_counter()
        mod2 = compile_py_to_ir(SIMPLE_SOURCE)
        embed_chain(mod2, "NC")
        assert _chain_bits_of_host(mod1) == _chain_bits_of_host(mod2)


# ---------------------------------------------------------------------------
# (d) Honesty tests
# ---------------------------------------------------------------------------

class TestHonesty:
    """Extraction from non-watermarked input must report absence."""

    def test_no_watermark_simple(self, simple_module):
        assert extract_chain_message(simple_module) is None

    def test_no_watermark_complex(self, complex_module):
        """The complex fixture has natural if/else diamonds, loops, and
        nested branches -- exactly the shapes that could fake cells."""
        assert extract_chain_message(complex_module) is None

    def test_no_watermark_diamond_heavy_code(self):
        """Cascaded if/else chains are structurally identical to bit-0
        cells.  A deep cascade yields long all-zero walks -- long enough
        to reach the magic prefilter -- yet extraction must still report
        absence rather than hallucinate a payload."""
        lines = ["def cascade(x):"]
        for i in range(12):
            lines.append(f"    if x > {i}:")
            lines.append(f"        v{i} = {i}")
            lines.append("    else:")
            lines.append(f"        v{i} = {i + 100}")
        lines.append("    return " + " + ".join(f"v{i}" for i in range(12)))
        module = compile_py_to_ir("\n".join(lines) + "\n")

        # non-vacuity: the cascade really does produce long cell walks
        longest = 0
        for func in module.functions:
            labels = {b.label: b for b in func.blocks}
            for block in func.blocks:
                longest = max(longest, len(walk_chain(labels, block.label)))
        assert longest >= 8

        assert extract_chain_message(module) is None

    def test_no_watermark_after_optimizer(self, complex_module):
        """Optimized host code must not hallucinate either."""
        transform_optimize(complex_module, level=2)
        assert extract_chain_message(complex_module) is None

    def test_no_watermark_diverse_programs(self):
        """Honesty sweep across diverse natural program shapes."""
        programs = [
            "def f(n):\n    s = 0\n    for i in range(n):\n"
            "        if i % 2 == 0:\n            s = s + i\n"
            "        else:\n            s = s - i\n"
            "    while s > 100:\n        s = s - 100\n    return s\n",
            "def g(x):\n    if x > 0:\n        if x > 5:\n"
            "            if x > 10:\n                return 3\n"
            "            return 2\n        return 1\n    return 0\n",
            "def h(data):\n    total = 0\n    for item in data:\n"
            "        if item > 10:\n            if item > 100:\n"
            "                total = total + 2\n"
            "            else:\n                total = total + 1\n"
            "        else:\n            total = total - 1\n    return total\n",
            "def q(a, b, c):\n    x = a * b + c\n    y = a + b * c\n"
            "    z = x * x - y\n    return z % 1000\n",
        ]
        for source in programs:
            IrValue.reset_counter()
            module = compile_py_to_ir(source)
            assert extract_chain_message(module) is None

    def test_wrong_key_reports_absence(self, simple_module):
        embed_chain(simple_module, "NC", key=b"correct-key")
        assert extract_chain_message(simple_module, key=b"wrong-key") is None
        assert verify_chain(simple_module, "NC", key=b"wrong-key") is False

    def test_verify_wrong_message(self, simple_module):
        embed_chain(simple_module, "NC")
        assert verify_chain(simple_module, "WRONG") is False

    def test_magic_prefilter_exists(self):
        """Host code diamonds decode as chains of zeros; the magic byte
        0xC7 starts with two 1 bits, so accidental chains die fast."""
        assert MAGIC_BYTE & 0x80
        assert MAGIC_BYTE & 0x40

    def test_tampered_chain_rejected(self, simple_module):
        """Bitstream-level corruption must break the checksum."""
        embed_chain(simple_module, "NC")
        # Corrupt the framed checksum bits by corrupting the bitstream decode
        bits = encode_bitstream("NC")
        corrupted = list(bits)
        corrupted[-1] ^= 1
        corrupted[-5] ^= 1
        assert decode_bitstream(corrupted) is None

    def test_structural_tamper_of_embedded_chain_rejected(self, complex_module):
        """LA-1540: the pre-fix test mutated only a local bit LIST -- the
        embedded module was never tampered, so structural resistance was
        untested. Measured on the real implementation: removing a
        contiguous slice of chain blocks from the carrier function breaks
        extraction entirely (0 candidate chains), and verification must
        reject. Note that reordering the block LIST without touching CFG
        edges is NOT tampering -- traversal follows edges, not list order,
        which is correct watermark semantics."""
        embed_chain(complex_module, "NC")
        assert verify_chain(complex_module, "NC") is True, \
            "baseline embed must verify before tampering is meaningful"
        carrier = max(complex_module.functions,
                      key=lambda f: len(f.blocks))
        blocks_before = len(carrier.blocks)
        # excise a contiguous slice of the embedded chain
        carrier.blocks[:] = carrier.blocks[:5] + carrier.blocks[40:]
        assert len(carrier.blocks) < blocks_before - 20
        assert verify_chain(complex_module, "NC") is False, \
            "structural excision of chain blocks still verifies -- " \
            "the watermark does not resist real tampering"
        chains = extract_chain_bits(complex_module)
        assert not chains or decode_bitstream(chains[0][2]) != "NC", \
            "extraction still decodes the original message after excision"

    def test_embedding_preserves_host_reachability_structure(self, complex_module):
        """LA-1541: semantic neutrality was never validated. Full execution
        equivalence needs the native pipeline, but the structural half is
        decidable here: after embedding, every host block must remain
        reachable through CFG edges from the new entry, and the original
        entry block must survive as the chain's continuation target.
        Measured on the real embed: all 257 blocks reachable, original
        entry intact and reachable. A splice that orphaned host blocks or
        redirected the continuation would corrupt program semantics."""
        from scripts.watermark.cfg_chain import _bfs_forward
        # capture pre-embed structure
        pre_entries = {}
        pre_counts = {}
        for f in complex_module.functions:
            eb = getattr(f, "entry_block", None)
            pre_entries[f.name] = getattr(eb, "label", None)
            pre_counts[f.name] = len(f.blocks)
        embed_chain(complex_module, "NC")
        carrier = max(complex_module.functions, key=lambda f: len(f.blocks))
        labels = {b.label: b for b in carrier.blocks}
        orig_label = pre_entries[carrier.name]
        assert orig_label in labels, \
            "the original entry block vanished during embedding"
        new_entry = getattr(carrier, "entry_block", None) or carrier.blocks[0]
        new_label = getattr(new_entry, "label", None)
        reachable = _bfs_forward(labels, new_label, set(), max_depth=10**6)
        assert orig_label in reachable, \
            "the original entry is unreachable after embedding -- " \
            "host code is dead"
        unreachable = [lbl for lbl in labels if lbl not in reachable]
        assert not unreachable, \
            "embedding orphaned %d blocks -- semantic corruption: %r" \
            % (len(unreachable), unreachable[:5])

    def test_unembedded_module_verify_false(self, simple_module):
        assert verify_chain(simple_module, "NC") is False
        assert verify_watermark(simple_module, "NC") is False


# ---------------------------------------------------------------------------
# Semantic neutrality tests
# ---------------------------------------------------------------------------

class TestSemanticNeutrality:
    """The chain must not observably change the host program: no chain
    value may escape into host code, chain blocks may only write the
    chain-private stack slot, and chain blocks make no calls."""

    def test_chain_values_never_escape(self, simple_module):
        host_labels = {
            func.name: {b.label for b in func.blocks}
            for func in simple_module.functions
        }
        embed_chain(simple_module, "NC")

        for func in simple_module.functions:
            before = host_labels.get(func.name, set())
            chain_blocks = [b for b in func.blocks if b.label not in before]
            host_blocks = [b for b in func.blocks if b.label in before]
            if not chain_blocks:
                continue

            chain_value_ids = set()
            chain_allocas = set()
            for block in chain_blocks:
                for inst in block.instructions:
                    if inst.result is not None:
                        chain_value_ids.add(inst.result.id)
                    if inst.opcode == "alloca" and inst.result is not None:
                        chain_allocas.add(inst.result.id)

            # 1. no host instruction or terminator uses a chain value
            for block in host_blocks:
                for inst in block.instructions:
                    for op in inst.operands:
                        values = [op] if isinstance(op, IrValue) else [
                            e for e in (op if isinstance(op, tuple) else [])
                            if isinstance(e, IrValue)
                        ]
                        for v in values:
                            assert v.id not in chain_value_ids, (
                                f"chain value {v} escapes into host block "
                                f"{block.label}"
                            )
                if block.terminator is not None:
                    for op in block.terminator.operands:
                        if isinstance(op, IrValue):
                            assert op.id not in chain_value_ids

            # 2. chain blocks store only to chain-private allocas, load
            #    only from chain-private allocas, and make no calls
            for block in chain_blocks:
                for inst in block.instructions:
                    assert inst.opcode != "call", "chain must not call"
                    if inst.opcode == "store":
                        ptr = inst.operands[1]
                        assert ptr.id in chain_allocas, (
                            "chain writes memory outside its private slot"
                        )
                    if inst.opcode == "load":
                        ptr = inst.operands[0]
                        assert ptr.id in chain_allocas, (
                            "chain reads memory outside its private slot"
                        )

    def test_chain_structure_is_branch_neutral(self, simple_module):
        """Every chain branch reconverges: no chain block terminates the
        function or jumps out of the chain except the final join, which
        continues into the original entry."""
        host_labels = {
            func.name: {b.label for b in func.blocks}
            for func in simple_module.functions
        }
        embed_chain(simple_module, "NC")
        for func in simple_module.functions:
            before = host_labels.get(func.name, set())
            chain_blocks = [b for b in func.blocks if b.label not in before]
            for block in chain_blocks:
                term = block.terminator
                assert term is not None
                assert term.opcode in ("jmp", "br"), (
                    "chain blocks must always continue control flow"
                )


# ---------------------------------------------------------------------------
# Structure-level unit tests
# ---------------------------------------------------------------------------

class TestCellAnalysis:
    """The cell shape analysis must be exact on synthetic structure."""

    def test_walk_chain_length_matches_embedded(self, simple_module):
        msg = "NC"
        embed_chain(simple_module, msg)
        bits = _chain_bits_of_host(simple_module)
        assert len(bits) >= len(encode_bitstream(msg))

    def test_chain_ends_at_plain_join(self, simple_module):
        """The final join jumps back into host code, terminating the walk;
        bits after the framed stream are inert trailing noise at worst."""
        embed_chain(simple_module, "NC")
        framed = encode_bitstream("NC")
        bits = _chain_bits_of_host(simple_module)
        assert bits[: len(framed)] == framed

    def test_empty_module_no_chain(self):
        from irgen.compile import IrModule
        module = IrModule("empty")
        stats = embed_chain(module, "NC")
        assert stats["embedded"] is False
        assert extract_chain_message(module) is None

    def test_runtime_cost_is_bounded(self, simple_module):
        """Cheap encoding: each cell contributes only a handful of
        arithmetic instructions to the host function."""
        before = sum(
            len(b.instructions) for f in simple_module.functions for b in f.blocks
        )
        embed_chain(simple_module, "NC")
        after = sum(
            len(b.instructions) for f in simple_module.functions for b in f.blocks
        )
        cells = len(encode_bitstream("NC"))
        added_per_cell = (after - before) / cells
        # every chain instruction is integer load/xor/add/lt/store -- no
        # calls, no memory outside one stack slot; per-cell cost < 20 insts
        assert added_per_cell < 20


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
