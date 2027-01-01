"""Regression tests for the extended-representation memory residue scanner."""
import base64
import os
import sys
import types
import zlib
import gzip
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.analyze_crypto_v2_memory_extended_repr import (
    _base32_forms,
    _compressed_forms,
    _hex_fragments_utf16,
    _hex_of_raw_fragments,
    _mixed_case_hex_hits,
    positive_control,
    scan_region_extended,
)


def _spec(value: bytes, label: str = "raw_key"):
    return types.SimpleNamespace(label=label, value=value, secret=True)


def test_compressed_forms_cover_zlib_gzip_deflate():
    forms = _compressed_forms(bytes(range(32)))
    names = set(forms)
    assert "gzip" in names
    assert "deflate_raw" in names
    assert any(n.startswith("zlib_l") for n in names)
    # every form must actually decompress back to the input
    value = bytes(range(32))
    for name, blob in forms.items():
        if name.startswith("zlib_l"):
            assert zlib.decompress(blob) == value
        elif name == "gzip":
            assert gzip.decompress(blob) == value
        elif name == "deflate_raw":
            assert zlib.decompress(blob, -15) == value


def test_base32_forms_roundtrip():
    value = bytes(range(32))
    forms = _base32_forms(value)
    assert base64.b32decode(forms["base32_upper"]) == value
    assert base64.b32decode(forms["base32_lower"].upper()) == value
    assert base64.b32hexdecode(forms["base32hex_upper"]) == value
    assert base64.b32hexdecode(forms["base32hex_lower"].upper()) == value


def test_mixed_case_hex_detection():
    value = bytes(range(32))
    hx = value.hex()
    mixed = "".join(c.upper() if i % 4 < 2 else c for i, c in enumerate(hx)).encode("ascii")
    region = bytearray(os.urandom(2048))
    region[0x100:0x100 + len(mixed)] = mixed
    hits = _mixed_case_hex_hits(bytes(region), hx)
    assert 0x100 in hits


def test_mixed_case_hex_excludes_pure_cases():
    value = bytes(range(32))
    hx = value.hex()
    region = bytearray(os.urandom(4096))
    region[0x100:0x100 + 64] = hx.encode("ascii")          # all-lower: committed scan covers
    region[0x300:0x300 + 64] = hx.upper().encode("ascii")  # all-upper: committed scan covers
    hits = _mixed_case_hex_hits(bytes(region), hx)
    assert 0x100 not in hits
    assert 0x300 not in hits


def test_utf16_fragment_index_width_and_encoding():
    frags = _hex_fragments_utf16(bytes(range(32)), width=16)
    assert "hex_utf16le_fragment" in frags and "hex_utf16be_fragment" in frags
    first = bytes(range(32)).hex()[:16].encode("utf-16le")
    assert first in frags["hex_utf16le_fragment"]
    assert all(len(f) == 32 for f in frags["hex_utf16le_fragment"])


def test_hex_of_raw_fragment_index():
    frags = _hex_of_raw_fragments(bytes(range(32)), width=8)
    first = bytes(range(8)).hex().encode("ascii")
    assert first in frags
    assert first.upper() in frags


def test_scan_region_finds_planted_copies_in_every_class():
    value = bytes(range(32))
    spec = _spec(value)
    region = bytearray(os.urandom(8192))
    zblob = zlib.compress(value, 6)
    region[0x100:0x100 + len(zblob)] = zblob
    hx = value.hex()
    mixed = "".join(c.upper() if i % 4 < 2 else c for i, c in enumerate(hx)).encode("ascii")
    region[0x300:0x300 + len(mixed)] = mixed
    region[0x500:0x500 + 32] = hx[:16].encode("utf-16le")
    region[0x700:0x700 + 16] = value[:8].hex().encode("ascii")
    b32 = base64.b32encode(value)
    region[0x900:0x900 + len(b32)] = b32
    found = scan_region_extended(bytes(region), [spec], process_file="t.p0.gz", member="regions/00000_t.bin")
    assert any(h["pos"] == 0x100 for h in found["compressed"])
    assert any(h["pos"] == 0x300 for h in found["hex_mixed_case"])
    assert any(h["pos"] == 0x500 for h in found["hex_utf16_fragments"])
    assert any(h["pos"] == 0x700 for h in found["hex_of_raw_fragment"])
    assert any(h["pos"] == 0x900 for h in found["base32"])


def test_scan_region_zero_on_pure_noise():
    value = bytes(range(32))
    spec = _spec(value)
    region = os.urandom(65536)
    found = scan_region_extended(region, [spec], process_file="t.p0.gz", member="regions/00000_t.bin")
    # random noise must not accidentally contain a 32-byte key in any representation
    assert not found["compressed"]
    assert not found["hex_mixed_case"]
    assert not found["base32"]


def test_positive_control_passes():
    spec = _spec(bytes(range(32)))
    result = positive_control([spec])
    assert result["passed"] is True
    assert result["zlib_compressed_detected"] is True
    assert result["hex_mixed_case_detected"] is True
    assert result["hex_utf16le_fragment_detected"] is True
    assert result["hex_of_raw_fragment_detected"] is True
    assert result["base32_detected"] is True


def test_nonsecret_specs_are_not_scanned():
    spec = types.SimpleNamespace(label="marker", value=bytes(range(32)), secret=False)
    region = bytearray(os.urandom(4096))
    blob = zlib.compress(bytes(range(32)), 6)
    region[0x100:0x100 + len(blob)] = blob
    found = scan_region_extended(bytes(region), [spec], process_file="t.p0.gz", member="regions/00000_t.bin")
    assert not found["compressed"]
    assert not found["hex_mixed_case"]
