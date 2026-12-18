"""Regression pin: watermark edge interception must rewrite phi predecessors.

The watermark splice redirects a victim edge victim->target through the
watermark block.  Phi entries in target naming victim as the arriving
predecessor are orphaned by the move -- the emitted LLVM is invalid
(verifier: use of undefined value / phi predecessor mismatch), the exact
class behind the --watermark matrix lane llc failure of 2026-12-10
('%bb63' undefined at the use site; sibling manifestation: ptr/i32 type
confusion after mis-resolution).

These tests build phi-bearing functions, embed watermarks, and verify that
every phi incoming label names a block that actually branches to the phi's
block -- the structural invariant the LLVM verifier enforces.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from irgen.compile import compile_py_to_ir, IrValue
from irgen.watermark import embed_watermark


@pytest.fixture(autouse=True)
def reset_ir():
    IrValue.reset_counter()


LOOPY_SOURCE = '''
def branchy(a, b):
    x = a or b
    if x:
        y = (a and b) or 0
    else:
        y = (b or a) and 3
    z = y or x
    return z or 0
'''


def _phi_predecessor_violations(func):
    """Every phi incoming label must be a block whose terminator targets the
    phi's own block -- the LLVM verifier's structural requirement."""
    blocks = {b.label: b for b in func.blocks}

    def edges_of(b):
        t = b.terminator
        if t is None:
            return []
        if t.opcode == 'jmp':
            return [t.operands[0]] if t.operands else []
        if t.opcode == 'br':
            return list(t.operands[1:3])
        if t.opcode == 'switch':
            return list(t.operands[1:])
        return []

    bad = []
    for b in func.blocks:
        for inst in b.instructions:
            if getattr(inst, 'opcode', None) != 'phi':
                continue
            for val, lbl in inst.operands:
                pred = blocks.get(lbl)
                if pred is None:
                    bad.append((b.label, 'missing-block', lbl))
                    continue
                if b.label not in edges_of(pred):
                    bad.append((b.label, 'not-a-predecessor', lbl))
    return bad


def _compile_loopy():
    return compile_py_to_ir(LOOPY_SOURCE)


def test_loopy_fixture_actually_has_phis():
    mod = _compile_loopy()
    found = False
    for f in mod.functions:
        for b in f.blocks:
            for inst in b.instructions:
                if getattr(inst, 'opcode', None) == 'phi':
                    found = True
    assert found, 'fixture must exercise phi-bearing control flow or the pin is vacuous'


def test_phi_predecessors_consistent_before_watermark():
    mod = _compile_loopy()
    for f in mod.functions:
        assert _phi_predecessor_violations(f) == []


def test_phi_predecessors_consistent_after_watermark_embedding():
    for seed_bits in (0xA5, 0x3C, 0xFF, 0x01):
        mod = _compile_loopy()
        metadata = {'encoded': [(seed_bits >> i) & 1 for i in range(7, -1, -1)] * 2}
        embed_watermark(mod, bytes([seed_bits]), metadata)
        for f in mod.functions:
            violations = _phi_predecessor_violations(f)
            assert violations == [], (
                f'seed {seed_bits:#x} fn {getattr(f, "name", "?")}: phi predecessors orphaned '
                f'by watermark splice: {violations[:4]}'
            )


def test_watermark_embedding_still_embeds_blocks():
    """The phi-safety constraints must not neuter the watermark itself:
    blocks still get spliced in (the rollback path is for genuinely
    edge-free functions only)."""
    mod = _compile_loopy()
    before = sum(len(f.blocks) for f in mod.functions)
    metadata = {'encoded': [1, 0, 1, 1, 0, 1, 0, 0] * 2}
    embed_watermark(mod, b'k', metadata)
    after = sum(len(f.blocks) for f in mod.functions)
    assert after > before, 'watermark embedding added no blocks -- pin is vacuous'
