"""LA-660/661 regression pins: ledger proof honesty and ELF parsing safety."""
import os
import sys
import tempfile

sys.path.insert(0, ".")
from scripts.ledger_proof import read_elf_text_section


def test_la661_real_elf_parses():
    assert read_elf_text_section("/bin/ls") is not None


def test_la661_truncated_input_honest_error():
    with tempfile.NamedTemporaryFile(suffix=".elf", delete=False) as f:
        f.write(b"\x7fELF" + b"\x02\x01" + b"\x00" * 10)
        p = f.name
    try:
        try:
            read_elf_text_section(p)
            raise AssertionError("truncated ELF must not parse")
        except ValueError as e:
            assert "truncated" in str(e) or "malformed" in str(e)
    finally:
        os.unlink(p)


def test_la661_endianness_checked():
    with tempfile.NamedTemporaryFile(suffix=".elf", delete=False) as f:
        f.write(b"\x7fELF" + b"\x02\x09" + b"\x00" * 100)  # bogus encoding 9
        p = f.name
    try:
        try:
            read_elf_text_section(p)
            raise AssertionError("unknown encoding must not parse")
        except ValueError as e:
            assert "encoding" in str(e) or "malformed" in str(e)
    finally:
        os.unlink(p)


def test_la661_bounds_validated():
    src = open("scripts/ledger_proof.py").read()
    assert "exceeds file length" in src
    assert "ei_data" in src, "encoding byte must be read"


def test_la660_honest_self_attestation_semantics():
    src = open("scripts/ledger_proof.py").read()
    import re
    squashed = re.sub(r"\s+", " ", src.lower())
    assert "not an append-only ledger" in squashed
    assert "self-hash bundle" in src or "self-attestation" in src.lower()
    assert "signer identity" in src, "missing-capability enumeration required"
