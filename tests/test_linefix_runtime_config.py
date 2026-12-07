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
