"""
mutation.py

Purpose:
Opcode-level mutation and fusion (Advanced Protection). Provides seeded
permutation of opcode assignments, handler reordering for instruction
dispatch, and fusion/splitting of VM operations. Each build produces a
different opcode mapping and handler permutation.

Architectural Role:
Pre-build mutation pass for the Nixon VM bytecode. Changes the physical
opcode assignments and handler dispatch order so that the same logical
bytecode produces different instruction encoding in each build.

Security Relevance:
- Opcode mutation: each logical opcode maps to a different physical value
  per build, preventing opcode-based signatures.
- Handler permutation: instruction dispatch order within the VM handler
  loop is shuffled, making control-flow signatures non-portable.
- Fusion/splitting: adjacent VM operations can be fused into single
  compound operations or split into multiple steps, changing the
  instruction-level execution trace.

Threat model: Binary diffing, VM opcode recovery, signature detection.

Dependencies:
    - irgen.compile (IrModule)
    - vm.vm_isa (VMOpcode)
    - config/default.json (for the advanced-protection gate)
"""

from __future__ import annotations
import hashlib
import os
import struct



def _advanced_protection_enabled() -> bool:
    """Check if advanced protection is enabled in config.

    Delegates to shadow_config.advanced_protection_enabled(), the canonical
    resolution layer shared by every consumer package (union of the
    advanced_protection master switch; see
    shadow_config.DOCUMENTED_PRECEDENCE). Kept as a module-level
    wrapper: tests and needle tooling patch this name.
    """
    try:
        from shadow_config import advanced_protection_enabled as _canonical
    except ImportError:  # direct-script invocation without repo root on sys.path
        import sys as _sys
        _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if _root not in _sys.path:
            _sys.path.insert(0, _root)
        from shadow_config import advanced_protection_enabled as _canonical
    return _canonical()


_L1_OPCODES = [
    "NOP", "ADD", "SUB", "MUL", "DIV", "MOD",
    "AND", "OR", "XOR", "NOT", "SHL", "SHR",
    "LOAD", "STORE", "MOV", "LEA",
    "JMP", "JZ", "JNZ", "JG", "JL", "JGE", "JLE",
    "CALL", "RET", "PUSH", "POP", "ENTER", "LEAVE",
    "ENC_LOAD", "ENC_STORE", "ENC_ADD", "ENC_MUL",
    "FUSED_LOAD_ADD_STORE", "FUSED_CMP_JMP", "CMP",
]


def generate_opcode_map(seed: bytes, num_opcodes: int = 256) -> dict[int, int]:
    """
    Generate a seeded permutation of opcode assignments.

    Uses a SHA-256-based Fisher-Yates shuffle to deterministically
    permute the opcode space. Each logical opcode maps to a unique
    physical value.

    Args:
        seed: Build seed for deterministic permutation.
        num_opcodes: Size of the opcode space (default 256).

    Returns:
        Dict mapping logical opcode index -> physical opcode value.
    """
    if not _advanced_protection_enabled():
        raise RuntimeError("Advanced Protection (IR mutation) is disabled in config")

    rng_state = bytearray(hashlib.sha256(seed).digest())

    values = list(range(num_opcodes))
    for i in range(num_opcodes - 1, 0, -1):
        rng_state = bytearray(hashlib.sha256(bytes(rng_state)).digest())
        j = struct.unpack('<I', rng_state[:4])[0] % (i + 1)
        values[i], values[j] = values[j], values[i]

    logical_map = {}
    for idx, name in enumerate(_L1_OPCODES):
        if idx < num_opcodes:
            logical_map[idx] = values[idx]

    return logical_map


# Operand width per LOGICAL opcode (same table as vm/ephemeral_isa.py's
# _OPCODE_OPERAND_BYTES, keyed by logical opcode number). Duplicated here so
# irgen does not import the vm package.
_OPERAND_WIDTHS: dict[int, int] = {
    0: 0, 1: 2, 2: 2, 3: 2, 4: 2, 5: 2, 6: 2, 7: 2, 8: 2, 9: 1, 10: 2,
    11: 2, 12: 2, 13: 2, 14: 3, 15: 2, 16: 4, 17: 4, 18: 4, 19: 4, 20: 4,
    21: 4, 22: 4, 23: 4, 24: 0, 25: 1, 26: 1, 27: 2, 28: 0, 29: 3, 30: 3,
    31: 3, 32: 3, 33: 3, 34: 9, 35: 4,
}


