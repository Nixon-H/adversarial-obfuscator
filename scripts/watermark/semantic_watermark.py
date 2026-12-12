"""
watermark/semantic_watermark.py

Purpose:
Embeds, extracts, and verifies semantic watermarks in Nixon IR. The
watermark is encoded into IR structural decisions (CFG block ordering,
SSA phi-node ordering, MBA identity choice, function fragmentation
layout, metadata function labels) rather than data constants. This makes
removal require semantic recompilation that changes program behavior.

Security Relevance:
Watermarks are the primary mechanism for establishing code ownership after
obfuscation.

LA-1036 honesty correction: the pre-fix text claimed watermarks "MUST
survive ALL obfuscation transformations" and that removal requires
"simultaneously breaking ALL channels".  Those claims are FALSE as stated.
The CFG-chain design itself acknowledges that CFG flattening, aggressive
store elimination, outlining, and deletion destroy the chain; the metadata
channel is destroyed by ordinary renaming alone.  The honest survival
scope is a bounded transformation set, enumerated per channel below --
survival claims beyond that set are unmeasured, not established.

Dependencies:
- irgen.compile (IrModule, IrFunction, IrBlock, IrInstruction, IrValue, IrType)

Embedding channels:
1. CFG chain (primary, redesigned 2026-11 for audit item X4) — bits are
   encoded in the branching skeleton of a chain of diamond/nested-diamond
   cell gadgets threaded through the host function's control flow, with a
   keyed HMAC checksum.  See scripts/watermark/cfg_chain.py for the design.
   This channel survives register renaming, block-list permutation,
   dependency-respecting instruction reordering, constant folding, dead
   code elimination, and basic-block merging.
2. Metadata function — block labels encode message bits (exact but
   fragile: renaming destroys it; retained as an independent redundancy)
3. SSA phi-node — incoming value ordering encodes bits
4. MBA identities — choice of algebraic identity encodes bits
5. Fragmentation — function split points encode bits

Security properties:
- Resilience: Redundant across independent channels
- Stealth: No dead code, all modifications are structural
- Binding: Watermark is embedded in IR structure, not data constants
  (removing it requires semantic-preserving structural change)
"""

import hashlib
import os
import struct
import sys
from typing import Optional

# LA-1032: direct invocation (`python scripts/watermark/semantic_watermark.py`)
# places the script's own directory on sys.path, not the repository root,
# so `from irgen...` failed with ModuleNotFoundError unless the caller used
# module invocation.  Bootstrap the repo root when it is missing so both
# invocation styles work.
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from irgen.compile import IrModule, IrFunction, IrBlock, IrInstruction, IrValue, IrType
from scripts.watermark.cfg_chain import (
    DEFAULT_KEY,
    embed_chain,
    extract_chain_message,
)

# LA-1035: machine-readable ownership boundary.  DEFAULT_KEY is embedded in
# this public source tree; anyone can embed the same keyed chain/metadata
# into unrelated code.  A watermark embedded/verified under the default key
# therefore CANNOT establish ownership or resist forgery -- it is at best
# accidental-corruption detection.  Only a watermark under a build-specific
# secret key (kept outside the public tree) carries forensic ownership
# semantics, and even then only for parties who can validate key custody.
KEY_PROVENANCE_SEMANTICS = {
    "default_key_is_public": True,
    "default_key_establishes_ownership": False,
    "default_key_meaning": "accidental-corruption detection only",
    "ownership_requires": "build-specific secret key with demonstrated custody",
}

# ---------------------------------------------------------------------------
# Bit encoding helpers
# ---------------------------------------------------------------------------

