"""
ssa_mutation.py

Purpose:
Build-time SSA variant generation for Runtime SSA Mutation (Item 83 of the
protection spec). Generates N semantically equivalent SSA variants per
function. Each variant uses different instruction orderings (for commutative
ops), different phi placement, and different temporary naming.

Architectural Role:
Pre-compilation diversity pass. Produces multiple SSA representations of
the same function that are structurally different but semantically identical.
One variant is selected per build.

Security Relevance:
SSA-level diversity makes it harder for an attacker to develop signatures
for specific functions across builds. Differences include:
- Commutative operand swapping (a+b vs b+a).
- Phi node placement at different positions.
- Instruction scheduling variation based on variant ID.

The PRNG uses a linear congruential generator (LCG):
  state_{n+1} = state_n * 6364136223846793005 + 1442695040888963407
This is the same LCG used by the PCG family.

Threat model: Cross-build signature matching, function identification
in binary diffing tools.
"""

import hashlib
import struct


def _prng_next(state):
    """Advance the LCG state and return the new state."""
    state = (state * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
    return state


def _fisher_yates(n, rng_state):
    """
    Fisher-Yates shuffle of indices [0..n-1] using the LCG PRNG.

    Returns (permutation, new_rng_state).
    """
    perm = list(range(n))
    for i in range(n - 1, 0, -1):
        j = (rng_state % (i + 1))
        rng_state = _prng_next(rng_state)
        perm[i], perm[j] = perm[j], perm[i]
    return perm, rng_state


_COMMUTATIVE_OPS = {"add", "mul", "and", "or", "xor", "eq", "ne"}

# Pure arithmetic opcodes with no side effects: safe reorder candidates.
_PURE_OPS = {"add", "sub", "mul", "and", "or", "xor"}


def _operand_names(inst):
    """Extract the value names an instruction reads."""
    names = set()
    for op in inst.get("operands", []):
        if isinstance(op, str):
            names.add(op)
        elif isinstance(op, dict) and "name" in op:
            names.add(op["name"])
        elif hasattr(op, "name") and op.name:
            names.add(op.name)
    return names


def _reorder_independent_windows(instructions, rng, variant_id):
    """Reorder instructions inside dependency-free windows.

    A window is a maximal run of pure arithmetic instructions.  Inside a
    window, an instruction is INDEPENDENT if no other window member defines
    what it reads and nothing else in the window reads what it defines.
    Independent instructions may appear in any order with identical
    semantics; dependent instructions pin their positions and act as
    barriers.  Before this repair the 'different instruction orderings'
    documented in the module docstring did not exist at all -- only operand
    swaps, and (before the RNG fix) often not even those.
    """
    result = []
    window = []

    def flush():
        nonlocal window, rng
        if len(window) < 2:
            result.extend(window)
            window = []
            return
        defs = [inst.get("result") or inst.get("result_name") for inst in window]
        uses = [_operand_names(inst) for inst in window]
        independent = []
        for idx, inst in enumerate(window):
            d = defs[idx]
            deps_inside = any(
                uses[idx] & {defs[j]} for j in range(len(window)) if j != idx and defs[j]
            )
            consumed_inside = d is not None and any(
                d in uses[j] for j in range(len(window)) if j != idx
            )
            independent.append(not deps_inside and not consumed_inside)
        # movable positions: those whose instruction is independent
        movable_idx = [i for i, ok in enumerate(independent) if ok]
        movable_insts = [window[i] for i in movable_idx]
        # per-variant permutation of the movable subset
        for i in range(len(movable_insts) - 1, 0, -1):
            j = rng % (i + 1)
            rng = _prng_next(rng)
            movable_insts[i], movable_insts[j] = movable_insts[j], movable_insts[i]
        it = iter(movable_insts)
        for idx, inst in enumerate(window):
            result.append(next(it) if independent[idx] else inst)
        window = []

    for inst in instructions:
        if inst.get("opcode") in _PURE_OPS:
            window.append(inst)
        else:
            flush()
            result.append(inst)
    flush()
    return result


def _permute_leading_phis(instructions, rng):
    """Permute phi nodes within the leading contiguous phi run.

    SSA requires phi nodes to be contiguous at the start of a block and
    their mutual order is semantically irrelevant, so permuting them is
    exact diversity.  Phis outside the leading run are left untouched:
    moving them in a flat instruction list without dominance analysis
    would corrupt SSA, and declining is always correct.  Returns
    (instructions, phi_positions, rng).
    """
    run_len = 0
    for inst in instructions:
        if inst.get("opcode") == "phi":
            run_len += 1
        else:
            break
    positions = list(range(run_len))
    if run_len < 2:
        return instructions, positions, rng
    order = list(range(run_len))
    for i in range(run_len - 1, 0, -1):
        rng = _prng_next(rng)
        j = rng % (i + 1)
        order[i], order[j] = order[j], order[i]
    phis = instructions[:run_len]
    permuted = [phis[k] for k in order] + list(instructions[run_len:])
    return permuted, positions, rng


def generate_ssa_variants(function_name, ir_instructions, num_variants, seed=None):
    """
    Generate N SSA variants for a function.

    Each variant differs by:
    - Commutative operand swapping (random 50% chance per instruction).
    - Dependency-window instruction reordering.
    - Phi-order permutation inside the leading phi run (SSA-valid: phi
      nodes must be contiguous at block start and their mutual order is
      irrelevant, so permuting them preserves semantics exactly).

    Line audit LA-031: the pre-fix base RNG was SHA256(function_name)
    alone — the complete variant set was public and reproducible for
    anyone knowing the function name, so cross-build diversity was
    illusory.  The seed is now mixed in from the build secret: pass
    ``seed`` explicitly, set ``NIXON_SSA_SEED`` (hex), or OS entropy is
    drawn.  Determinism given the same seed is preserved for build
    reproducibility; determinism given only the public name is gone.

    Returns a list of variant dicts with 'instructions', 'phi_positions',
    and 'variant_id' keys.  'phi_positions' records the positions of phi
    instructions in the final stream (the honestly-permuted leading phi
    run); it is empty when the input contains no phi instructions.
    """
    import os as _os
    if seed is None:
        env_seed = _os.environ.get("NIXON_SSA_SEED", "").strip()
        seed = bytes.fromhex(env_seed) if env_seed else _os.urandom(32)
    digest = hashlib.sha256(seed + function_name.encode()).digest()
    base_rng = struct.unpack("<Q", digest[:8])[0]

    variants = []
    for v in range(num_variants):
        rng = (base_rng + v * 0x9E3779B9) & 0xFFFFFFFFFFFFFFFF
        insts = list(ir_instructions)

        shuffled = []
        for inst in insts:
            op = inst.get("opcode", "nop")
            # The RNG must advance for EVERY instruction: the old code only
            # advanced it inside the commutative branch, so stretches of
            # non-commutative instructions left the state frozen and every
            # variant made the same swap decisions -- identical output.
            swap_bit = (rng >> 32) & 1
            rng = _prng_next(rng)
            if op in _COMMUTATIVE_OPS and len(inst.get("operands", [])) >= 2:
                ops = list(inst["operands"])
                if swap_bit:
                    ops[0], ops[1] = ops[1], ops[0]
                new_inst = dict(inst, operands=ops)
            else:
                new_inst = dict(inst)
            shuffled.append(new_inst)

        # Real instruction-order diversity, not just operand swaps: reorder
        # instructions within provably independent windows.  An instruction
        # is movable when nothing in the window defines its operands and its
        # own result is not consumed inside the window -- then any order is
        # semantically identical.  Dependent chains stay in place.
        shuffled = _reorder_independent_windows(shuffled, rng, v)

        # Line audit LA-031: the pre-fix "phi positions" were a modular
        # arithmetic formula unrelated to any phi node — no phi was ever
        # moved, so the advertised diversity mechanism was decorative.
        # The honest mechanism: permute the ORDER of phi nodes inside the
        # leading phi run.  SSA validity is preserved exactly (phis must
        # be contiguous at block start; their mutual order is irrelevant),
        # and the positions recorded are where phi nodes actually sit in
        # the final stream.  Inputs without phi instructions honestly get
        # an empty list.
        shuffled, phi_positions, rng = _permute_leading_phis(shuffled, rng)

        variants.append({
            "instructions": shuffled,
            "phi_positions": phi_positions,
            "variant_id": v,
        })

    return variants


def generate_ssa_mutation_config(functions_ir, num_variants=4, seed=None):
    """
    Generate mutation config for all functions in a module.

    Takes a dict of function_name -> ir_instructions and produces
    a config dict with variants for each function.
    """
    config = {}
    for func_name, ir_insts in functions_ir.items():
        variants = generate_ssa_variants(func_name, ir_insts, num_variants, seed=seed)
        config[func_name] = {
            "num_instructions": len(ir_insts),
            "num_variants": num_variants,
            "variants": variants,
        }
    return config
