"""
watermark/cfg_chain.py

Purpose:
Topological CFG-chain watermark channel.  This is the redesign of the
semantic watermark's CFG channel (audit item X4): the retired channel
encoded bits in the parity of a block's position in the function's block
list, which is design-incoherent -- position parity is a function of the
index itself, so extraction always read the fixed alternating pattern
1,0,1,0,... regardless of the embedded message, and any block-list
permutation (a semantics-preserving transform) scrambled whatever was
actually written.

Design
------
Each watermark bit is encoded in the *branching skeleton* of a small CFG
gadget (a "cell") threaded into the host function's control flow:

    bit 0 cell ("diamond"):
        H br cond -> (A, B)          one branch point
        A jmp J ; B jmp J            two leaf arms, join in-degree 2

    bit 1 cell ("nested diamond"):
        H br cond -> (N, B)          two branch points
        N br cond2 -> (L1, L2)       one nested branch on one arm
        B jmp J ; L1 jmp J ; L2 jmp J   join in-degree 3

The join J of cell i *is* the header of cell i+1, so the cells form a
chain whose read order is determined purely by graph traversal -- never
by block-list order, names, or instruction positions.  The chain ends in
a final join that jumps back into the host continuation.

Why this survives semantics-preserving transforms
-------------------------------------------------
* Register renaming: extraction never looks at names.  Labels and value
  names carry zero bits.
* Block-list permutation (cfg_mutation): extraction walks successor
  edges, not the block list.  List order is irrelevant.
* Instruction reordering within dependency constraints: bits live in
  terminator target topology, not in intra-block instruction order.
* Constant folding: branch conditions are computed from values loaded
  from a chain-private alloca slot.  Loads are not literal constants,
  so the project's folder cannot fold the predicates, and the arms store
  their (dead) results back through the same slot, so eliminating an arm
  requires proving the slot itself dead -- beyond any pass in the tree.
* Dead-code elimination: the project DCE removes unused instructions but
  never blocks; every chain instruction feeds a store or a branch, so it
  is live under the project's use analysis.
* Basic-block merging: correct merging can only collapse X->Y when X is
  Y's sole predecessor and Y is X's sole successor.  Every chain header
  and nested branch ends in a conditional branch (never mergeable as a
  source) and every join has in-degree >= 2 (never mergeable as a
  target).  The branching skeleton is therefore invariant under *any*
  correct single-pred/single-succ chain compression, not just the
  project's own pass.

Keyed extraction and honesty
----------------------------
The bitstream is  [magic:8][length:8][payload:8L][checksum:32]  where the
checksum is the first 32 bits of HMAC-SHA256(key, magic||length||payload).
Extraction scans every block as a candidate chain start, walks the cell
chain structurally, and accepts the decode only when the keyed checksum
validates.  Non-watermarked input fails the magic/checksum with
probability overwhelming enough that extraction honestly reports absence
instead of hallucinating bits; extraction with the wrong key likewise
reports absence.

Runtime cost
------------
Each cell executes a load, one xor/add, one comparison and (on one arm)
one dead store: a handful of integer instructions once per invocation of
the host function.  No memory outside one stack slot, no calls.

Known limitations (honest)
--------------------------
* CFG flattening is fatal: it replaces the branching skeleton with a
  dispatcher/state machine, destroying the cell topology.  This channel
  does not claim to survive it.
* A transform that proves the chain-private alloca dead and removes the
  arms' stores, then jump-threads the empty arms away, collapses the
  diamonds.  No pass in this repository does that (the arms' stores are
  there precisely to raise the bar), but a sufficiently aggressive
  whole-program optimizer could.
* Function outlining/inlining that cuts across the chain, or deleting
  the host function entirely, removes the bits.  Redundancy against
  targeted removal is provided by the independent metadata channel in
  semantic_watermark.py, not by this channel.

Dependencies:
- irgen.compile (IrModule, IrFunction, IrBlock, IrInstruction, IrValue, IrType)
"""

from __future__ import annotations

import hashlib
import hmac
import random
import struct
from typing import Optional

from irgen.compile import IrModule, IrFunction, IrBlock, IrValue, IrType

# ---------------------------------------------------------------------------
# Bitstream format
# ---------------------------------------------------------------------------

MAGIC_BYTE = 0xC7
_CHECKSUM_BITS = 32
_FORMAT_TAG = b"nixon-cfgchain-v1"

