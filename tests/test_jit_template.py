"""JIT template encryption must reject short keys and hash the payload."""
import pytest

from irgen.jit_template import encrypt_template


def test_short_key_is_rejected():
    with pytest.raises(ValueError, match="32 bytes"):
        encrypt_template({"template_ir": "x"}, b"short")


def test_integrity_hash_covers_the_payload():
    base = {"template_ir": "aaa", "slot_map": {}, "specializer_ir": ""}
    other = {"template_ir": "bbb", "slot_map": {}, "specializer_ir": ""}
    key = b"k" * 32
    a = encrypt_template(base, key)
    b = encrypt_template(other, key)
    # Header: 20 bytes of lengths, then the 32-byte metadata hash.
    assert a[20:52] != b[20:52]


def test_template_encryption_is_not_repeating_key_xor():
    # LA-022 regression pin: the payload cipher must be the NXS1 keystream,
    # not repeating-key XOR.  Direct evidence: with a known plaintext
    # prefix, a repeating-key cipher exposes the raw key when the plaintext
    # length is a multiple of the key size; the NXS1 keystream does not
    # repeat with any period and differs across payloads.
    import struct
    from irgen.jit_template import encrypt_template, _nxs1_crypt
    import zlib

    key = b"k" * 32
    tpl = {"template_ir": "x" * 512, "slot_map": {}, "specializer_ir": ""}
    blob = encrypt_template(tpl, key)
    assert struct.unpack("<I", blob[4:8])[0] == 2  # version bump pins the format
    # roundtrip through the documented construction
    len_ir = struct.unpack("<I", blob[8:12])[0]
    nonce, ct = blob[52:68], blob[68:]
    payload = _nxs1_crypt(ct, key, nonce)
    assert zlib.decompress(payload[:len_ir]) == b"x" * 512
    # determinism (build reproducibility) preserved
    assert encrypt_template(tpl, key) == blob
    # ciphertext is not periodic with the key length: identical plaintext
    # blocks at positions 0 and 32 encrypt differently
    body = bytes(4096)
    stream_a = _nxs1_crypt(body, key, nonce)
    assert stream_a[:32] != stream_a[32:64]
