"""LA-848 regression pins: ELF parsing validation."""
import struct
import sys

import pytest

sys.path.insert(0, ".")
from scripts.runtime_config import executable_segment


def test_la848_real_binary_parses():
    assert len(executable_segment("/bin/ls")) > 0


def test_la848_truncated_refused(tmp_path):
    p = tmp_path / "t"
    p.write_bytes(b"ELF" + bytes(4))
    with pytest.raises(ValueError):
        executable_segment(str(p))


def test_la848_big_endian_refused(tmp_path):
    p = tmp_path / "t"
    p.write_bytes(b"ELF" + bytes(100))
    with pytest.raises(ValueError, match="endianness"):
        executable_segment(str(p))


def test_la848_hostile_memsz_refused(tmp_path):
    hdr = bytearray(64)
    hdr[:4] = b"ELF"
    hdr[4] = 2
    hdr[5] = 1
    struct.pack_into("<Q", hdr, 0x20, 64)
    struct.pack_into("<HH", hdr, 0x36, 56, 1)
    ph = bytearray(56)
    struct.pack_into("<II", ph, 0, 1, 5)
    struct.pack_into("<QQQQQQ", ph, 8, 0, 0x400000, 0, 16, 1 << 40, 0x1000)
    p = tmp_path / "t"
    p.write_bytes(bytes(hdr) + bytes(ph) + bytes(64))
    with pytest.raises(ValueError):
        executable_segment(str(p))


def test_la848_table_out_of_bounds_refused(tmp_path):
    hdr = bytearray(64)
    hdr[:4] = b"ELF"
    hdr[4] = 2
    hdr[5] = 1
    struct.pack_into("<Q", hdr, 0x20, 1 << 30)
    struct.pack_into("<HH", hdr, 0x36, 56, 1)
    p = tmp_path / "t"
    p.write_bytes(bytes(hdr) + bytes(64))
    with pytest.raises(ValueError):
        executable_segment(str(p))


def test_expected_crc_accepts_pe_and_macho(tmp_path):
    """The relay is host-native: a PE on Windows, a Mach-O on macOS.  The
    whole-file CRC baseline definition is format-independent, but the guard
    used to accept only ELF -- so `make relay` could never complete off
    Linux (the third latent defect in the windows --seed lane chain of
    2026-12-14: verbatim path, then .exe copy, then this)."""
    from scripts.runtime_config import expected_crc

    for magic, label in [
        (b"\x7fELF", "ELF"), (b"MZ", "PE"),
        (b"\xcf\xfa\xed\xfe", "Mach-O64"), (b"\xca\xfe\xba\xbe", "Mach-O fat"),
    ]:
        fp = tmp_path / f"bin_{label.replace(' ', '_')}"
        fp.write_bytes(magic + bytes(512))
        assert expected_crc(str(fp)) != 0, label


def test_expected_crc_still_rejects_non_binaries(tmp_path):
    """The guard's purpose is catching caller mistakes, not non-ELF."""
    from scripts.runtime_config import expected_crc

    p = tmp_path / "script.sh"
    p.write_text("#!/bin/sh\necho hi\n")
    with pytest.raises(ValueError, match="not a binary"):
        expected_crc(str(p))


def test_heavy_native_chain_stages_carry_cost_class_timeouts():
    """Pin the 2026-12-16 round-10 calibration root-fix: the encrypt stage
    (and the llvmgen lowering stage as the same latent class) must not
    inherit the 900s common.run() default -- byte-level work over
    payload-scale objects in pure Python structurally exceeds that on
    slower hardware (the --optimize macOS matrix lanes died at exactly
    900s while ubuntu/windows lanes passed the identical build in
    18-38 minutes total, proving slow-not-hung)."""
    import pathlib
    enc = pathlib.Path("scripts/stages/stage04_encrypt.py").read_text(encoding="utf-8")
    comp = pathlib.Path("scripts/stages/stage03_compile.py").read_text(encoding="utf-8")
    assert "timeout=3600" in enc, "encrypt stage must carry an explicit cost-class timeout"
    assert comp.count("timeout=3600") >= 2, "both llvmgen call sites must carry the cost-class timeout"
