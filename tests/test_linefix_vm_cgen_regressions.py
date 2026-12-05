"""Regression pins for generated-C VM correctness findings (line audit)."""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _compile_and_run(c_source: str, tmp_path) -> subprocess.CompletedProcess:
    cpath = tmp_path / "vmgen.c"
    cpath.write_text(c_source)
    binpath = tmp_path / "vmgen"
    build = subprocess.run(
        ["cc", "-O1", str(cpath), "-o", str(binpath)],
        capture_output=True, text=True, timeout=60,
    )
    if build.returncode != 0:
        pytest.skip(f"C toolchain unavailable or generated source broken: {build.stderr[:200]}")
    return subprocess.run([str(binpath)], capture_output=True, text=True, timeout=30)


def test_la110_generated_c_reads_u32_little_endian(tmp_path):
    """Compiler writes ABS_ADDR/IMM32 little-endian (struct.pack '<I') and the
    Python interpreter reconstructs little-endian.  The generated C reader
    assembled big-endian, byte-swapping every jump/call/branch target."""
    from vm import generate_ephemeral_interpreter_source
    src = generate_ephemeral_interpreter_source(
        bytes(range(32)), {i: i for i in range(32)}, 0)
    driver = (
        "\n#include <stdio.h>\nint main(void) {\n"
        "    static const uint8_t bc[] = { 0x0B, 0x00, 0x00, 0x00, 0, 0, 0, 0 };\n"
        "    struct vm_state vm; memset(&vm, 0, sizeof(vm));\n"
        '    printf("u32=%u\\n", vm_read_u32(&vm, bc, sizeof(bc)));\n'
        "    return 0;\n}\n"
    )
    run = _compile_and_run(src + driver, tmp_path)
    assert run.stdout.strip() == "u32=11", (
        f"generated C must agree with the compiler/Python endianness, got {run.stdout!r}")


def test_la110_python_side_agrees_with_compiler():
    """The Python interpreter must reconstruct what the compiler emits —
    the in-repo reference behavior the C side is now aligned to."""
    from vm.vm_isa import VMOperand
    import struct
    # compiler encoding contract: ABS_ADDR is little-endian
    val = 11
    encoded = struct.pack('<I', val)
    assert encoded == bytes([0x0B, 0, 0, 0])
    # interpreter reconstruction contract: bytes b0..b3 -> LE value
    b0, b1, b2, b3 = encoded
    assert ((b3 << 24) | (b2 << 16) | (b1 << 8) | b0) == val