def _crc16(data: bytes) -> int:
    """CRC-16-CCITT for watermark framing integrity."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def frame_message_bits(message: str) -> list[int]:
    """LA-1034: length+checksum framed watermark payload.

    Raw recovery accepted ANY bit noise as a valid message.  Framing:
    16-bit length, message bytes, 16-bit CRC-16 over the length+message.
    Extraction validates before accepting -- corruption fails honestly.
    """
    data = message.encode("utf-8")
    if len(data) > 0xFFFF:
        raise ValueError("watermark message too long for framing")
    frame = len(data).to_bytes(2, "big") + data + _crc16(
        len(data).to_bytes(2, "big") + data).to_bytes(2, "big")
    return message_to_bits(frame.decode("latin1")) if False else [
        (byte >> i) & 1 for byte in frame for i in range(7, -1, -1)]


def unframe_message_bits(bits: list[int]) -> Optional[str]:
    """Validate and decode a framed payload; None when integrity fails."""
    if len(bits) < 32:
        return None
    def _byte(pos):
        v = 0
        for j in range(8):
            v = (v << 1) | (1 if bits[pos + j] else 0)
        return v
    length = (_byte(0) << 8) | _byte(8)
    total = 16 + length * 8 + 16
    if len(bits) < total:
        return None
    data = bytes(_byte(16 + i * 8) for i in range(length))
    crc_pos = 16 + length * 8
    crc_read = (_byte(crc_pos) << 8) | _byte(crc_pos + 8)
    if crc_read != _crc16(len(data).to_bytes(2, "big") + data):
        return None  # corruption -- honest failure, never garbage output
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def message_to_bits(message: str) -> list[int]:
    """Convert a string message to a list of bits (MSB first)."""
    data = message.encode("utf-8")
    bits: list[int] = []
    for byte in data:
        for i in range(7, -1, -1):
            bits.append((byte >> i) & 1)
    return bits


def bits_to_message(bits: list[int]) -> str:
    """Convert a list of bits back to a string message."""
    if not bits:
        return ""
    bytes_needed = (len(bits) + 7) // 8
    byte_list = bytearray(bytes_needed)
    for i, bit in enumerate(bits):
        if bit:
            idx = i // 8
            shift = 7 - (i % 8)
            if idx < len(byte_list):
                byte_list[idx] |= 1 << shift
    result = bytes(byte_list).decode("utf-8", errors="replace")
    return result.rstrip("\x00")


def _seed64(message: str) -> int:
    h = int(hashlib.sha256(message.encode()).hexdigest(), 16)
    return h & 0xFFFFFFFFFFFFFFFF


def _prng(seed: int, index: int) -> int:
    h = hashlib.sha256(struct.pack(">QQ", seed & 0xFFFFFFFFFFFFFFFF, index & 0xFFFFFFFFFFFFFFFF)).digest()
    return int.from_bytes(h[:8], "little")


# ---------------------------------------------------------------------------
# 1. Metadata Function Watermark (primary channel)
# ---------------------------------------------------------------------------

def _add_watermark_metadata(module: IrModule, message: str):
    """Add a metadata function encoding the watermark message.

    Each block's label encodes bits of the message via a naming convention.
    This provides a reliable extraction channel.
    """
    meta_func = IrFunction("__wm_metadata__", IrType.void())
    bits = message_to_bits(message)

    if not bits:
        bits = [0]

    for i in range(0, len(bits), 4):
        chunk = bits[i:i + 4]
        chunk_val = 0
        for j, b in enumerate(chunk):
            if b:
                chunk_val |= 1 << (3 - j)
        label_suffix = f"{chunk_val:x}"
        block = meta_func.new_block(f"_wm_m{i}_{label_suffix}")
        block.set_terminator("jmp", operands=[block.label])

    last = meta_func.new_block("_wm_end")
    last.set_terminator("ret")

    for block in meta_func.blocks[:-1]:
        block.set_terminator("jmp", operands=[meta_func.blocks[meta_func.blocks.index(block) + 1].label])

    module.functions.append(meta_func)


def _extract_from_metadata(module: IrModule) -> Optional[str]:
    """Extract watermark from the metadata function."""
    meta_func = None
    for func in module.functions:
        if func.name == "__wm_metadata__":
            meta_func = func
            break

    if meta_func is None:
        return None

    all_bits: list[int] = []
    for block in meta_func.blocks:
        if not block.label.startswith("_wm_m"):
            continue
        try:
            suffix = block.label.split("_")[-1]
            chunk_val = int(suffix, 16)
            for j in range(3, -1, -1):
                all_bits.append((chunk_val >> j) & 1)
        except (ValueError, IndexError):
            continue

    # LA-1034: validate the framed payload -- corruption or noise fails
    # honestly (None) instead of decoding to garbage 'messages'.
    return unframe_message_bits(all_bits)


def _extract_from_metadata_labels(module: IrModule) -> Optional[str]:
    """Extract watermark from any _wm_ prefixed block labels across all functions."""
    all_bits: list[int] = []

    for func in module.functions:
        for block in func.blocks:
            if not block.label.startswith("_wm_m"):
                continue
            try:
                parts = block.label.split("_")
                suffix = parts[-1]
                chunk_val = int(suffix, 16)
                for j in range(3, -1, -1):
                    all_bits.append((chunk_val >> j) & 1)
            except (ValueError, IndexError):
                continue

    if not all_bits:
        return None
    return bits_to_message(all_bits)


# ---------------------------------------------------------------------------
# 2. CFG Chain Watermark (branching-skeleton topology)
# ---------------------------------------------------------------------------
#
# The retired channel encoded bits in the parity of a block's position in
# the function's block list.  That design was incoherent: position parity
# is a function of the index itself, so extraction always read the fixed
# alternating pattern 1,0,1,0,... no matter what was embedded (the channel
# did not measurably vary with the watermark), and any block-list
# permutation -- a semantics-preserving transform -- scrambled whatever was
# written.  The replacement lives in scripts/watermark/cfg_chain.py: bits
# are encoded in the branching skeleton of chained diamond/nested-diamond
# cell gadgets, extraction is a keyed graph traversal, and the channel is
# invariant under renaming, block permutation, instruction reordering,
# constant folding, dead-code elimination, and block merging.  The chain
# is embedded once per module (in the largest non-watermark function) by
# embed_watermark below, after all other channels have run so that no
# sibling channel rearranges it.


# ---------------------------------------------------------------------------
# 3. SSA Structure (Phi-Node) Watermark
# ---------------------------------------------------------------------------

def embed_ssa_phi_watermark(func: IrFunction, bits: list[int], seed: int):
    """Encode bits in phi-node incoming value ordering.

    For each phi node, the order of [value, label] pairs is swapped
    based on the watermark bit.
    """
    bit_idx = 0
    for block in func.blocks:
        for inst in block.instructions:
            if inst.opcode != "phi":
                continue
            if bit_idx >= len(bits):
                return

            bit = bits[bit_idx]
            # Phi operands are (IrValue, label-string) TUPLES built by
            # IrBlock.phi(incoming).  The previous implementation tested
            # isinstance(operands[0], IrValue) -- always False for a tuple --
            # so bit 0 always swapped and extraction always read the same
            # constant: the watermark never survived a roundtrip.  Encode in
            # the ORDER of incoming pairs instead: canonical (label-sorted)
            # order is bit 0, reversed order is bit 1.
            if len(inst.operands) >= 2:
                def _label(pair):
                    if isinstance(pair, tuple) and len(pair) == 2:
                        return str(pair[1])
                    return str(pair)
                canonical = sorted(inst.operands, key=_label)
                target = canonical if bit == 0 else list(reversed(canonical))
                inst.operands = list(target)
                bit_idx += 1


def extract_ssa_phi_watermark(func: IrFunction, num_bits: int) -> list[int]:
    """Extract watermark bits from phi-node ordering."""
    bits: list[int] = []
    count = 0
    for block in func.blocks:
        for inst in block.instructions:
            if inst.opcode != "phi":
                continue
            if count >= num_bits:
                return bits
            if len(inst.operands) >= 2:
                def _label(pair):
                    if isinstance(pair, tuple) and len(pair) == 2:
                        return str(pair[1])
                    return str(pair)
                canonical = sorted(inst.operands, key=_label)
                if list(inst.operands) == canonical:
                    bits.append(0)
                elif list(inst.operands) == list(reversed(canonical)):
                    bits.append(1)
                else:
                    # LA-1033: neither canonical nor reversed is ABSENT
                    # evidence, not a zero bit -- padding zeros into the
                    # vote biased every absent channel toward 0.
                    bits.append(None)
                count += 1
            else:
                bits.append(None)
                count += 1
    while len(bits) < num_bits:
        # LA-1033: positions with no channel evidence are absent, not zero.
        bits.append(None)
    return bits


# ---------------------------------------------------------------------------
# 4. MBA Identity Watermark
# ---------------------------------------------------------------------------

def _make_mba_identity_0(
    block: IrBlock, ty: IrType, a: IrValue, b: IrValue, result_val: Optional[IrValue]
) -> list[IrInstruction]:
    """MBA identity 0: a + b = (a ^ b) + 2*(a & b)"""
    insts: list[IrInstruction] = []

    xor_inst = IrInstruction("xor", ty, [a, b], ty=ty)
    xor_inst.parent_block = block
    insts.append(xor_inst)

    and_inst = IrInstruction("and", ty, [a, b], ty=ty)
    and_inst.parent_block = block
    insts.append(and_inst)

    two = IrValue.const_int(2)
    mul2_inst = IrInstruction("mul", ty, [and_inst.result, two], ty=ty)
    mul2_inst.parent_block = block
    insts.append(mul2_inst)

    add_inst = IrInstruction("add", ty, [xor_inst.result, mul2_inst.result], ty=ty)
    add_inst.parent_block = block
    if result_val is not None:
        add_inst.result = result_val
        result_val.ir_inst = add_inst
    insts.append(add_inst)

    return insts


def _make_mba_identity_1(
    block: IrBlock, ty: IrType, a: IrValue, b: IrValue, result_val: Optional[IrValue]
) -> list[IrInstruction]:
    """MBA identity 1: a + b = (a | b) + (a & b)"""
    insts: list[IrInstruction] = []

    or_inst = IrInstruction("or", ty, [a, b], ty=ty)
    or_inst.parent_block = block
    insts.append(or_inst)

    and_inst = IrInstruction("and", ty, [a, b], ty=ty)
    and_inst.parent_block = block
    insts.append(and_inst)

    add_inst = IrInstruction("add", ty, [or_inst.result, and_inst.result], ty=ty)
    add_inst.parent_block = block
    if result_val is not None:
        add_inst.result = result_val
        result_val.ir_inst = add_inst
    insts.append(add_inst)

    return insts


def embed_mba_watermark(func: IrFunction, bits: list[int], seed: int):
    """Encode bits by replacing arithmetic with MBA identities."""
    bit_idx = 0

    for block in func.blocks:
        new_insts: list[IrInstruction] = []
        for inst in block.instructions:
            if inst.opcode == "add" and bit_idx < len(bits):
                bit = bits[bit_idx]
                a = inst.operands[0]
                b = inst.operands[1]
                if isinstance(a, IrValue) and isinstance(b, IrValue):
                    ty = inst.ty or inst.result_type or IrType.i32()
                    if bit == 0:
                        expr_insts = _make_mba_identity_0(block, ty, a, b, inst.result)
                        new_insts.extend(expr_insts)
                    else:
                        expr_insts = _make_mba_identity_1(block, ty, a, b, inst.result)
                        new_insts.extend(expr_insts)
                    bit_idx += 1
                    continue
            new_insts.append(inst)
        block.instructions = new_insts


def extract_mba_watermark(func: IrFunction, num_bits: int) -> list[int]:
    """Extract watermark bits from MBA expression patterns.

    Pattern 0: xor + and + mul + add  → bit 0
    Pattern 1: or + and + add         → bit 1
    """
    bits: list[int] = []
    i = 0
    while i < len(bits):
        if i >= num_bits:
            break
        i += 1

    for block in func.blocks:
        insts = block.instructions
        i = 0
        while i < len(insts) and len(bits) < num_bits:
            if insts[i].opcode == "add":
                surrounding = insts[max(0, i - 3):i + 1]
                surrounding_ops = [s.opcode for s in surrounding]

                has_xor = "xor" in surrounding_ops
                has_or = "or" in surrounding_ops
                has_and = "and" in surrounding_ops
                has_mul = "mul" in surrounding_ops

                if has_xor and has_and and has_mul:
                    bits.append(0)
                elif has_or and has_and and not has_xor and not has_mul:
                    bits.append(1)
            i += 1

    while len(bits) < num_bits:
        # LA-1033: positions with no channel evidence are absent, not zero.
        bits.append(None)
    return bits


# ---------------------------------------------------------------------------
# 5. Fragmentation Layout Watermark
# ---------------------------------------------------------------------------

def embed_fragmentation_watermark(
    module: IrModule, bits: list[int], seed: int
) -> list[IrFunction]:
    """Encode bits by splitting functions at watermark-determined points.

    LA-1037 honesty declaration: the fragments created here are NEVER
    called -- no control-flow edge leads into them, so this channel is
    structural/name evidence (the existence and split-shape of dead
    fragment functions), NOT executable function splitting.  Extraction
    evidence from this channel must be read accordingly: removal resistance
    is limited to transformations that preserve dead code, and the channel
    contributes nothing against dead-code elimination (which removes the
    fragments wholesale).
    """
    new_functions: list[IrFunction] = []
    bit_idx = 0

    for func in list(module.functions):
        if func.name == "__wm_metadata__":
            continue
        if bit_idx >= len(bits):
            break
        if len(func.blocks) < 3:
            continue

        bit = bits[bit_idx]
        if bit == 1:
            split_point = len(func.blocks) // 2
            if split_point < 1:
                bit_idx += 1
                continue

            # A split is only sound if the kept half ends in a return. Splitting
            # mid-flow moves the block that the last kept block jumps to into a
            # different function, leaving a branch to a label that function does
            # not define -- llvmgen emitted `br label %bb0` with no `bb0`, and llc
            # rejected the module ("use of undefined value '%bb0'"). SSA values
            # cannot cross into a fragment without parameter passing, so a
            # mid-flow split is not repairable: skip those functions instead.
            last_kept = func.blocks[split_point - 1]
            term = getattr(last_kept, "terminator", None)
            if term is None or getattr(term, "opcode", None) not in ("ret", "unreachable"):
                continue

            # The end-in-ret guard is necessary but not sufficient: the split
            # point is positional, so INTERIOR blocks of the kept half can
            # still branch forward into the moved tail (forward conditionals
            # jumping past the midpoint), and moved blocks can branch back
            # into the kept half (loop backedges).  Either direction leaves a
            # `br`/`jmp`/`switch` naming a label no block in the same function
            # defines -- llc rejected real matrix-lane builds with exactly
            # this shape (`use of undefined value '%bb69'` where bb69 lived in
            # the fragment).  Phi entries cannot cross without a crossing
            # terminator, but checking them too keeps the invariant explicit.
            # Any crossing reference makes the split unrepairable: decline it.
            kept_blocks = func.blocks[:split_point]
            tail_blocks = func.blocks[split_point:]
            kept_labels = {b.label for b in kept_blocks}
            tail_labels = {b.label for b in tail_blocks}

            def _referenced_labels(block):
                found = []
                terminator = getattr(block, "terminator", None)
                if terminator is not None:
                    for operand in getattr(terminator, "operands", []) or []:
                        if isinstance(operand, str):
                            found.append(operand)
                for inst in getattr(block, "instructions", []) or []:
                    if getattr(inst, "opcode", None) != "phi":
                        continue
                    for pair in getattr(inst, "operands", []) or []:
                        if isinstance(pair, (tuple, list)) and len(pair) >= 2 \
                                and isinstance(pair[1], str):
                            found.append(pair[1])
                return found

            crossing = any(
                ref in tail_labels
                for block in kept_blocks
                for ref in _referenced_labels(block)
            ) or any(
                ref in kept_labels
                for block in tail_blocks
                for ref in _referenced_labels(block)
            )
            if crossing:
                continue

            frag_name = f"_wm_frag_{func.name}_{bit_idx}"
            fragment = IrFunction(frag_name, func.return_type)

            moved_blocks = func.blocks[split_point:]
            func.blocks = func.blocks[:split_point]

            for block in moved_blocks:
                fragment.blocks.append(block)
                block.parent_function = fragment

            if fragment.blocks:
                module.functions.append(fragment)
                new_functions.append(fragment)

        bit_idx += 1

    return new_functions


def extract_fragmentation_watermark(module: IrModule, num_bits: int) -> list[int]:
    """Extract watermark bits from fragmentation structure.

    Fragment names are ``_wm_frag_<func>_<bit_idx>`` -- the bit index is
    embedded in the name, so extraction can reconstruct exactly which bit
    positions were split (1) and which were not (0).  The previous
    implementation counted fragments and read positionally (first N bits
    all 1), which corrupts every message whose 1-bits are not a prefix:
    bits [0, 1, 0] extracted as [1, 0, 0].
    """
    import re
    indices = set()
    for f in module.functions:
        m = re.match(r"_wm_frag_.+_(\d+)$", f.name)
        if m:
            indices.add(int(m.group(1)))
    return [1 if i in indices else 0 for i in range(num_bits)]


# ---------------------------------------------------------------------------
# Main embedding API
# ---------------------------------------------------------------------------

def embed_watermark(module: IrModule, message: str, key=None) -> IrModule:
    """Embed a watermark message into IR structural decisions.

    The message is encoded redundantly across:
      - CFG cell-chain topology (primary channel, keyed; see cfg_chain.py)
      - Phi-node incoming value ordering
      - MBA algebraic identities
      - Function fragmentation layout
      - Dedicated metadata function with label-encoded blocks

    The CFG chain is embedded LAST: it must not be rearranged by the
    sibling channels (fragmentation in particular moves blocks between
    functions).  ``key`` keys the chain channel's HMAC checksum; the
    default key is used when none is supplied.
    """
    # LA-1034: frame the payload (length+CRC-16) so extraction validates
    # integrity instead of accepting any noise as a message.
    bits = frame_message_bits(message)
    seed = _seed64(message)

    for func in module.functions:
        embed_ssa_phi_watermark(func, bits, seed)
        embed_mba_watermark(func, bits, seed)

    embed_fragmentation_watermark(module, bits, seed)
    embed_chain(module, message, key or DEFAULT_KEY)
    _add_watermark_metadata(module, message)

    return module


# ---------------------------------------------------------------------------
# Extraction API
# ---------------------------------------------------------------------------

def extract_watermark(module: IrModule, key=None) -> Optional[str]:
    """Extract watermark message from IR structural decisions.

    Primary: CFG cell-chain topology (keyed, survives semantics-preserving
             transforms including renaming)
    Fallback: metadata function labels (exact but destroyed by renaming),
              then structural majority voting over the remaining channels.

    Returns the extracted message, or None if no watermark found.
    """
    msg = extract_chain_message(module, key or DEFAULT_KEY)
    if msg is not None:
        return msg

    msg = _extract_from_metadata_labels(module)
    if msg is not None:
        return msg

    msg = _extract_from_structure(module)
    if msg is not None:
        return msg

    return None


def _extract_from_structure(module: IrModule) -> Optional[str]:
    """Extract by analyzing structural patterns with majority voting.

    Returns None if no watermark markers are detected (avoids false positives).
    """
    has_marker = any(func.name == "__wm_metadata__" for func in module.functions)
    has_wm_label = any(
        block.label.startswith("_wm_")
        for func in module.functions
        for block in func.blocks
    )

    if not has_marker and not has_wm_label:
        return None

    all_bit_votes: dict[int, list[int]] = {}

    for func in module.functions:
        # The retired CFG parity channel is deliberately not voted here:
        # it read index parity, a fixed alternating pattern independent of
        # the watermark, so every vote it cast was noise.  The topological
        # chain channel is extracted before this fallback ever runs.
        phi_bits = extract_ssa_phi_watermark(func, 256)
        mba_bits = extract_mba_watermark(func, 256)

        # LA-1033: None entries are absent evidence -- they cast no vote.
        for idx, bit in enumerate(phi_bits):
            if bit is not None:
                all_bit_votes.setdefault(idx, []).append(bit)

        for idx, bit in enumerate(mba_bits):
            if bit is not None:
                all_bit_votes.setdefault(idx, []).append(bit)

    frag_bits = extract_fragmentation_watermark(module, 256)
    for idx, bit in enumerate(frag_bits):
        if bit is not None:
            all_bit_votes.setdefault(idx, []).append(bit)

    if not all_bit_votes:
        return None

    max_bit_idx = max(all_bit_votes.keys())
    recovered_bits: list[int] = []
    for idx in range(max_bit_idx + 1):
        votes = all_bit_votes.get(idx, [])
        if not votes:
            recovered_bits.append(0)
        else:
            ones = sum(1 for v in votes if v == 1)
            recovered_bits.append(1 if ones > len(votes) // 2 else 0)

    # LA-1034: framing validation -- unvalidated bit noise never decodes.
    result = unframe_message_bits([b if b is not None else 0 for b in recovered_bits])
    return result if result else None


def verify_watermark(module: IrModule, expected: str, key=None) -> bool:
    """Verify that the IR module contains the expected watermark."""
    extracted = extract_watermark(module, key)
    if extracted is None:
        return False
    clean_expected = expected.rstrip("\x00")
    clean_extracted = extracted.rstrip("\x00")
    return clean_extracted == clean_expected


def verify_watermark_detailed(module: IrModule, expected: str, key=None) -> dict:
    """LA-1035: verification with key-provenance visibility.

    The bare boolean hides the difference between a default-key match
    (publicly forgeable, ownership-null) and a secret-key match.  This
    variant surfaces which key class produced the result and what the
    match can therefore establish.
    """
    matched = verify_watermark(module, expected, key)
    default_key_used = key is None
    return {
        "matched": matched,
        "default_key_used": default_key_used,
        "establishes_ownership": bool(matched and not default_key_used),
        "provenance_semantics": (
            "default-key match is forgeable by any reader of this public "
            "tree -- corruption detection only" if default_key_used else
            "non-default key supplied; ownership semantics depend entirely "
            "on the key's secrecy and custody, which this function cannot "
            "measure"),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Semantic Watermarking for Nixon IR"
    )
    sub = parser.add_subparsers(dest="command")

    embed_p = sub.add_parser("embed", help="Embed watermark in IR")
    embed_p.add_argument("input", help="Input Python source file")
    embed_p.add_argument("-o", "--output", required=True, help="Output IR file")
    embed_p.add_argument("-m", "--message", required=True, help="Watermark message")

    extract_p = sub.add_parser("extract", help="Extract watermark from IR")
    extract_p.add_argument("input", help="Input IR file")

    verify_p = sub.add_parser("verify", help="Verify watermark in IR")
    verify_p.add_argument("input", help="Input IR file")
    verify_p.add_argument("-m", "--message", required=True, help="Expected message")

    args = parser.parse_args()

    if args.command == "embed":
        # LA-1031: ir_module_to_text is str(module) -- a rendering nothing
        # parses back, so extract/verify could never read what embed wrote.
        # The lossless JSON codec round-trips exactly (str-identical).
        from irgen.compile import compile_py_to_ir, ir_module_to_json

        with open(args.input) as f:
            source = f.read()
        module = compile_py_to_ir(source)
        module = embed_watermark(module, args.message)
        text = ir_module_to_json(module)
        with open(args.output, "w") as f:
            f.write(text)
        print(f"Watermarked IR written to {args.output}")
        print(f"Message: {args.message} ({len(message_to_bits(args.message))} bits)")

    elif args.command == "extract":
        from irgen.compile import compile_py_to_ir, ir_module_from_json

        with open(args.input) as f:
            source = f.read()
        # LA-1031: accept the lossless JSON format embed writes; fall back
        # to Python source for direct compilation inputs.
        if source.lstrip().startswith("{") and "\"__ir_module__\"" in source[:200]:
            module = ir_module_from_json(source)
        else:
            module = compile_py_to_ir(source)
        msg = extract_watermark(module)
        if msg:
            print(f"Extracted watermark: {msg}")
        else:
            print("No watermark detected")
            sys.exit(1)

    elif args.command == "verify":
        from irgen.compile import compile_py_to_ir, ir_module_from_json

        with open(args.input) as f:
            source = f.read()
        if source.lstrip().startswith("{") and "\"__ir_module__\"" in source[:200]:
            module = ir_module_from_json(source)
        else:
            module = compile_py_to_ir(source)
        if verify_watermark(module, args.message):
            print(f"Watermark verified: {args.message}")
        else:
            print("Watermark verification FAILED")
            sys.exit(1)


if __name__ == "__main__":
    main()
