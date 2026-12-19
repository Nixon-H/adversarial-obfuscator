"""Watermark block labels must never collide within a function.

The dead/continuation block labels were minted from a 16-bit random space
(`%04x`): one draw per embedded bit means a matrix-ci watermark (72 bits)
hit the birthday bound at ~4% per build, and IrFunction.new_block appends
without checking — a collision emits two blocks with the same label and
llc rejects the module.  Seeds 101 and 113 collide deterministically under
the old minting; the fix widens draws and redraws on collision.
"""
import sys
sys.path.insert(0, '.')
from irgen.compile import compile_py_to_ir, IrValue
from irgen.watermark import embed_watermark

SRC = ('def f(n):\n'
       '    acc = 0\n'
       '    for i in range(n):\n'
       '        acc ^= i\n'
       '    return acc\n'
       'print(f(5))\n')

BITS = [int(c) for ch in 'matrix-ci' for c in format(ord(ch), '08b')]


def _duplicates(seed):
    IrValue.reset_counter()
    mod = compile_py_to_ir(SRC)
    meta = {'encoded': BITS, 'build_seed': seed.to_bytes(16, 'big'), 'patterns': {}}
    mod = embed_watermark(mod, b'matrix-ci', meta)
    dupes = []
    for func in mod.functions:
        labels = [b.label for b in func.blocks]
        if len(labels) != len(set(labels)):
            dupes.append(func.name)
    return dupes


def test_colliding_seed_101_unique():
    assert not _duplicates(101), "seed 101 collided under 16-bit minting"


def test_colliding_seed_113_unique():
    assert not _duplicates(113), "seed 113 collided under 16-bit minting"


def test_no_duplicates_across_seed_sweep():
    for seed in range(40):
        assert not _duplicates(seed), f"seed {seed} produced duplicate labels"
