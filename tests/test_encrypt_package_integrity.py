"""Canonical crypto vectors and regression tests for the ``encrypt`` package."""

import shutil
import struct
import subprocess

import pytest

from encrypt import aes
from encrypt import chacha20poly1305 as aead
import encrypt as encrypt_pkg
from encrypt.elf import ELFParser
from encrypt.encrypt import encrypt_binary, encrypt_binary_per_block


# ---------------------------------------------------------------------------
# Canonical cryptographic correctness pins
# ---------------------------------------------------------------------------


def test_aes256_encrypt_block_matches_fips197_appendix_c3():
    key = bytes.fromhex(
        "000102030405060708090a0b0c0d0e0f"
        "101112131415161718191a1b1c1d1e1f"
    )
    plaintext = bytes.fromhex("00112233445566778899aabbccddeeff")
    expected = bytes.fromhex("8ea2b7ca516745bfeafc49904b496089")
    assert aes.aes256_encrypt_block(plaintext, key) == expected


def test_chacha20_block_matches_rfc8439_section_232():
    key = bytes(range(32))
    nonce = bytes.fromhex("000000090000004a00000000")
    expected = bytes.fromhex(
        "10f1e7e4d13b5915500fdd1fa32071c4"
        "c7d1f4c733c068030422aa9ac3d46c4e"
        "d2826446079faa0914c2d705d98b02a2"
        "b5129cd1de164eb9cbd083e8a2503c4e"
    )
    assert aead._block(key, nonce, 1) == expected


def test_chacha20_encryption_matches_rfc8439_section_242():
    key = bytes(range(32))
    nonce = bytes.fromhex("000000000000004a00000000")
    plaintext = (
        b"Ladies and Gentlemen of the class of '99: If I could offer you "
        b"only one tip for the future, sunscreen would be it."
    )
    expected = bytes.fromhex(
        "6e2e359a2568f98041ba0728dd0d6981e97e7aec1d4360c20a27afccfd9fae0b"
        "f91b65c5524733ab8f593dabcd62b3571639d624e65152ab8f530c359f0861d8"
        "07ca0dbf500d6a6156a38e088a22b65e52bc514d16ccf806818ce91ab7793736"
        "5af90bbf74a35be6b40b8eedf2785e42874d"
    )
    assert aead._xor_ciphertext(key, nonce, plaintext) == expected


def test_poly1305_matches_rfc8439_section_252():
    one_time_key = bytes.fromhex(
        "85d6be7857556d337f4452fe42d506a8"
        "0103808afb0db2fd4abff6af4149f51b"
    )
    message = b"Cryptographic Forum Research Group"
    expected = bytes.fromhex("a8061dc1305136c6c22b8baf0c0127a9")
    assert aead._poly1305(message, one_time_key) == expected


def test_chacha20_poly1305_aead_matches_rfc8439_section_282():
    key = bytes(range(0x80, 0xA0))
    nonce = bytes.fromhex("070000004041424344454647")
    associated_data = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
    plaintext = (
        b"Ladies and Gentlemen of the class of '99: If I could offer you "
        b"only one tip for the future, sunscreen would be it."
    )
    expected_ciphertext = bytes.fromhex(
        "d31a8d34648e60db7b86afbc53ef7ec2a4aded51296e08fea9e2b5a736ee62d6"
        "3dbea45e8ca9671282fafb69da92728b1a71de0a9e060b2905d6a5b67ecd3b36"
        "92ddbd7f2d778b8c9803aee328091b58fab324e4fad675945585808b4831d7bc"
        "3ff4def08e4b7a9de576d26586cec64b6116"
    )
    expected_tag = bytes.fromhex("1ae10b594f09e26a7e902ecbd0600691")

    ciphertext, tag = aead.seal(key, nonce, plaintext, associated_data)

    assert ciphertext == expected_ciphertext
    assert tag == expected_tag
    assert aead.open(key, nonce, ciphertext, tag, associated_data) == plaintext


# ---------------------------------------------------------------------------
# ELF fixtures
# ---------------------------------------------------------------------------


def _synthetic_elf32():
    ehdr_fmt = "<16sHHIIIIIHHHHHH"
    phdr_size = struct.calcsize("<IIIIIIII")
    shdr_size = struct.calcsize("<IIIIIIIIII")
    ehdr_size = struct.calcsize(ehdr_fmt)
    text_off = 0x100
    text_addr = 0x1000
    text = b"\xc3" + b"\x90" * 15
    shstr = b"\0.text\0.shstrtab\0"
    shstr_off = text_off + len(text)
    shoff = (shstr_off + len(shstr) + 3) & ~3
    ident = b"\x7fELF" + bytes([1, 1, 1]) + b"\0" * 9
    image = bytearray(struct.pack(
        ehdr_fmt, ident, 2, 3, 1, text_addr, ehdr_size, shoff, 0,
        ehdr_size, phdr_size, 1, shdr_size, 3, 2,
    ))
    # Correct ELF32 order: type, offset, vaddr, paddr, filesz, memsz,
    # flags, align.
    image += struct.pack("<IIIIIIII", 1, 0, 0, 0, shoff, shoff, 5, 0x1000)
    image += b"\0" * (text_off - len(image)) + text + shstr
    image += b"\0" * (shoff - len(image))
    image += b"\0" * shdr_size
    image += struct.pack(
        "<IIIIIIIIII", 1, 1, 6, text_addr, text_off, len(text), 0, 0, 16, 0
    )
    image += struct.pack(
        "<IIIIIIIIII", 7, 3, 0, 0, shstr_off, len(shstr), 0, 0, 1, 0
    )
    return bytes(image), shoff