def remap_bytecode(bytecode: bytearray, opcode_map: dict[int, int], *, reverse: bool = False) -> bytearray:
    """
    Remap bytecode opcodes using the given opcode map.

    Walks the stream at INSTRUCTION BOUNDARIES using each opcode's fixed
    operand width and copies operand bytes verbatim: the wire format has no
    operand type tags, so remapping operand bytes would corrupt them (the
    old byte-at-a-time loop did exactly that).

    ``opcode_map`` is always the forward logical-to-physical map.  With
    ``reverse=True`` it is inverted internally and operand widths are looked
    up from the RECOVERED logical opcode.

    Line audit LA-025: the pre-fix contract told callers to pass an inverse
    map to undo a remap, but the walking loop keyed operand widths with the
    INPUT byte against the logical-keyed width table — correct only in the
    forward direction.  An inverse walk indexed the table with PHYSICAL
    bytes, so any permutation crossing width classes desynchronized the
    stream and corrupted every following instruction boundary while
    appearing successful.  Direction is now explicit and widths are always
    keyed by the true logical opcode, mirroring vm/ephemeral_isa.py.
    """
    if len(bytecode) == 0:
        return bytearray(bytecode)

    if reverse:
        walk_map = {physical: logical for logical, physical in opcode_map.items()}
    else:
        walk_map = dict(opcode_map)

    remapped = bytearray()

    i = 0
    n = len(bytecode)
    while i < n:
        opcode_byte = bytecode[i]
        out_opcode = walk_map.get(opcode_byte, opcode_byte)
        remapped.append(out_opcode & 0xFF)
        # Width is a property of the LOGICAL opcode.  Forward walks read
        # logical bytes directly; reverse walks recover the logical opcode
        # from the inverse lookup.  Keying by the input byte in both cases
        # was the LA-025 desynchronization defect.
        logical = opcode_byte if not reverse else out_opcode
        width = _OPERAND_WIDTHS.get(logical, 0)
        remapped.extend(bytecode[i + 1:i + 1 + width])
        i += 1 + width

    return remapped


def permute_handler(
    handler_ops: list[str],
    seed: bytes,
) -> list[str]:
    """
    Permute the order of handler operations for VM dispatch.

    Groups operations into categories (loads, computes, stores,
    advance, movable) and shuffles each group independently before
    concatenating in a fixed order. This preserves the semantics
    (all loads before computes before stores) while changing the
    internal order within each group.
    """
    if not _advanced_protection_enabled():
        raise RuntimeError("Advanced Protection (IR mutation) is disabled in config")

    loads = [op for op in handler_ops if "load" in op.lower()]
    computes = [op for op in handler_ops if "compute" in op.lower()]
    stores = [op for op in handler_ops if "store" in op.lower() or "writeback" in op.lower()]
    advance = [op for op in handler_ops if "advance" in op.lower() or "pc" in op.lower()]
    movable = [op for op in handler_ops if op not in set(loads + computes + stores + advance)]

    rng_state = bytearray(hashlib.sha256(seed).digest())

    def shuffle(items):
        """Fisher-Yates shuffle using SHA-256 for randomness."""
        nonlocal rng_state
        items = list(items)
        for i in range(len(items) - 1, 0, -1):
            rng_state = bytearray(hashlib.sha256(bytes(rng_state)).digest())
            j = struct.unpack('<I', rng_state[:4])[0] % (i + 1)
            items[i], items[j] = items[j], items[i]
        return items

    shuffled_loads = shuffle(loads)
    shuffled_computes = shuffle(computes)
    shuffled_stores = shuffle(stores)
    shuffled_advance = shuffle(advance)
    shuffled_movable = shuffle(movable)

    # Line audit LA-026: the pre-fix emission order was
    # movable/loads/advance/computes/stores — the PC advance ran BEFORE the
    # handler's compute and writeback while the docstring claimed semantic
    # preservation.  Any compute consuming current-PC state (relative
    # jumps, position-dependent operands) then observed the advanced PC,
    # changing handler semantics across permutations that advertise
    # equivalence.  Advance is emitted dead last: every operation that can
    # depend on pre-advance state completes first.
    result = []
    for item in shuffled_movable:
        result.append(item)

    for item in shuffled_loads:
        result.append(item)

    for item in shuffled_computes:
        result.append(item)

    for item in shuffled_stores:
        result.append(item)

    for item in shuffled_advance:
        result.append(item)

    return result


def generate_handler_variants(
    handler_template: list[str],
    num_variants: int = 8,
    seed: bytes = None,
) -> list[list[str]]:
    """
    Generate multiple handler permutation variants.

    Each variant uses a different seed derived from the base seed
    and variant index.
    """
    if not _advanced_protection_enabled():
        raise RuntimeError("Advanced Protection (IR mutation) is disabled in config")

    if seed is None:
        seed = os.urandom(32)

    variants = []
    for i in range(num_variants):
        variant_seed = hashlib.sha256(seed + struct.pack('<I', i)).digest()
        variant = permute_handler(handler_template, variant_seed)
        variants.append(variant)

    return variants


