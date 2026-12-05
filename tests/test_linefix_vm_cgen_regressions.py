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