def _synthetic_elf64_with_rodata():
    names = [b".text", b".rodata", b".rodata.str1.1", b".data", b".shstrtab"]
    shstr = b"\0"
    name_offsets = {}
    for name in names:
        name_offsets[name] = len(shstr)
        shstr += name + b"\0"

    layout = {
        b".text": (0x1000, 0x1000, 16, 0x6),
        b".rodata": (0x2000, 0x2000, 16, 0x2),
        b".rodata.str1.1": (0x2010, 0x2010, 16, 0x2),
        b".data": (0x2020, 0x2020, 16, 0x3),
    }
    shstr_off = 0x2100
    shoff = (shstr_off + len(shstr) + 7) & ~7
    ident = b"\x7fELF" + bytes([2, 1, 1]) + b"\0" * 9
    image = bytearray(struct.pack(
        "<16sHHIQQQIHHHHHH", ident, 2, 0x3E, 1, 0x1000, 0, shoff, 0,
        64, 56, 0, 64, 6, 5,
    ))
    for name in names[:-1]:
        addr, offset, size, _flags = layout[name]
        image += b"\0" * (offset - len(image))
        image += bytes((0x40 + i) & 0xFF for i in range(size))
    image += b"\0" * (shstr_off - len(image)) + shstr
    image += b"\0" * (shoff - len(image))
    image += b"\0" * 64
    for name in names[:-1]:
        addr, offset, size, flags = layout[name]
        image += struct.pack(
            "<IIQQQQIIQQ", name_offsets[name], 1, flags, addr, offset,
            size, 0, 0, 1, 0,
        )
    image += struct.pack(
        "<IIQQQQIIQQ", name_offsets[b".shstrtab"], 3, 0, 0, shstr_off,
        len(shstr), 0, 0, 1, 0,
    )
    return bytes(image)


# ---------------------------------------------------------------------------
# ELF manipulation regressions
# ---------------------------------------------------------------------------


def test_elf32_program_headers_parse_and_rewrite_in_elf32_field_order():
    image, shoff = _synthetic_elf32()
    parser = ELFParser(image)

    header = parser.program_headers[0]
    assert header == {
        "type": 1,
        "offset": 0,
        "vaddr": 0,
        "paddr": 0,
        "filesz": shoff,
        "memsz": shoff,
        "flags": 5,
        "align": 0x1000,
    }

    plan = parser.plan_load_segment(4)
    parser.add_load_segment(b"\x90" * 4, plan)
    first = struct.unpack_from("<IIIIIIII", parser.data, parser.e_phoff)
    added = struct.unpack_from(
        "<IIIIIIII", parser.data, parser.e_phoff + parser._phdr_size
    )
    assert first[1:7] == (0, 0, 0, shoff, shoff, 5)
    assert added[0] == 1
    assert added[6] == 5
    assert added[1] == plan["file_off"]
    assert added[2] == plan["vaddr"]


def test_replace_rodata_span_never_writes_past_the_rodata_range():
    parser = ELFParser(_synthetic_elf64_with_rodata())
    _, data_sec = parser.find_section(b".data")
    original_data = parser.section_data(data_sec)

    parser.replace_rodata_span(0x2000, b"\xAA" * 32)
    assert parser.section_data(data_sec) == original_data

    before = parser.data
    with pytest.raises(ValueError, match="beyond the \\.rodata\\* range"):
        parser.replace_rodata_span(0x2000, b"\xAA" * 33)
    assert parser.data == before
    assert parser.section_data(data_sec) == original_data


def test_replace_rodata_span_writes_piecewise_across_contiguous_sections():
    # LA-003 regression pin: a span crossing the .rodata/.rodata.str1.1
    # boundary must land piecewise at each section's own file offset.
    parser = ELFParser(_synthetic_elf64_with_rodata())
    # fixture: .rodata 0x2000-0x2010, .rodata.str1.1 0x2010-0x2020, offset==addr
    parser.replace_rodata_span(0x2008, bytes(range(16)))
    assert parser.data[0x2008:0x2010] == bytes(range(8))
    assert parser.data[0x2010:0x2018] == bytes(range(8, 16))


