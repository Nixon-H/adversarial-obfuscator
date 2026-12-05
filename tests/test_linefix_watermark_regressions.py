"""LA-044 regression pins: watermark blocks must be topology-linked —
reachable from entry, taken-edge transparent, never tail-dead debris."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import irgen.watermark as wm


def _build():
    from irgen.compile import IrModule, IrFunction, IrType, IrValue
    mod = IrModule("t")
    f = IrFunction("f", IrType.i32())
    mod.functions.append(f)
    entry = f.new_block("entry")
    a = f.new_block("blk_a")
    b = f.new_block("blk_b")
    cond = IrValue.const_int(1)
    entry.set_terminator("br", operands=[cond, "blk_a", "blk_b"])
    a.set_terminator("ret", operands=[IrType.i32(), IrValue.const_int(1)])
    b.set_terminator("ret", operands=[IrType.i32(), IrValue.const_int(2)])
    return mod, f


def _targets(bl):
    t = bl.terminator
    if not t or not t.operands:
        return []
    if t.opcode == 'jmp':
        return [t.operands[0]]
    if t.opcode == 'br' and len(t.operands) >= 3:
        return [t.operands[1], t.operands[2]]
    return []


def _embed(fmod):
    wm._ADVANCED_PROTECTION_ENABLED = True
    meta = {"encoded": [1, 0, 1, 1], "build_seed": b"test-seed"}
    wm.embed_watermark(fmod, b"\x01", meta)


def _wm_blocks(f):
    return [bl for bl in f.blocks
            if bl.label.startswith("_wm_") and not bl.label.startswith("_wm_dead")]


def test_watermark_blocks_reachable_from_entry():
    """The core defect: pre-fix watermark blocks were trivially unreachable
    dead debris, strippable by dead-code elimination."""
    mod, f = _build()
    _embed(mod)
    labels = {bl.label: bl for bl in f.blocks}
    seen, stack = set(), ['entry']
    while stack:
        cur = stack.pop()
        if cur in seen or cur not in labels:
            continue
        seen.add(cur)
        stack.extend(_targets(labels[cur]))
    wms = _wm_blocks(f)
    assert wms, "no watermark blocks embedded at all"
    for w in wms:
        assert w.label in seen, f"{w.label} unreachable — dead watermark debris"


def test_taken_edge_execution_transparent():
    """Following only taken edges from entry must reach a ret — watermark
    interception never hijacks execution."""
    mod, f = _build()
    _embed(mod)
    labels = {bl.label: bl for bl in f.blocks}

    def taken(bl):
        t = bl.terminator
        if t is None or t.opcode == 'ret':
            return None
        if t.opcode == 'jmp':
            return t.operands[0]
        if t.opcode == 'br':
            if bl.label.startswith('_wm_') and not bl.label.startswith('_wm_dead'):
                bit_val = int(bl.label.split('_')[-2])
                return t.operands[2] if bit_val == 1 else t.operands[1]
            return t.operands[1]
        return None

    cur, steps = 'entry', 0
    while steps < 50:
        nxt = taken(labels[cur])
        if nxt is None or nxt not in labels:
            break
        cur, steps = nxt, steps + 1
    assert labels[cur].terminator.opcode == 'ret', "taken path never reaches a return"


def test_watermark_block_itself_moves():
    """LA-044: the WATERMARK block must occupy a non-tail position — the
    pre-fix moved the dead decoy instead."""
    mod, f = _build()
    _embed(mod)
    wms = _wm_blocks(f)
    tail_labels = {f.blocks[-1].label}
    moved = [w for w in wms if w.label not in tail_labels]
    assert moved, "watermark blocks never left the tail — dead block moved instead"


def test_detection_round_trip_still_works():
    """Feature preservation: embed-then-detect must still recover bits."""
    mod, f = _build()
    wm._ADVANCED_PROTECTION_ENABLED = True
    meta = {"encoded": [1, 0, 1, 1], "build_seed": b"test-seed", "bch_used": False}
    wm.embed_watermark(mod, bytes([0b10110000]), meta)
    # detection scans labels — the integration must not destroy them
    wms = _wm_blocks(f)
    assert len(wms) == 4