def generate_fusion_plan(
    seed: bytes,
    available_opcodes: list[tuple[str, str]] | None = None,
) -> list[dict]:
    """
    Generate a plan for fusing and splitting VM operations.

    Selects a random subset of opcode pairs to fuse into compound
    operations, and randomly selects individual opcodes to split
    into multiple steps.

    Returns a list of dicts with 'type' ('fuse' or 'split') and
    relevant opcode information.
    """
    if not _advanced_protection_enabled():
        raise RuntimeError("Advanced Protection (IR mutation) is disabled in config")

    if available_opcodes is None:
        available_opcodes = [
            ("LOAD", "ADD"),
            ("LOAD", "STORE"),
            ("ADD", "STORE"),
            ("SUB", "STORE"),
            ("XOR", "ROT"),
            ("CMP", "JMP"),
            ("MUL", "ADD"),
        ]

    rng_state = bytearray(hashlib.sha256(seed).digest())

    def rand(max_val):
        """Deterministic random integer using SHA-256."""
        nonlocal rng_state
        rng_state = bytearray(hashlib.sha256(bytes(rng_state)).digest())
        return struct.unpack('<I', rng_state[:4])[0] % max_val

    plan = []

    shuffle_indices = list(range(len(available_opcodes)))
    for i in range(len(shuffle_indices) - 1, 0, -1):
        rng_state = bytearray(hashlib.sha256(bytes(rng_state)).digest())
        j = struct.unpack('<I', rng_state[:4])[0] % (i + 1)
        shuffle_indices[i], shuffle_indices[j] = shuffle_indices[j], shuffle_indices[i]

    num_fusions = min(rand(4) + 1, len(available_opcodes))
    for i in range(num_fusions):
        idx = shuffle_indices[i]
        ops = list(available_opcodes[idx])
        fused_name = "_".join(ops)
        plan.append({
            "type": "fuse",
            "ops": ops,
            "new_op": fused_name,
        })

    split_candidates = ["MUL", "DIV", "LOAD"]
    split_parts_map = {
        "MUL": ["SHL_ADD", "SHL_ADD", "SHL_ADD"],
        "DIV": ["SUB", "CMP", "JMP"],
        "LOAD": ["MOV", "LOAD"],
    }

    for op in split_candidates:
        if rand(3) == 0:
            parts = split_parts_map.get(op, [op])
            plan.append({
                "type": "split",
                "op": op,
                "parts": parts,
            })

    return plan


def apply_fusion_plan(
    bytecode: bytearray,
    fusion_plan: list[dict],
    opcode_map: dict,
) -> bytearray:
    """Apply wire-level fusion/splitting.

    The planner can describe candidate fusions, but no semantics-preserving
    wire transformer is implemented. Fail closed rather than returning the
    input unchanged and claiming the transform ran.
    """
    if not _advanced_protection_enabled():
        raise RuntimeError("Advanced Protection (IR mutation) is disabled in config")
    raise NotImplementedError(
        "wire-level fusion/splitting is not implemented; use opcode mutation")


def mutate_instruction_universe(
    bytecode: bytearray,
    seed: bytes,
    level: int = 3,
) -> tuple[bytearray, dict]:
    """
    Apply all mutation transformations at the specified level.

    Level 1: base opcode-map permutation.
    Level 2: alternate seeded opcode-map permutation plus handler-order metadata.
    Level 3: alternate seeded opcode-map permutation plus handler-order metadata.

    Wire-level fusion/splitting remains explicitly unsupported; it is not
    silently reported as applied. All implemented levels preserve instruction
    boundaries and operands.
    """
    if not _advanced_protection_enabled():
        raise RuntimeError("Advanced Protection (IR mutation) is disabled in config")
    if level not in (1, 2, 3):
        raise ValueError("mutation level must be 1, 2, or 3")

    metadata = {
        "level": level,
        "opcode_map": {},
        "handler_permutations": {},
        "fusion_plan": [],
    }

    # Each supported level uses a distinct deterministic permutation. This
    # makes levels 2 and 3 real bytecode mutations rather than metadata-only
    # no-ops, while preserving the operand-width contract.
    map_seed = seed if level == 1 else seed + b":level:%d" % level
    opcode_map = generate_opcode_map(map_seed)
    metadata["opcode_map"] = opcode_map
    metadata["unsupported_transforms"] = ["wire_fusion", "wire_splitting"]

    bytecode = remap_bytecode(bytecode, opcode_map)

    if level >= 2:
        from vm.vm_isa import VMOpcode
        handler_templates = {}
        for logical, name in VMOpcode.LOGICAL_NAMES.items():
            handler_templates[logical] = [
                f"load_{name.lower()}",
                f"compute_{name.lower()}",
                f"store_{name.lower()}",
                f"advance_pc_{name.lower()}",
            ]

        for opcode, template in handler_templates.items():
            variant_seed = hashlib.sha256(seed + struct.pack('<I', opcode)).digest()
            permutation = permute_handler(template, variant_seed)
            metadata["handler_permutations"][opcode] = permutation

    return bytecode, metadata