#: Default key.  The watermark is a forensic ownership marker, not a
#: secret: the key exists so that extraction is keyed and validation is
#: unforgeable-by-accident, not to provide confidentiality.  Build pipelines
#: may pass a build-specific key.
DEFAULT_KEY = b"nixon-cfgchain-watermark-default-key"

_MAX_PAYLOAD_BYTES = 255
_MAX_CHAIN_CELLS = 8 + 8 + _MAX_PAYLOAD_BYTES * 8 + _CHECKSUM_BITS


def _coerce_key(key) -> bytes:
    if key is None:
        return DEFAULT_KEY
    if isinstance(key, bytes):
        return key
    if isinstance(key, (bytearray, memoryview)):
        return bytes(key)
    return str(key).encode()


def _bits_of_bytes(data: bytes) -> list[int]:
    bits: list[int] = []
    for byte in data:
        for i in range(7, -1, -1):
            bits.append((byte >> i) & 1)
    return bits


def _bytes_of_bits(bits: list[int]) -> bytes:
    out = bytearray((len(bits) + 7) // 8)
    for i, bit in enumerate(bits):
        if bit:
            out[i // 8] |= 1 << (7 - (i % 8))
    return bytes(out)


def _checksum_bits(key: bytes, length_byte: int, payload: bytes) -> list[int]:
    digest = hmac.new(
        key,
        _FORMAT_TAG + bytes([MAGIC_BYTE, length_byte]) + payload,
        hashlib.sha256,
    ).digest()
    return _bits_of_bytes(digest[: _CHECKSUM_BITS // 8])


def encode_bitstream(message: str, key=DEFAULT_KEY) -> list[int]:
    """Encode a message into the chain bitstream (magic/length/payload/HMAC)."""
    key = _coerce_key(key)
    payload = message.encode("utf-8")
    if len(payload) > _MAX_PAYLOAD_BYTES:
        raise ValueError(
            f"watermark message too long: {len(payload)} bytes "
            f"(max {_MAX_PAYLOAD_BYTES})"
        )
    bits: list[int] = []
    bits.extend(_bits_of_bytes(bytes([MAGIC_BYTE, len(payload)])))
    bits.extend(_bits_of_bytes(payload))
    bits.extend(_checksum_bits(key, len(payload), payload))
    return bits


def decode_bitstream(bits: list[int], key=DEFAULT_KEY) -> Optional[str]:
    """Decode and validate a chain bitstream.

    Returns the payload message only when the magic, length framing, and
    keyed HMAC checksum all validate; otherwise returns None.  Trailing
    bits beyond the framed length are ignored: the chain walker can read
    into host code past the end of the real chain without corrupting the
    framed payload.
    """
    key = _coerce_key(key)
    header = 8 + 8
    if len(bits) < header + _CHECKSUM_BITS:
        return None
    magic = _bytes_of_bits(bits[:8])[0]
    if magic != MAGIC_BYTE:
        return None
    length = _bytes_of_bits(bits[8:16])[0]
    if length > _MAX_PAYLOAD_BYTES:
        return None
    need = header + length * 8 + _CHECKSUM_BITS
    if len(bits) < need:
        return None
    payload = _bytes_of_bits(bits[header : header + length * 8])
    checksum = bits[header + length * 8 : need]
    if checksum != _checksum_bits(key, length, payload):
        return None
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        return None


# ---------------------------------------------------------------------------
# Embedding
# ---------------------------------------------------------------------------

def _cell_rng(key: bytes, func_name: str, index: int) -> random.Random:
    seed = hmac.new(
        key,
        b"cfgchain-cell" + struct.pack(">I", index) + func_name.encode(),
        hashlib.sha256,
    ).digest()
    return random.Random(seed)


class _ChainBuilder:
    """Builds the cell chain inside one host function."""

    def __init__(self, func: IrFunction, key: bytes):
        self.func = func
        self.key = key
        self.existing_labels = {b.label for b in func.blocks}
        self.counter = func.block_counter

    def fresh_label(self) -> str:
        while True:
            label = f"bb{self.counter}"
            self.counter += 1
            if label not in self.existing_labels:
                self.existing_labels.add(label)
                return label

    def new_block(self) -> IrBlock:
        return self.func.new_block(self.fresh_label())

    def commit_counter(self):
        self.func.block_counter = max(self.func.block_counter, self.counter)


def _fill_leaf_arm(block: IrBlock, join_label: str, rng: random.Random, slot) -> None:
    """Fill a leaf arm: dead arithmetic on the chain slot, stored back.

    The store is deliberate hardening: it makes the arm a memory-writing
    block, so removing or jump-threading the arm requires proving the
    chain-private slot dead -- not just noticing the arithmetic is unused.
    """
    loaded = block.load(IrType.i32(), slot.result)
    const = IrValue.const_int(rng.randint(1, 0xFFFF))
    if rng.random() < 0.5:
        mixed = block.xor(IrType.i32(), loaded.result, const)
    else:
        mixed = block.add(IrType.i32(), loaded.result, const)
    block.store(IrType.i32(), mixed.result, slot.result)
    block.set_terminator("jmp", operands=[join_label])


def _fill_branch(block: IrBlock, true_label: str, false_label: str,
                 rng: random.Random, slot) -> None:
    """Fill a branch block header/nested branch.

    The condition derives from a load of the chain slot: loads are not
    literal constants, so constant folding cannot collapse the predicate.
    The branch's truth value is irrelevant to program semantics because
    both arms perform only chain-private dead computation and reconverge.
    """
    loaded = block.load(IrType.i32(), slot.result)
    xconst = IrValue.const_int(rng.randint(1, 0xFFFF))
    mixed = block.xor(IrType.i32(), loaded.result, xconst)
    cconst = IrValue.const_int(rng.randint(1, 0xFFFF))
    cond = block.lt(IrType.i32(), mixed.result, cconst)
    block.set_terminator("br", operands=[cond.result, true_label, false_label])


def embed_chain_in_function(func: IrFunction, bits: list[int], key=DEFAULT_KEY) -> int:
    """Embed the bitstream as a cell chain at the front of ``func``.

    The chain is spliced ahead of the function's original entry block:
    a setup block becomes the new entry, the final join continues into
    the original entry.  Returns the number of chain blocks created, or
    0 when the function has no blocks to continue into.
    """
    key = _coerce_key(key)
    if not bits or not func.blocks:
        return 0

    # LA-1038: compile-feasibility guard.  Each bit costs roughly 3-5
    # blocks (header + diamond arms), so the format ceiling (255-byte
    # payload + checksum ~= 2088 bits) can explode a host function to
    # ~8000+ blocks -- quadratic LLVM compile times and severe runtime
    # overhead, on entirely valid input.  The guard bounds the per-function
    # chain bit count to a compile-feasible envelope; beyond it the embed
    # honestly refuses (raising) rather than silently producing an
    # uncompilable artifact.  384 bits ~= 1500 blocks is already heavy;
    # it is the declared feasible envelope, not a measured optimum.
    _MAX_FEASIBLE_CHAIN_BITS = 384
    if len(bits) > _MAX_FEASIBLE_CHAIN_BITS:
        raise ValueError(
            "chain watermark of %d bits exceeds the compile-feasible "
            "envelope (%d bits ~= 1500 blocks/function); split the payload "
            "across functions or shorten it -- embedding anyway would "
            "produce quadratic compile times on valid input"
            % (len(bits), _MAX_FEASIBLE_CHAIN_BITS))

    # The continuation is the original first block: in LLVM-style lowering
    # execution starts at the first listed block regardless of what any
    # entry_block attribute says, so that is the block the chain must
    # eventually continue into.
    original_entry = func.blocks[0]

    builder = _ChainBuilder(func, key)
    setup = builder.new_block()
    headers = [builder.new_block() for _ in range(len(bits))]
    final_join = builder.new_block()

    rng_setup = _cell_rng(key, func.name, 10**9)
    slot = setup.alloca(IrType.i32())
    setup.store(IrType.i32(), IrValue.const_int(rng_setup.randint(1, 0xFFFF)), slot.result)
    setup.set_terminator("jmp", operands=[headers[0].label])

    created = 2 + len(headers)  # setup + final join + headers; arms added below

    for index, bit in enumerate(bits):
        join = headers[index + 1] if index + 1 < len(bits) else final_join
        rng = _cell_rng(key, func.name, index)
        header = headers[index]

        if bit == 0:
            arm_a = builder.new_block()
            arm_b = builder.new_block()
            _fill_leaf_arm(arm_a, join.label, rng, slot)
            _fill_leaf_arm(arm_b, join.label, rng, slot)
            true_target, false_target = arm_a.label, arm_b.label
            created += 2
        else:
            nested = builder.new_block()
            leaf_b = builder.new_block()
            leaf_1 = builder.new_block()
            leaf_2 = builder.new_block()
            _fill_branch(nested, leaf_1.label, leaf_2.label, rng, slot)
            _fill_leaf_arm(leaf_b, join.label, rng, slot)
            _fill_leaf_arm(leaf_1, join.label, rng, slot)
            _fill_leaf_arm(leaf_2, join.label, rng, slot)
            # Which arm carries the nested branch is a keyed coin flip.
            # Extraction is symmetric (it counts branches), so this only
            # affects stealth, never decodability.
            if rng.random() < 0.5:
                true_target, false_target = nested.label, leaf_b.label
            else:
                true_target, false_target = leaf_b.label, nested.label
            created += 4

        _fill_branch(header, true_target, false_target, rng, slot)

    final_join.set_terminator("jmp", operands=[original_entry.label])
    builder.commit_counter()

    # The setup block becomes the function entry: in LLVM-style lowering the
    # first listed block is the entry block.  All other chain blocks stay
    # appended; list order carries no watermark bits.
    func.blocks.remove(setup)
    func.blocks.insert(0, setup)
    func.entry_block = setup
    return created


def _pick_host_function(module: IrModule) -> Optional[IrFunction]:
    """Pick the largest non-watermark function as the chain host."""
    candidates = [
        f for f in module.functions
        if f.blocks
        and not f.name.startswith("_wm")
        and not f.name.startswith("__wm")
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda f: len(f.blocks))


def embed_chain(module: IrModule, message: str, key=DEFAULT_KEY) -> dict:
    """Embed a message into the module as a topological CFG chain.

    Returns a stats dict.  ``embedded`` is False when the module has no
    suitable host function (e.g. an empty module) -- an honest no-op,
    not a silent failure: callers can inspect the stats.
    """
    key = _coerce_key(key)
    bits = encode_bitstream(message, key)
    host = _pick_host_function(module)
    stats = {
        "embedded": False,
        "bits": len(bits),
        "host_function": None,
        "blocks_created": 0,
    }
    if host is None:
        return stats
    created = embed_chain_in_function(host, bits, key)
    stats.update(
        embedded=created > 0,
        host_function=host.name,
        blocks_created=created,
    )
    return stats


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

def _terminator_targets(block: IrBlock) -> list:
    """Successor labels of a block's terminator (strings, may repeat)."""
    term = block.terminator
    if term is None:
        return []
    if term.opcode == "jmp" and term.operands:
        return [term.operands[0]]
    if term.opcode == "br" and len(term.operands) >= 3:
        return [term.operands[1], term.operands[2]]
    return []


def _is_branch_block(block: IrBlock) -> bool:
    term = block.terminator
    return (
        term is not None
        and term.opcode == "br"
        and len(term.operands) >= 3
        and isinstance(term.operands[1], str)
        and isinstance(term.operands[2], str)
    )


def _bfs_forward(labels: dict, start: str, blocked: set, max_depth: int) -> dict:
    """Breadth-first distances from ``start`` without passing ``blocked``.

    Only blocks present in ``labels`` are traversed: an edge leaving the
    function terminates the search along that path.
    """
    if start in blocked or start not in labels:
        return {}
    dist = {start: 0}
    frontier = [start]
    while frontier:
        nxt = []
        for label in frontier:
            d = dist[label]
            if d >= max_depth:
                continue
            for succ in _terminator_targets(labels[label]):
                if succ in blocked or succ in dist or succ not in labels:
                    continue
                dist[succ] = d + 1
                nxt.append(succ)
        frontier = nxt
    return dist


def analyze_cell(labels: dict, header_label: str) -> Optional[tuple[int, str]]:
    """Analyze one watermark cell starting at ``header_label``.

    Returns ``(bit, join_label)`` when the block is the header of a
    well-formed cell, else None.  The features used are purely structural
    and invariant under renaming, reordering, folding, and block merging:

      bit 0: no interior branch blocks, exactly two interior predecessors
             of the join (the two leaf arms)
      bit 1: exactly one interior branch block (the nested diamond) and
             exactly three interior predecessors of the join
    """
    header = labels.get(header_label)
    if header is None or not _is_branch_block(header):
        return None
    term = header.terminator
    t1, t2 = term.operands[1], term.operands[2]
    if t1 == t2 or t1 == header_label or t2 == header_label:
        return None
    if t1 not in labels or t2 not in labels:
        return None

    blocked = {header_label}
    reach1 = _bfs_forward(labels, t1, blocked, max_depth=6)
    reach2 = _bfs_forward(labels, t2, blocked, max_depth=6)
    common = set(reach1) & set(reach2)
    if not common:
        return None

    # The join is the nearest common successor: minimize the worst-side
    # distance, then the total distance.  Ambiguity means this is not one
    # of our cells.
    best_key = None
    best = None
    ambiguous = False
    for cand in common:
        d1, d2 = reach1[cand], reach2[cand]
        cost = (max(d1, d2), d1 + d2)
        if best_key is None or cost < best_key:
            best_key = cost
            best = cand
            ambiguous = False
        elif cost == best_key and cand != best:
            ambiguous = True
    if ambiguous or best is None:
        return None
    join = best

    # Interior: blocks reachable from either arm (without passing through
    # the header) that can themselves reach the join.
    interior: set[str] = set()
    for node in set(reach1) | set(reach2):
        if node in (join, header_label):
            continue
        if join in _bfs_forward(labels, node, blocked, max_depth=5):
            interior.add(node)

    if not 2 <= len(interior) <= 4:
        return None

    branch_count = 0
    join_preds = 0
    for node in interior:
        blk = labels[node]
        succ = _terminator_targets(blk)
        if join in succ:
            join_preds += 1
        if _is_branch_block(blk) and blk.terminator.operands[1] != blk.terminator.operands[2]:
            branch_count += 1
            # A nested branch's targets must stay inside the cell.
            if not all(s in interior for s in succ):
                return None
        else:
            # A leaf arm must jump straight to the join and nowhere else.
            if succ != [join]:
                return None

    if branch_count == 0 and join_preds == 2 and len(interior) == 2:
        return (0, join)
    if branch_count == 1 and join_preds == 3 and len(interior) == 4:
        return (1, join)
    return None


def walk_chain(labels: dict, start: str, max_cells: int = _MAX_CHAIN_CELLS) -> list[int]:
    """Walk the cell chain from ``start``, decoding one bit per cell.

    Stops at the first block that is not a well-formed cell header (the
    end-of-chain join is a plain jump, so real chains end cleanly there).
    """
    bits: list[int] = []
    current = start
    seen = {start}
    while len(bits) < max_cells:
        cell = analyze_cell(labels, current)
        if cell is None:
            break
        bit, join = cell
        bits.append(bit)
        if join in seen:
            break
        seen.add(join)
        current = join
    return bits


def extract_chain_bits(module: IrModule) -> list[tuple[str, str, list[int]]]:
    """Scan the module and decode every candidate chain.

    Returns a list of ``(function_name, start_label, bits)`` for candidates
    whose first 8 bits match the magic byte.  Most host-code diamonds die
    at the magic prefilter; the keyed checksum in decode_bitstream is the
    final honesty gate.

    Candidates are ordered by execution proximity to their function's
    entry: when several chains are embedded (e.g. a watermark embedded
    twice), the chain control flow reaches first -- the most recently
    embedded, since embedding splices ahead of the previous entry -- is
    decoded first.
    """
    candidates: list[tuple[str, str, list[int]]] = []
    magic_bits = _bits_of_bytes(bytes([MAGIC_BYTE]))
    for func in module.functions:
        labels = {b.label: b for b in func.blocks}
        if func.entry_block in labels.values():
            entry_label = func.entry_block.label
        elif func.blocks:
            entry_label = func.blocks[0].label
        else:
            continue
        proximity = _bfs_forward(labels, entry_label, set(), max_depth=10**6)

        func_candidates: list[tuple[int, int, str, list[int]]] = []
        for scan_index, block in enumerate(func.blocks):
            if not _is_branch_block(block):
                continue
            bits = walk_chain(labels, block.label)
            if len(bits) >= 8 and bits[:8] == magic_bits:
                dist = proximity.get(block.label, 10**9)
                func_candidates.append((dist, scan_index, block.label, bits))
        func_candidates.sort(key=lambda item: (item[0], item[1]))
        for _dist, _idx, label, bits in func_candidates:
            candidates.append((func.name, label, bits))
    return candidates


def extract_chain_message(module: IrModule, key=DEFAULT_KEY) -> Optional[str]:
    """Extract the watermark message from the module's CFG structure.

    Returns the message only when a structurally-decoded chain validates
    against the keyed checksum; otherwise returns None -- including for
    non-watermarked input and for the wrong key.
    """
    key = _coerce_key(key)
    for _func_name, _start, bits in extract_chain_bits(module):
        message = decode_bitstream(bits, key)
        if message is not None:
            return message
    return None


def verify_chain(module: IrModule, message: str, key=DEFAULT_KEY) -> bool:
    """Verify that ``module`` carries ``message`` in its CFG chain."""
    extracted = extract_chain_message(module, key)
    if extracted is None:
        return False
    return extracted.rstrip("\x00") == message.rstrip("\x00")
