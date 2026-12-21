"""llvmgen must emit objects without the host assembler.

The pipeline deliberately targets x86_64-pc-linux-gnu regardless of host
(the .text machine code is extracted downstream, so the ELF container is
load-bearing).  The two-step llc-then-as path could not work on Windows or
macOS: their assemblers target COFF/Mach-O and reject the ELF-flavoured
assembly ("junk at end of line" — the windows/macos seed-lane failures of
2026-12-11).  Direct `llc -filetype=obj` emission is the fix: the x86 ELF
object writer is registered in every stock LLVM build on every host.
"""
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from llvmgen.assemble import assemble


IR = """\
; ModuleID = 't'
target triple = "x86_64-pc-linux-gnu"
define i32 @f(i32 %x) {
  %y = add i32 %x, 1
  ret i32 %y
}
"""


def test_direct_emission_produces_elf_object(tmp_path):
    out = assemble(IR, str(tmp_path / "out.o"))
    magic = open(out, "rb").read(20)
    # ELF magic + 64-bit + LSB + relocatable + x86-64 machine type (0x3E)
    assert magic[:4] == b"\x7fELF", "output is not an ELF object"
    assert magic[4] == 2, "not 64-bit"
    assert struct.unpack("<H", magic[18:20])[0] == 0x3E, "not x86-64"


def test_assembler_is_never_invoked(tmp_path, monkeypatch):
    """`as` must not appear in any subprocess invocation — the host
    assembler cannot be part of the chain on non-Linux platforms."""
    real_run = subprocess.run
    seen = []

    def spy(cmd, *a, **kw):
        seen.append(cmd[0] if isinstance(cmd, (list, tuple)) else cmd)
        return real_run(cmd, *a, **kw)

    monkeypatch.setattr("llvmgen.assemble.subprocess.run", spy)
    assemble(IR, str(tmp_path / "out.o"))
    flat = [os.path.basename(str(c)) for c in seen]
    assert "as" not in flat, "host assembler still in the chain: %r" % flat
    assert any("llc" in c for c in flat), "llc not invoked?"


def test_object_contains_machine_code(tmp_path):
    out = assemble(IR, str(tmp_path / "out.o"))
    data = open(out, "rb").read()
    # x86 ret instruction (0xC3) must appear in the object — proof the
    # object carries compiled machine code, not just structure.
    assert b"\xc3" in data, "no x86 machine code in object"


def test_opaque_pointer_ir_assembles_on_transition_llvm(tmp_path):
    opaque_ir = """\
target triple = "x86_64-pc-linux-gnu"
define ptr @f(ptr %p) {
  ret ptr %p
}
"""
    out = assemble(opaque_ir, str(tmp_path / "opaque.o"))
    assert open(out, "rb").read(4) == b"\x7fELF"
