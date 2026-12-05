"""LA-029 regression pins: basic-block merging must rewrite phi incoming
labels in successor blocks — stale labels are malformed SSA."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _build():
    from irgen.compile import IrModule, IrFunction, IrType, IrValue
    i32 = IrType.int(32) if hasattr(IrType, 'int') else IrType.void()
    mod = IrModule("t")
    f = IrFunction("f", IrType.void())
    mod.functions.append(f)
    entry = f.new_block("entry")
    mid = f.new_block("mid")
    ex = f.new_block("exit")
    entry.set_terminator('jmp', operands=["mid"])
    mid.set_terminator('jmp', operands=["exit"])
    v = IrValue(i32, "v1")
    ex.phi(i32, [(v, "mid")])
    ex.set_terminator('ret')
    return mod


def test_merge_rewrites_phi_incoming_labels():
    from irgen.optimize import _basic_block_merging
    out = _basic_block_merging(_build())
    exit_block = [b for b in out.functions[0].blocks if b.label == "exit"][0]
    phis = [i for i in exit_block.instructions if i.opcode == 'phi']
    assert phis, "phi must survive the merge"
    labels = [p[1] for p in phis[0].operands]
    assert "mid" not in labels, "stale predecessor label survived"
    assert "entry" in labels, "rewritten label must name the merged block"


def test_merge_still_happens():
    """Feature preservation: the optimization itself must not be lost."""
    from irgen.optimize import _basic_block_merging
    out = _basic_block_merging(_build())
    labels = [b.label for b in out.functions[0].blocks]
    assert labels == ["entry", "exit"]


def test_phi_in_merged_block_declines_merge():
    """A phi inside the absorbed block would self-reference after merging;
    the optimization must conservatively decline rather than emit
    malformed SSA."""
    from irgen.compile import IrType, IrValue
    from irgen.optimize import _basic_block_merging
    mod = _build()
    f = mod.functions[0]
    mid = [b for b in f.blocks if b.label == "mid"][0]
    i32 = IrType.int(32) if hasattr(IrType, 'int') else IrType.void()
    v = IrValue(i32, "vx")
    # insert a phi into mid BEFORE its terminator — mid is single-pred,
    # so this is degenerate but legal SSA
    mid.instructions.insert(0, mid.phi(i32, [(v, "entry")]))
    out = _basic_block_merging(mod)
    labels = [b.label for b in out.functions[0].blocks]
    assert "mid" in labels, "merge must decline when the absorbed block has phis"
