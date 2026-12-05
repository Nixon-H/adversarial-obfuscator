"""Regression pins for LA-108: mutating VM pipeline must wire the mutation."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _compile_ir():
    from irgen.compile import compile_py_to_ir
    return compile_py_to_ir("def f(x):\n    return x + 7\n", "test_mod", strict=False)


def test_la108_mutation_output_reaches_embedded_bytecode():
    """Pre-fix, mutation output was discarded: level 1 and level 3 pipelines
    embedded byte-identical (unmutated) bytecode.  Distinct permutations
    per level must now produce distinct embedded bytes."""
    from vm import mutating_vm_pipeline
    ir_mod = _compile_ir()
    _, bc1, _ = mutating_vm_pipeline(ir_mod, ["f"], b"pinseed123456789", mutation_level=1)
    _, bc3, _ = mutating_vm_pipeline(ir_mod, ["f"], b"pinseed123456789", mutation_level=3)
    assert bc1 != bc3


def test_la108_interpreter_matches_mutation_opcode_map():
    """The generated interpreter's dispatch table must be built from the
    SAME permutation the mutation applied — otherwise the VM cannot
    execute its own bytecode."""
    import hashlib
    from vm import mutating_vm_pipeline
    from irgen.mutation import generate_opcode_map
    from vm.ephemeral_isa import generate_interpreter_dispatch_table
    seed = b"pinseed123456789"
    ir_mod = _compile_ir()
    _, _, interp = mutating_vm_pipeline(ir_mod, ["f"], seed, mutation_level=2)
    # recompute the exact table the pipeline should have embedded
    map_seed = seed + b":level:%d" % 2
    opcode_map = generate_opcode_map(map_seed)
    seed_for_dispatch = seed[0]
    table = generate_interpreter_dispatch_table(opcode_map, seed, seed=seed_for_dispatch)
    table_str = ", ".join(str(b) for b in table)
    assert table_str in interp


def test_la108_bytecode_is_not_the_unmutated_form():
    """Direct sensitivity pin: embedded bytecode must differ from the
    encryption of the raw compiled bytecode (the pre-fix behavior)."""
    import hashlib
    from vm import mutating_vm_pipeline, frame_encrypted_container
    from vm.bytecode_compiler import compile_to_bytecode, encrypt_bytecode
    from vm.vm_isa import VMOpcode
    seed = b"pinseed123456789"
    ir_mod = _compile_ir()
    _, embedded, _ = mutating_vm_pipeline(ir_mod, ["f"], seed, mutation_level=1)
    # reproduce what the OLD pipeline embedded: unmutated encrypted bc
    target = None
    for func in ir_mod.functions:
        if func.name == "f":
            target = func
    opcode_map = {name: logical for logical, name in VMOpcode.LOGICAL_NAMES.items()}
    bc = compile_to_bytecode(target, opcode_map, seed)
    key = hashlib.sha256(seed + b"f").digest()[:32]
    old_form = bytes(frame_encrypted_container(encrypt_bytecode(bc, key)))
    assert embedded != old_form
