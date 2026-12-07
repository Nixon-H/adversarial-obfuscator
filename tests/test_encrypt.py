import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from encrypt.aes import (
    aes256_encrypt_block, aes256_ctr_encrypt, aes256_ctr_decrypt, generate_encryption_seed,
    derive_block_key, expand_key_to_keystream,
)
from encrypt.elf import ELFParser
from encrypt.stub import make_stub_aead, make_stub_with_keystream, stub_size
from encrypt.container import container_info, pack_bytes, unpack_bytes
from encrypt.encrypt import encrypt_binary, encrypt_binary_per_block, _split_blocks


class TestAES:
    """
    TestAES
    
    Positive test cases for aes.
    """
    def test_roundtrip(self):
        key = generate_encryption_seed()
        nonce = key[:8]
        plaintext = b"Hello Nixon AES!" * 20
        ct = aes256_ctr_encrypt(plaintext, key, nonce)
        pt2 = aes256_ctr_decrypt(ct, key, nonce)
        assert plaintext == pt2


    def test_fips197_aes256_known_answer_vector(self):
        """LA-1483 independent oracle: the block primitive must match FIPS-197,
        not merely roundtrip against itself."""
        key = bytes.fromhex(
            "603deb1015ca71be2b73aef0857d7781"
            "1f352c073b6108d72d9810a30914dff4")
        plaintext = bytes.fromhex("6bc1bee22e409f96e93d7e117393172a")
        expected = bytes.fromhex("f3eed1bdb5d2a03c064b5a7e3db181f8")
        assert aes256_encrypt_block(plaintext, key) == expected

    def test_ctr_multiblock_matches_independent_counter_mode_vector(self):
        """LA-1483: the CTR composition itself, not only the AES block
        primitive, is pinned against independent counter-mode output.

        The expected ciphertext was generated with OpenSSL/cryptography's
        AES-256-CTR using IV = nonce || zero64.  Three blocks cross the
        counter increment twice, so byte ordering/counter-composition
        errors cannot roundtrip-hide inside the implementation.
        """
        key = bytes.fromhex(
            "603deb1015ca71be2b73aef0857d7781"
            "1f352c073b6108d72d9810a30914dff4")
        nonce = bytes.fromhex("f0f1f2f3f4f5f6f7")
        plaintext = bytes.fromhex(
            "6bc1bee22e409f96e93d7e117393172a"
            "ae2d8a571e03ac9c9eb76fac45af8e51"
            "30c81c46a35ce411e5fbc1191a0a52ef")
        expected = bytes.fromhex(
            "df7189ad91760b5e98dcac81b629048d"
            "bc72a2eb7327b841792ecd5e5360d1d3"
            "4a27c69ba792620b7b0cd90a977da1b1")
        assert aes256_ctr_encrypt(plaintext, key, nonce) == expected
        assert aes256_ctr_decrypt(expected, key, nonce) == plaintext

    def test_ctr_wrong_key_and_tampered_ciphertext_do_not_recover_plaintext(self):
        key = generate_encryption_seed()
        wrong_key = generate_encryption_seed()
        nonce = b"\x00" * 8
        plaintext = b"independent negative control" * 3
        ciphertext = aes256_ctr_encrypt(plaintext, key, nonce)
        assert aes256_ctr_decrypt(ciphertext, wrong_key, nonce) != plaintext
        tampered = bytes([ciphertext[0] ^ 1]) + ciphertext[1:]
        assert aes256_ctr_decrypt(tampered, key, nonce) != plaintext

    def test_different_keys_different_ciphertext(self):
        pt = b"A" * 64
        key1 = generate_encryption_seed()
        key2 = generate_encryption_seed()
        nonce = b"\x00" * 8
        ct1 = aes256_ctr_encrypt(pt, key1, nonce)
        ct2 = aes256_ctr_encrypt(pt, key2, nonce)
        assert ct1 != ct2

    def test_block_key_derivation(self):
        seed = generate_encryption_seed()
        k0 = derive_block_key(seed, 0, 64)
        k1 = derive_block_key(seed, 1, 64)
        assert len(k0) == 32
        assert len(k1) == 32
        assert k0 != k1

    def test_keystream_expansion(self):
        key = generate_encryption_seed()
        ks = expand_key_to_keystream(key, 128)
        assert len(ks) == 128