def test_replace_rodata_span_rejects_gap_between_rodata_sections():
    # LA-003 regression pin: a span covering memory no .rodata* section backs
    # must fail closed rather than overwrite whatever the contiguous-write
    # arithmetic lands on.
    parser = ELFParser(_synthetic_elf64_with_rodata())
    sections = parser.get_rodata_sections()
    strsec = next(s for _i, s in sections if s['addr'] == 0x2010)
    strsec['addr'] = 0x2018  # 8-byte coverage gap at 0x2010-0x2018
    before = parser.data
    with pytest.raises(ValueError, match="gap between"):
        parser.replace_rodata_span(0x2000, b"\xAA" * 28)
    assert parser.data == before
    # a span ending inside the gap itself is equally rejected
    strsec['addr'] = 0x2010  # restore contiguity, then truncate coverage
    strsec['size'] = 0       # nothing beyond .rodata is covered any more
    rodata_end_probe = parser.data
    with pytest.raises(ValueError, match="uncovered|beyond the"):
        parser.replace_rodata_span(0x2000, b"\xAA" * 24)
    assert parser.data == rodata_end_probe


def test_replace_rodata_span_rejects_overlap_with_non_rodata_section():
    parser = ELFParser(_synthetic_elf64_with_rodata())
    _, data_sec = parser.find_section(b".data")
    data_sec["addr"] = 0x2010

    before = parser.data
    with pytest.raises(ValueError, match="non-\\.rodata"):
        parser.replace_rodata_span(0x2000, b"\xAA" * 32)
    assert parser.data == before


# ---------------------------------------------------------------------------
# Encryption pipeline regressions
# ---------------------------------------------------------------------------


def test_nonpositive_block_and_text_sizes_are_rejected(tmp_path):
    source = tmp_path / "input.elf"
    source.write_bytes(_synthetic_elf64_with_rodata())
    output = tmp_path / "output.elf"

    for func in (encrypt_binary, encrypt_binary_per_block):
        with pytest.raises(ValueError, match="block_size must be positive"):
            func(str(source), str(output), block_size=-1)
        with pytest.raises(ValueError, match="text_size must be positive"):
            func(str(source), str(output), text_size=-1)
    assert not output.exists()
    assert not (tmp_path / "output.elf.key").exists()


@pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc not available")
def test_bulk_partial_text_encryption_preserves_tail_section_and_execution(tmp_path):
    # Put 32 bytes of padding before _start so the original entry is in the
    # unencrypted tail whenever fewer than 32 bytes are encrypted.
    source = tmp_path / "entry.s"
    source.write_text(
        ".intel_syntax noprefix\n"
        ".text\n"
        ".globl _start\n"
        ".space 32, 0x90\n"
        "_start:\n"
        "  mov eax, 60\n"
        "  mov edi, 7\n"
        "  syscall\n"
    )
    binary = tmp_path / "entry"
    subprocess.run(
        ["gcc", "-nostdlib", "-static", "-o", str(binary), str(source)],
        check=True,
        capture_output=True,
    )
    before = ELFParser(binary.read_bytes())
    _, before_text = before.get_text_section()
    entry_offset = before.e_entry - before_text["addr"]
    assert entry_offset >= 32
    prefix = 16
    original_text = before.section_data(before_text)
    output = tmp_path / "entry.enc"
    assert subprocess.run([str(binary)]).returncode == 7

    result = encrypt_binary(str(binary), str(output), text_size=prefix)

    after = ELFParser(output.read_bytes())
    _, after_text = after.get_text_section()
    replaced = after.section_data(after_text)
    assert result["text_size"] == prefix
    assert after_text["size"] == before_text["size"]
    assert len(replaced) == len(original_text)
    assert replaced[:prefix] != original_text[:prefix]
    assert replaced[prefix:] == original_text[prefix:]

    run = subprocess.run([str(output)], capture_output=True, text=True)
    assert run.returncode == 7


def test_cli_per_block_reports_stub_total_instead_of_crashing(monkeypatch, capsys):
    def fake_per_block(*args, **kwargs):
        return {
            "num_blocks": 1,
            "block_size": 64,
            "entry_point": "0x1000",
            "text_size": 64,
            "stub_total": 1234,
            "key_file": "artifact.key",
        }

    monkeypatch.setattr(
        encrypt_pkg._encrypt, "encrypt_binary_per_block", fake_per_block
    )
    status = encrypt_pkg.main(
        ["encrypt", "input.elf", "-o", "output.elf", "--per-block"]
    )

    assert status == 0
    output = capsys.readouterr().out
    assert "Stub size:     1234 bytes" in output


# ---------------------------------------------------------------------------
# Legacy native-stub regression boundary
# ---------------------------------------------------------------------------


def test_legacy_keyed_stub_api_fails_closed_after_the_aead_migration():
    """The old probes tested a scheme that no longer exists for good reason.

    G1 fixed memory wiping in the legacy masked-keystream stub, but even a
    perfectly wiped masked keystream still has no keyed authentication and is
    exposed by known plaintext.  The migration therefore removes the generator
    instead of keeping it as a stealth downgrade.  AEAD execution, tamper,
    wrong-key and stack-residue probes live in tests/test_aead_migration.py.
    """
    from encrypt.stub import make_stub_with_keystream

    with pytest.raises(ValueError, match="legacy masked-keystream"):
        make_stub_with_keystream(64, 0, b"\0" * 64)