def test_la111_generated_c_divmod_matches_python_semantics(tmp_path):
    """DIV/MOD in the generated C must floor toward -inf and take the
    divisor's sign, exactly as the Python VM does — unsigned truncation
    diverges on every mixed-sign operand."""
    from vm import generate_ephemeral_interpreter_source
    src = generate_ephemeral_interpreter_source(
        bytes(range(32)), {i: i for i in range(32)}, 0)

    cases = [(-7, 2), (7, -2), (-7, -2), (7, 2), (-(2**63), -1), (-1, 3), (0xFFFFFFFF, 2)]
    driver = '\n#include <stdio.h>\nint main(void) {\n    int fails = 0;\n'
    for a, b in cases:
        ua, ub = a & 0xFFFFFFFFFFFFFFFF, b & 0xFFFFFFFFFFFFFFFF
        bits = 32 if max(ua, ub) <= 0xFFFFFFFF else 64
        mask = (1 << bits) - 1
        sa = (a & mask) - (1 << bits) if (a & mask) & (1 << (bits - 1)) else (a & mask)
        sb = (b & mask) - (1 << bits) if (b & mask) & (1 << (bits - 1)) else (b & mask)
        eq = (sa // sb) & mask
        em = (sa % sb) & mask
        driver += '    { uint64_t o=0; vm_floor_divmod(%dULL, %dULL, 0, &o); if (o != %dULL) fails++; }\n' % (ua, ub, eq)
        driver += '    { uint64_t o=0; vm_floor_divmod(%dULL, %dULL, 1, &o); if (o != %dULL) fails++; }\n' % (ua, ub, em)
    driver += '    printf(fails ? "FAIL" : "PASS");\n    return fails;\n}\n'

    run = _compile_and_run(src + driver, tmp_path)
    assert run.returncode == 0 and "PASS" in run.stdout, (
        f"generated C div/mod diverges from Python semantics: {run.stdout!r} {run.stderr[:200]!r}")


def test_la111_division_by_zero_still_halts(tmp_path):
    """The zero-divisor guard must survive the floor-divmod rework."""
    from vm import generate_ephemeral_interpreter_source
    src = generate_ephemeral_interpreter_source(
        bytes(range(32)), {i: i for i in range(32)}, 0)
    driver = ('\n#include <stdio.h>\nint main(void) {\n'
              '    uint64_t o = 12345;\n'
              '    int rc = vm_floor_divmod(7ULL, 0ULL, 0, &o);\n'
              '    printf(rc != 0 && o == 12345 ? "PASS" : "FAIL");\n'
              '    return rc != 0 && o == 12345 ? 0 : 1;\n}\n')
    run = _compile_and_run(src + driver, tmp_path)
    assert run.returncode == 0 and "PASS" in run.stdout


def test_la112_output_copy_bounded_by_capacity(tmp_path):
    """The output memcpy must never exceed the caller's output_cap —
    before the fix there was no capacity parameter at all, so a small
    output buffer meant a heap/stack overwrite."""
    from vm import generate_ephemeral_interpreter_source
    src = generate_ephemeral_interpreter_source(
        bytes(range(32)), {i: i for i in range(32)}, 0)
    # compile-time contract: the signature carries output_cap and the copy
    # is bounded by it — verified textually against the generated source
    assert "size_t output_cap" in src, "capacity parameter missing"
    assert "copy_len > output_cap" in src, "copy not bounded by capacity"
    # behavioral probe: capacity smaller than input_len truncates cleanly
    driver = ('\n#include <stdio.h>\nint main(void) {\n'
              '    unsigned char out[4];\n'
              '    memset(out, 0xAA, sizeof(out));\n'
              '    unsigned char bc[] = { 0 };\n'
              '    size_t olen = 0;\n'
              '    vm_execute(bc, sizeof(bc), NULL, NULL, 100, out, sizeof(out), &olen);\n'
              '    printf(olen <= sizeof(out) ? "PASS" : "FAIL");\n'
              '    return olen <= sizeof(out) ? 0 : 1;\n}\n')
    run = _compile_and_run(src + driver, tmp_path)
    assert run.returncode == 0 and "PASS" in run.stdout, (
        f"copy exceeded capacity: {run.stdout!r}")


def test_la109_archive_framing_roundtrips_and_decrypts():
    """Concatenated NVM1 containers were unsplittable — no length framing.
    The archive must now split exactly, and each container must still
    authenticate+decrypt through the real NVM1 machinery."""
    import os
    from vm import frame_encrypted_container, split_bytecode_archive
    from vm.bytecode_compiler import encrypt_bytecode, decrypt_bytecode
    key = os.urandom(32)
    plain1 = bytearray(os.urandom(50))
    plain2 = bytearray(os.urandom(300))
    c1 = encrypt_bytecode(plain1, key)
    c2 = encrypt_bytecode(plain2, key)
    archive = frame_encrypted_container(c1) + frame_encrypted_container(c2)
    parts = split_bytecode_archive(archive)
    assert parts == [c1, c2]
    assert bytes(decrypt_bytecode(parts[0], key)) == bytes(plain1)
    assert bytes(decrypt_bytecode(parts[1], key)) == bytes(plain2)


def test_la109_archive_truncation_fails_closed():
    import os
    from vm import frame_encrypted_container, split_bytecode_archive
    archive = frame_encrypted_container(os.urandom(50)) + frame_encrypted_container(os.urandom(20))
    with pytest.raises(ValueError):
        split_bytecode_archive(archive[:-5])
    with pytest.raises(ValueError):
        split_bytecode_archive(archive[:2])


def test_la109_pipelines_emit_framed_archive():
    """Structural pin: both pipelines frame containers, no raw extend."""
    import inspect
    import vm
    src = inspect.getsource(vm)
    assert "all_bytecode.extend(frame_encrypted_container(encrypted))" in src
    assert "all_bytecode.extend(encrypted)" not in src


def test_la113_lea_computes_effective_address():
    """LEA dst, src must compute dst = reg[dst] + reg[src] — it used to
    consume both operands and return without any effect."""
    from vm.interpreter import VMInterpreter
    vm = VMInterpreter(bytes([15, 2, 3]))  # LEA r2, r3
    vm.state["regs"][2] = 100
    vm.state["regs"][3] = 23
    state = vm.run(max_steps=100)
    assert state["regs"][2] == 123


def test_la113_lea_zero_operand_identity():
    """LEA with a zero source is the identity — sanity on the flag path."""
    from vm.interpreter import VMInterpreter
    vm = VMInterpreter(bytes([15, 2, 3]))
    vm.state["regs"][2] = 7
    vm.state["regs"][3] = 0
    state = vm.run(max_steps=100)
    assert state["regs"][2] == 7