class TestELF:
    """
    TestELF
    
    Positive test cases for elf.
    """
    @pytest.fixture
    def sample_elf(self):
        path = os.path.join(os.path.dirname(__file__), "..", "build", "orbital-relay")
        if not os.path.isfile(path):
            pytest.skip("orbital-relay binary not found")
        with open(path, "rb") as f:
            return f.read()

    def test_parse_header(self, sample_elf):
        elf = ELFParser(sample_elf)
        assert elf.is_64
        assert elf.e_type == 3

    def test_find_text_section(self, sample_elf):
        elf = ELFParser(sample_elf)
        idx, sec = elf.get_text_section()
        assert sec["size"] > 0
        assert sec["flags"] & 0x4

    def test_section_data(self, sample_elf):
        elf = ELFParser(sample_elf)
        idx, sec = elf.get_text_section()
        data = elf.section_data(sec)
        assert len(data) == sec["size"]
        assert len(data) > 100

    def test_entry_offset(self, sample_elf):
        elf = ELFParser(sample_elf)
        off = elf.get_entry_offset_in_text()
        assert off >= 0

    def test_split_blocks(self):
        data = b"X" * 200
        blocks = _split_blocks(data, 64)
        assert len(blocks) == 4
        assert len(blocks[0]) == 64
        assert len(blocks[1]) == 64
        assert len(blocks[2]) == 64
        assert len(blocks[3]) == 8

    def test_replace_text(self, sample_elf):
        elf = ELFParser(sample_elf)
        idx, sec = elf.get_text_section()
        old_size = sec["size"]
        elf.section_data(sec)

        new_data = b"\x90" * old_size
        elf.replace_text(new_data, add_stub_size=0)
        assert elf.section_data(sec) == new_data


class TestStub:
    """Positive and migration-boundary tests for the AEAD-only stub API."""

    def test_aead_stub_generation(self):
        key_path = "/tmp/artifact.key"
        stub = make_stub_aead(
            text_size=64,
            original_entry=0,
            key_path=key_path,
            nonce=b"\x01" * 12,
            tag=b"\x02" * 16,
            text_base_delta=-70,
        )
        assert len(stub) == stub_size(64, len(key_path) + 1, aead=True)

    def test_legacy_stub_generation_fails_closed(self):
        """The default flip intentionally removed unauthenticated stub output."""
        with pytest.raises(ValueError, match="legacy masked-keystream"):
            make_stub_with_keystream(
                text_size=128, original_entry=16, keystream=b"\xAB" * 128
            )

    def test_aead_stub_size_requires_a_key_path(self):
        with pytest.raises(ValueError, match="sidecar key path"):
            stub_size(64)


class TestContainer:
    """
    TestContainer
    
    Positive test cases for container.
    """
    def test_roundtrip(self):
        key = generate_encryption_seed()
        plaintext = b"Test container payload data " * 50
        container = pack_bytes(plaintext, key)
        result = unpack_bytes(container, key)
        assert plaintext == result

    def test_integrity_check(self):
        key = generate_encryption_seed()
        plaintext = b"Integrity test data"
        container = bytearray(pack_bytes(plaintext, key))
        container[-1] ^= 0xFF
        with pytest.raises(ValueError, match="Integrity"):
            unpack_bytes(bytes(container), key)

    def test_container_info(self):
        key = generate_encryption_seed()
        container = pack_bytes(b"Hello", key)
        info = container_info(container)
        assert info["magic"] == "0x4e4958"
        assert info["version"] == 3  # v3: random nonce + keyed HMAC, legacy refused
        assert info["original_size"] == 5

    def test_same_plaintext_same_key_gives_different_ciphertext(self):
        """v3 regression: the nonce is random, not derived from the plaintext,
        so encrypting the same plaintext twice must not yield equal containers."""
        key = generate_encryption_seed()
        plaintext = b"repeatable secret" * 10
        c1 = pack_bytes(plaintext, key)
        c2 = pack_bytes(plaintext, key)
        assert c1 != c2
        assert unpack_bytes(c1, key) == plaintext
        assert unpack_bytes(c2, key) == plaintext

    def test_legacy_v1_container_is_rejected(self):
        """v1 containers have no keyed integrity check and must not be read."""
        import hashlib as _hl
        import struct as _st
        from encrypt import aes as _aes
        key = generate_encryption_seed()
        plaintext = b"legacy payload"
        sha = _hl.sha256(plaintext).digest()
        nonce = sha[:8]
        enc = _aes.aes256_ctr_encrypt(plaintext, key, nonce)
        v1 = _st.pack('<IIII', 0x4E4958, 1, len(plaintext), len(enc)) + sha + enc
        with pytest.raises(ValueError, match="legacy NIX v1"):
            unpack_bytes(v1, key)

    def test_tampered_ciphertext_fails_hmac_before_decrypt(self):
        key = generate_encryption_seed()
        plaintext = b"mac me"
        container = bytearray(pack_bytes(plaintext, key))
        container[-1] ^= 0xFF
        with pytest.raises(ValueError, match="HMAC"):
            unpack_bytes(bytes(container), key)

    def test_unpack_bytes_rejects_wrong_length_key(self):
        # LA-001 regression pin: the public unpack API must produce the
        # documented key-length error, symmetric with pack_bytes, rather
        # than falling through to a misleading HMAC mismatch.
        key = generate_encryption_seed()
        container = pack_bytes(b"test", key)
        with pytest.raises(ValueError, match="32 bytes"):
            unpack_bytes(container, key[:16])
        with pytest.raises(ValueError, match="32 bytes"):
            unpack_bytes(container, key + b"x")

    def test_bad_magic(self):
        key = generate_encryption_seed()
        container = bytearray(pack_bytes(b"test", key))
        container[0:4] = b"\x00\x00\x00\x00"
        with pytest.raises(ValueError, match="magic"):
            unpack_bytes(bytes(container), key)


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

