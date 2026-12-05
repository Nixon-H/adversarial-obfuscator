"""LA-025 regression pins: inverse bytecode remapping must key operand widths
by the true logical opcode — a width-crossing permutation must round-trip."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# permutation crossing width classes: opcode 0 (width 0) <-> opcode 9 (width 1)
FMAP = {0: 9, 9: 0}
STREAM = bytearray([0, 9, 0xAA, 0])


def test_forward_inverse_round_trip():
    from irgen.mutation import remap_bytecode
    fwd = remap_bytecode(STREAM, FMAP)
    back = remap_bytecode(fwd, FMAP, reverse=True)
    assert list(back) == list(STREAM)


def test_inverse_walk_stays_on_boundaries():
    """Physical 9 (image of width-0 logical 0) must consume no operand;
    physical 0 (image of width-1 logical 9) must consume exactly one."""
    from irgen.mutation import remap_bytecode
    fwd = remap_bytecode(STREAM, FMAP)
    assert list(fwd) == [9, 0, 0xAA, 9]  # forward itself correct
    back = remap_bytecode(fwd, FMAP, reverse=True)
    # desynchronization would misplace 0xAA or truncate the stream
    assert list(back) == [0, 9, 0xAA, 0]


def test_identity_permutation_unaffected():
    from irgen.mutation import remap_bytecode
    identity = {i: i for i in range(36)}
    assert list(remap_bytecode(STREAM, identity)) == list(STREAM)
    assert list(remap_bytecode(STREAM, identity, reverse=True)) == list(STREAM)


def test_forward_direction_unchanged_contract():
    """Forward remapping semantics are unchanged — no regression for the
    production path."""
    from irgen.mutation import remap_bytecode
    # opcode 0 is width-0; a stream of width-0 opcodes remaps positionally
    fmap = {0: 9, 9: 0}
    stream = bytearray([0, 0])
    assert list(remap_bytecode(stream, fmap)) == [9, 9]
    # width-2 logical opcode keeps its operand bytes verbatim in forward
    stream2 = bytearray([1, 0xAA, 0xBB])
    assert list(remap_bytecode(stream2, {1: 2})) == [2, 0xAA, 0xBB]


def test_advance_emitted_after_compute_and_store():
    """LA-026: PC advance must follow all loads/computes/stores — anything
    consuming pre-advance PC state completes first."""
    from irgen.mutation import permute_handler
    ops = ["load r0", "compute add", "store r2", "advance pc"]
    for seed in (b"\x01" * 32, b"\x02" * 32, bytes(32)):
        out = permute_handler(ops, seed)
        pos = {op.split()[0]: i for i, op in enumerate(out)}
        assert pos["advance"] > pos["compute"]
        assert pos["advance"] > pos["store"]
        assert pos["advance"] > pos["load"]
        assert pos["load"] < pos["compute"]


def test_permutation_diversity_preserved():
    """Feature preservation: within-group order still varies by seed."""
    from irgen.mutation import permute_handler
    ops = ["load r0", "load r1", "load r2", "compute add", "store r2", "advance pc"]
    orders = set()
    for s in range(8):
        out = permute_handler(ops, bytes([s]) * 32)
        orders.add(tuple(out))
    assert len(orders) > 1
