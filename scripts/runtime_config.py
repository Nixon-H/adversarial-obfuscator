"""runtime_config.py

Purpose:
    Produce the runtime's start-up configuration from a built binary.

Architectural Role:
    ``runtime/src/integrity.rs`` verifies the process's own executable
    text, but ``RuntimeConfig::default()`` leaves
    ``integrity_expected_crc`` at ``None`` — so ``verify_text_section``
    was never called and the check was a no-op. The relay now reads this
    file at start-up; this module is what writes it, at build time,
    from the binary that was just built.

    The persisted integrity baseline is the CRC32/SHA-256 pair of the
    **whole binary file**. The runtime reads ``/proc/self/exe`` and hashes
    that same byte range. ``executable_segment()`` below is a validated
    ELF-analysis helper retained for diagnostics and parser tests; it is
    deliberately not the runtime integrity baseline, and its fixed-page
    reconstruction contract must not be wired back into ``expected_crc``.

Security Relevance:
    An integrity check with no expected value is decoration. This is
    the value.
"""

from __future__ import annotations

import json
import os
import struct
import sys

CONFIG_NAME = "runtime_config.json"
PAGE = 0x1000


def _crc32_table():
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            crc = (0xEDB88320 ^ (crc >> 1)) if (crc & 1) else (crc >> 1)
        table.append(crc & 0xFFFFFFFF)
    return table


_CRC_TABLE = _crc32_table()


def crc32(data: bytes) -> int:
    """The same CRC-32 as runtime/src/integrity.rs (IEEE, reflected)."""
    crc = 0xFFFFFFFF
    for b in data:
        crc = _CRC_TABLE[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF


def executable_segment(path: str) -> bytes:
    """The bytes the kernel maps for the executable PT_LOAD segment.

    LA-848: the pre-fix trusted program-header fields without validating
    header bounds, endianness, or segment sizes -- a malformed file
    could raise raw struct errors or force enormous zero-padded
    allocations through attacker-controlled ``length``.  Parsing now
    validates: minimum header size, endianness byte, program-header
    table bounds within the file, per-entry reads within bounds, and a
    hard allocation ceiling so a hostile p_memsz cannot exhaust memory.
    """
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise ValueError(f"{path} is not an ELF binary")
    is64 = data[4] == 2
    endian = data[5]
    if endian != 1:
        raise ValueError(f"{path}: unsupported endianness byte {endian} (only little-endian handled)")
    if is64:
        # ELF64: e_phoff@0x20(8), e_phentsize@0x36(2), e_phnum@0x38(2)
        e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
        e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
    else:
        # ELF32: e_phoff@0x1C(4), e_phentsize@0x2A(2), e_phnum@0x2C(2).
        # These used to be read at the ELF64 offsets, so every 32-bit
        # binary was parsed from its e_shoff/e_flags words instead.
        e_phoff = struct.unpack_from("<I", data, 0x1C)[0]
        e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x2A)

    # LA-848: program-header table must lie within the file.
    if e_phnum == 0:
        raise ValueError(f"{path}: no program headers")
    if e_phnum > 4096:
        raise ValueError(f"{path}: implausible program-header count {e_phnum}")
    table_end = e_phoff + e_phnum * e_phentsize
    if e_phoff >= len(data) or table_end > len(data):
        raise ValueError(
            f"{path}: program-header table [{e_phoff:#x}, {table_end:#x}) "
            f"exceeds file size {len(data):#x}")
    # hard ceiling: no legitimate executable segment justifies more
    # than 512 MiB of padded reconstruction -- a hostile p_memsz must
    # not allocate attacker-controlled sizes.
    MAX_SEG = 512 * 1024 * 1024

    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if is64:
            p_type, p_flags = struct.unpack_from("<II", data, off)
            p_offset, p_vaddr, _p_paddr, p_filesz, p_memsz, _align = struct.unpack_from(
                "<QQQQQQ", data, off + 8
            )
        else:
            (p_type, p_offset, p_vaddr, _p_paddr, p_filesz, p_memsz,
             p_flags, _align) = struct.unpack_from("<IIIIIIII", data, off)
        if p_type != 1:          # PT_LOAD
            continue
        if not (p_flags & 1):    # PF_X
            continue
        # LA-848: validate segment arithmetic before any allocation.
        if p_memsz < p_filesz:
            raise ValueError(f"{path}: p_memsz {p_memsz} < p_filesz {p_filesz}")
        if p_offset + p_filesz > len(data):
            raise ValueError(
                f"{path}: segment file range [{p_offset:#x}, "
                f"{p_offset + p_filesz:#x}) exceeds file size {len(data):#x}")
        start = p_vaddr & ~(PAGE - 1)
        end = (p_vaddr + p_memsz + PAGE - 1) & ~(PAGE - 1)
        file_off = p_offset & ~(PAGE - 1)
        length = end - start
        if length > MAX_SEG:
            raise ValueError(
                f"{path}: segment reconstruction length {length} exceeds "
                f"the {MAX_SEG}-byte sanity ceiling")
        seg = data[file_off:file_off + length]
        if len(seg) < length:
            seg = seg + b"\x00" * (length - len(seg))
        return seg
    raise ValueError(f"{path} has no executable PT_LOAD segment")