@pytest.mark.skipif(
    not os.path.isfile(os.path.join(BASE_DIR, "build", "orbital-relay")),
    reason="orbital-relay binary not found",
)
class TestEncryptBinary:
    """
    TestEncryptBinary
    
    Positive test cases for encryptbinary.
    """
    @staticmethod
    def _clean(output):
        # The writer refuses to replace an existing key sidecar (security
        # property), so tests must remove both artefacts from earlier runs.
        for path in (output, output + ".key"):
            if os.path.exists(path):
                os.unlink(path)

    def test_encrypt_bulk_mode(self, tmp_path):
        output = str(tmp_path / "test_enc_bulk")
        self._clean(output)
        try:
            result = encrypt_binary(
                os.path.join(BASE_DIR, "build", "orbital-relay"),
                output,
                block_size=64,
                text_size=4096,
            )
            assert result["num_blocks"] > 0
            assert result["block_size"] == 64
            assert os.path.getsize(output) > 0
        finally:
            self._clean(output)

    def test_encrypt_with_seed(self, tmp_path):
        output = str(tmp_path / "test_enc_seeded")
        self._clean(output)
        try:
            seed = bytes.fromhex("ab" * 32)
            result = encrypt_binary(
                os.path.join(BASE_DIR, "build", "orbital-relay"),
                output,
                seed=seed,
                text_size=4096,
            )
            assert result["seed"] == "ab" * 32
        finally:
            self._clean(output)

    def test_encrypt_per_block(self, tmp_path):
        output = str(tmp_path / "test_enc_pb")
        self._clean(output)
        try:
            result = encrypt_binary_per_block(
                os.path.join(BASE_DIR, "build", "orbital-relay"),
                output,
                block_size=128,
                text_size=4096,
            )
            assert result["num_blocks"] > 0
        finally:
            self._clean(output)

    def test_bulk_mode_false_dispatches_per_block(self, tmp_path, monkeypatch):
        # LA-004 regression pin: encrypt_binary(bulk_mode=False) must invoke
        # the documented per-block path with the caller's parameters forwarded,
        # not silently substitute bulk mode.  (Per-block output embeds random
        # nonces, so the pin asserts the dispatch itself rather than bytes.)
        import encrypt.encrypt as enc_mod
        calls = []
        real = enc_mod.encrypt_binary_per_block

        def spy(*args, **kwargs):
            calls.append((args, kwargs))
            return real(*args, **kwargs)

        monkeypatch.setattr(enc_mod, "encrypt_binary_per_block", spy)
        relay = os.path.join(BASE_DIR, "build", "orbital-relay")
        output = str(tmp_path / "pb_dispatched")
        self._clean(output)
        try:
            seed = bytes.fromhex("cd" * 32)
            result = encrypt_binary(
                relay, output, seed=seed, block_size=128,
                text_size=4096, bulk_mode=False)
            assert len(calls) == 1, "per-block path was not dispatched"
            _args, kwargs = calls[0]
            assert kwargs["seed"] == seed
            assert kwargs["block_size"] == 128
            assert kwargs["text_size"] == 4096
            assert result["num_blocks"] > 0
        finally:
            self._clean(output)

    def test_bulk_mode_false_rejects_bulk_only_features(self, tmp_path):
        # LA-004: features the per-block path cannot implement must fail
        # closed, never be silently dropped.
        relay = os.path.join(BASE_DIR, "build", "orbital-relay")
        output = str(tmp_path / "pb_reject")
        self._clean(output)
        try:
            with pytest.raises(ValueError, match="encrypt_rodata"):
                encrypt_binary(relay, output, text_size=4096,
                               bulk_mode=False, encrypt_rodata=True)
            with pytest.raises(ValueError, match="enable_exec_guard"):
                encrypt_binary(relay, output, text_size=4096,
                               bulk_mode=False, enable_exec_guard=True)
        finally:
            self._clean(output)


