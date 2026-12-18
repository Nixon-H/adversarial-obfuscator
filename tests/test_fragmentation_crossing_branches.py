"""Fragmentation watermark must decline splits with cross-boundary branches.

Root-cause pin for the matrix-lane corruption (llc: use of undefined value
'%bb69'/'%bb63'): embed_fragmentation_watermark split functions positionally
at len(blocks)//2 with only a last-kept-block end-in-ret guard.  Interior
blocks of the kept half could still branch forward into the moved tail, and
moved blocks could branch back into the kept half (loop backedges) -- both
directions leave a terminator naming a label the function no longer defines.
The split must be declined whenever ANY reference crosses the boundary.
"""
import sys
sys.path.insert(0, '.')
from irgen.compile import IrModule, IrFunction, IrType
from scripts.watermark.semantic_watermark import embed_fragmentation_watermark


def _make_func_with_forward_branch():
    """Six blocks; bb0 branches conditionally to bb2/bb4 (bb4 crosses the
    midpoint split at 3); bb2 (the last kept block) ends in ret so the
    end-in-ret guard passes -- the exact geometry that slipped through."""
    func = IrFunction("victim", IrType.i32())
    labels = ["bb0", "bb1", "bb2", "bb3", "bb4", "bb5"]
    blocks = []
    for lbl in labels:
        b = func.new_block(label=lbl)
        blocks.append(b)
    # bb0: conditional forward branch bb2/bb4 -- bb4 is past the midpoint
    cond = blocks[0].alloca(IrType.i32())
    blocks[0].set_terminator("br", operands=[cond.result, "bb2", "bb4"])
    blocks[1].set_terminator("jmp", operands=["bb2"])
    # bb2 -- last kept block for split_point 3 -- ends in ret (guard passes)
    blocks[2].set_terminator("ret", operands=[IrType.i32(), cond.result])
    blocks[3].set_terminator("jmp", operands=["bb4"])
    blocks[4].set_terminator("jmp", operands=["bb5"])
    blocks[5].set_terminator("ret", operands=[IrType.i32(), cond.result])
    return func


def _make_func_with_backedge():
    """Moved-tail block branches back into the kept half (loop backedge)."""
    func = IrFunction("loopy", IrType.i32())
    labels = ["bb0", "bb1", "bb2", "bb3", "bb4", "bb5"]
    blocks = []
    for lbl in labels:
        b = func.new_block(label=lbl)
        blocks.append(b)
    cond = blocks[0].alloca(IrType.i32())
    blocks[0].set_terminator("jmp", operands=["bb1"])
    blocks[1].set_terminator("jmp", operands=["bb2"])
    blocks[2].set_terminator("ret", operands=[IrType.i32(), cond.result])
    blocks[3].set_terminator("jmp", operands=["bb4"])
    # bb4: backedge to bb1 -- crosses the boundary backwards
    blocks[4].set_terminator("br", operands=[cond.result, "bb1", "bb5"])
    blocks[5].set_terminator("ret", operands=[IrType.i32(), cond.result])
    return func


def _make_cleanly_splittable_func():
    """No reference crosses the midpoint: the split is legitimate and must
    still happen (keeps the pin non-vacuous in the allow direction)."""
    func = IrFunction("clean", IrType.i32())
    labels = ["bb0", "bb1", "bb2", "bb3", "bb4", "bb5"]
    blocks = []
    for lbl in labels:
        b = func.new_block(label=lbl)
        blocks.append(b)
    cond = blocks[0].alloca(IrType.i32())
    blocks[0].set_terminator("jmp", operands=["bb1"])
    blocks[1].set_terminator("jmp", operands=["bb2"])
    blocks[2].set_terminator("ret", operands=[IrType.i32(), cond.result])
    # tail is self-contained: bb3->bb4->bb5->ret, no reference back
    blocks[3].set_terminator("jmp", operands=["bb4"])
    blocks[4].set_terminator("jmp", operands=["bb5"])
    blocks[5].set_terminator("ret", operands=[IrType.i32(), cond.result])
    return func


def _orphan_scan(func):
    defined = {b.label for b in func.blocks}
    refs = set()
    for b in func.blocks:
        t = getattr(b, "terminator", None)
        if t is not None:
            for op in getattr(t, "operands", []) or []:
                if isinstance(op, str):
                    refs.add(op)
    return {r for r in refs if r not in defined and r.startswith("bb")}


def test_forward_crossing_split_declined():
    mod = IrModule("m")
    victim = _make_func_with_forward_branch()
    mod.functions.append(victim)
    embed_fragmentation_watermark(mod, [1], seed=0)
    assert len(mod.functions) == 1, \
        "forward-crossing split must be declined, but a fragment was created"
    assert not _orphan_scan(victim), "kept half must not lose branch targets"


def test_backedge_crossing_split_declined():
    mod = IrModule("m")
    loopy = _make_func_with_backedge()
    mod.functions.append(loopy)
    embed_fragmentation_watermark(mod, [1], seed=0)
    assert len(mod.functions) == 1, \
        "backedge-crossing split must be declined, but a fragment was created"
    assert not _orphan_scan(loopy), "kept half must not lose branch targets"


def test_clean_split_still_happens():
    mod = IrModule("m")
    clean = _make_cleanly_splittable_func()
    mod.functions.append(clean)
    frags = embed_fragmentation_watermark(mod, [1], seed=0)
    assert frags, "a self-contained tail must still split -- watermarking active"
    for f in mod.functions:
        assert not _orphan_scan(f), f"{f.name} has dangling branch targets"


def test_real_world_geometry_loop_function():
    """The actual lane victim shape: a loop-shaped multi-block function where
    the body branches around the midpoint in both directions."""
    func = IrFunction("loopish", IrType.i32())
    blocks = []
    for i in range(10):
        blocks.append(func.new_block(label=f"bb{i}"))
    cond = blocks[0].alloca(IrType.i32())
    # linear-ish flow with a ret at exactly bb4 (last kept for split at 5)
    blocks[0].set_terminator("br", operands=[cond.result, "bb1", "bb7"])  # fwd-cross
    blocks[1].set_terminator("jmp", operands=["bb2"])
    blocks[2].set_terminator("jmp", operands=["bb3"])
    blocks[3].set_terminator("jmp", operands=["bb4"])
    blocks[4].set_terminator("ret", operands=[IrType.i32(), cond.result])
    blocks[5].set_terminator("jmp", operands=["bb6"])
    blocks[6].set_terminator("jmp", operands=["bb7"])
    blocks[7].set_terminator("br", operands=[cond.result, "bb1", "bb8"])  # backedge
    blocks[8].set_terminator("jmp", operands=["bb9"])
    blocks[9].set_terminator("ret", operands=[IrType.i32(), cond.result])
    mod = IrModule("m")
    mod.functions.append(func)
    embed_fragmentation_watermark(mod, [1], seed=0)
    assert len(mod.functions) == 1, "loop geometry split must be declined"
    assert not _orphan_scan(func)