# Binary format magics the baseline accepts.  The guard exists to catch
# caller mistakes (a script, a text file) where a CRC baseline would be
# meaningless -- but it must reject *non-binaries*, not non-ELF binaries:
# the relay is host-native, so on Windows it is a PE and on macOS a Mach-O,
# and rejecting those meant `make relay` could never complete off Linux
# (the windows --seed lanes of 2026-12-14, third latent defect in that
# chain).  The whole-file CRC definition is format-independent.
_BINARY_MAGICS = (
    b"\x7fELF",          # ELF (linux)
    b"MZ",                # PE/COFF (windows)
    b"\xfe\xed\xfa\xce",  # Mach-O 32-bit big-endian
    b"\xce\xfa\xed\xfe",  # Mach-O 32-bit little-endian
    b"\xfe\xed\xfa\xcf",  # Mach-O 64-bit big-endian
    b"\xcf\xfa\xed\xfe",  # Mach-O 64-bit little-endian
    b"\xca\xfe\xba\xbe",  # Mach-O fat/universal
)


def expected_crc(path: str) -> int:
    """CRC of the whole binary file.

    The runtime hashes /proc/self/exe, so this must hash the same file. It used to
    hash only the executable PT_LOAD segment, which is not the same byte range as
    any memory mapping -- the two agreed on one machine and disagreed on a
    CI-built binary. Whole-file is unambiguous, and the file is a few MB at most.
    """
    with open(path, "rb") as f:
        data = f.read()
    if not any(data.startswith(magic) for magic in _BINARY_MAGICS):
        # Keep the guard: a baseline for something that is not a binary is a
        # mistake the caller should hear about, not a CRC that never matches.
        raise ValueError(f"{path} is not a binary (no ELF/PE/Mach-O magic)")
    return crc32(data)


def write_config(binary_path: str, out_dir: str | None = None) -> str:
    """Write runtime_config.json next to the binary; returns its path."""
    out_dir = out_dir or os.path.dirname(os.path.abspath(binary_path))
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, CONFIG_NAME)
    with open(binary_path, "rb") as f:
        import hashlib
        sha = hashlib.sha256(f.read()).hexdigest()
    payload = {
        # LA-847: SHA-256 is the cryptographic integrity baseline.
        # CRC32 is a linear checksum -- an attacker patching the binary
        # can compensate bytes to preserve it, so it is retained ONLY
        # as a legacy corruption-detection field, never as the security
        # baseline.
        "integrity_expected_sha256": sha,
        "integrity_expected_crc": expected_crc(binary_path),
        "binary": os.path.basename(binary_path),
        # LA-847 honest boundary: this sidecar is mutable and
        # unauthenticated.  The check detects accidental corruption and
        # non-adaptive tampering; an attacker who can rewrite BOTH the
        # binary and this file defeats it regardless of hash strength.
        # It is not a standalone security boundary.
        "baseline_security_model": "mutable-unauthenticated-sidecar",
    }
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp, path)
    return path


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: python3 -m scripts.runtime_config <binary>", file=sys.stderr)
        return 2
    path = write_config(argv[0])
    with open(path) as f:
        data = json.load(f)
    print(f"  RTCFG   {path} (crc32=0x{data['integrity_expected_crc']:08x})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