def test_elf_parser_fails_closed_on_truncated_section_table():
    # LA-002 regression pin: a truncated header table must raise, never
    # silently yield a partial sections/segments list that downstream binary
    # rewriting would misread as legitimate absence.
    import struct
    from encrypt.elf import ELFParser

    data = bytearray(256)
    data[:4] = b"\x7fELF"
    data[4] = 2  # ELFCLASS64
    data[5] = 1  # little-endian
    struct.pack_into("<H", data, 16, 2)
    struct.pack_into("<H", data, 18, 0x3E)
    struct.pack_into("<I", data, 20, 1)
    struct.pack_into("<Q", data, 40, 200)   # e_shoff near end of file
    struct.pack_into("<H", data, 52, 64)
    struct.pack_into("<H", data, 58, 64)    # e_shentsize
    struct.pack_into("<H", data, 60, 5)     # e_shnum=5 -> 200+320 > 256
    with pytest.raises(ValueError, match="truncated ELF"):
        ELFParser(bytes(data))


def test_elf_parser_fails_closed_on_truncated_program_table():
    import struct
    from encrypt.elf import ELFParser

    data = bytearray(256)
    data[:4] = b"\x7fELF"
    data[4] = 2
    data[5] = 1
    struct.pack_into("<H", data, 16, 2)
    struct.pack_into("<H", data, 18, 0x3E)
    struct.pack_into("<I", data, 20, 1)
    struct.pack_into("<Q", data, 32, 200)   # e_phoff near end of file
    struct.pack_into("<H", data, 52, 64)
    struct.pack_into("<H", data, 54, 56)    # e_phentsize
    struct.pack_into("<H", data, 56, 4)     # e_phnum=4 -> 200+224 > 256
    with pytest.raises(ValueError, match="truncated ELF"):
        ELFParser(bytes(data))


def test_binary_encrypt_decrypt_roundtrip():
    """Encrypt a binary blob and decrypt it back via container, verifying integrity."""
    from encrypt.container import pack_bytes, unpack_bytes

    payload = b"\x01\x02\x03\x04" * 256  # 1KB test payload
    key = b"K" * 32

    container = pack_bytes(payload, key)
    assert len(container) > 0, "Container not created"

    result = unpack_bytes(container, key)
    assert result == payload, "Binary round-trip mismatch"


# The in-process legacy shellcode execution tests were removed with the
# unauthenticated masked-keystream format.  End-to-end AEAD execution,
# tamper, wrong-key, and memory-hygiene coverage lives in
# tests/test_aead_migration.py and tests/test_crypto_chacha20poly1305.py.


@pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc not available")
def test_encrypt_binary_runs(tmp_path):
    """A bulk-encrypted ELF must still run and produce the original output."""
    src = tmp_path / "hello.c"
    src.write_text('#include <stdio.h>\n'
                   'int main(void) { puts("encrypted-ok"); return 7; }\n')
    exe = tmp_path / "hello"
    subprocess.run(["gcc", "-O0", "-o", str(exe), str(src)], check=True)
    out = tmp_path / "hello.enc"
    result = encrypt_binary(str(exe), str(out), block_size=64)
    assert os.path.exists(result["key_file"])
    assert os.path.getsize(result["key_file"]) == 32
    assert (os.stat(result["key_file"]).st_mode & 0o777) == 0o600
    assert "runtime key" in result["confidentiality"]
    run = subprocess.run([str(out)], capture_output=True, text=True)
    assert run.returncode == 7
    assert "encrypted-ok" in run.stdout


@pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc not available")
def test_encrypt_binary_fails_closed_without_the_key_file(tmp_path):
    """The runtime key is required; removing it must not decrypt."""
    src = tmp_path / "hello.c"
    src.write_text('int main(void) { return 7; }\n')
    exe = tmp_path / "hello"
    subprocess.run(["gcc", "-O0", "-o", str(exe), str(src)], check=True)
    out = tmp_path / "hello.enc"
    result = encrypt_binary(str(exe), str(out), block_size=64)
    os.unlink(result["key_file"])
    run = subprocess.run([str(out)], capture_output=True, text=True)
    assert run.returncode != 7
