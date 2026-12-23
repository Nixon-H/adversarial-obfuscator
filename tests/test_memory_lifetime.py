"""Memory-lifetime invariants for mutable key/plaintext handling."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obfuscator.core.pipeline import generate_hybrid_loader_script  # noqa: E402

_BLANKS = {"windows": "", "linux": "", "darwin": "", "android": ""}


def _loader():
    src, _b, _f = generate_hybrid_loader_script(
        dict(_BLANKS), b"", "11" * 32, build_id="mem-life",
        identity_gate=False, self_check=False, section_split=True)
    return src


def test_effective_key_is_mutable_and_mlock_is_attempted_before_use():
    src = _loader()
    key_mut = src.index("_key = bytearray(_b ^ _mask")
    cust = src.index("_key = _nx_customer_mask(_key)", key_mut)
    pin = src.index("_nx_mlock(_key)", cust)
    assign = src.index("BLOB_KEY = _nx_key_reconstruct()")
    xor_use = src.index("_xor_decrypt(data, key):")
    assert key_mut < cust < pin < assign < xor_use


def test_xor_stream_decrypt_returns_mutable_plaintext_without_full_keystream_copy():
    src = _loader()
    ns = {"__name__": "xor_mem_probe"}
    exec(compile(src.replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"),
                 "<xor_mem_probe>", "exec"), ns)
    key = bytearray(b"k" * 32)
    plain = b"plaintext-memory-lifetime" * 20
    nonce = b"n" * 16
    ct = bytearray()
    pos = 0
    ctr = 0
    while pos < len(plain):
        block = hashlib.sha256(bytes(key) + nonce + ctr.to_bytes(8, "big")).digest()
        take = min(32, len(plain) - pos)
        ct.extend(plain[pos + i] ^ block[i] for i in range(take))
        pos += take
        ctr += 1
    env = b"NXS1" + nonce + bytes(ct)
    out = ns["_xor_decrypt"](env, key)
    assert isinstance(out, bytearray)
    assert bytes(out) == plain
    assert "return bytes(_c ^ _k" not in src
    assert "_out.extend(_nx_sh.sha256" not in src


def test_native_module_decrypts_once_and_native_only_zeroizes_key_before_dlopen():
    src = _loader()
    assert src.count("_plain = _xor_decrypt(_cand, _NX_EFF_KEY)") == 1
    assert "bytearray(_xor_decrypt(encrypted_blob, _NX_EFF_KEY))" not in src
    plaintext_ready = src.index("_nx_mlock(blob_data)")
    zero = src.index("_nx_zeroize_key_material()", plaintext_ready)
    dlopen = src.index("_nx_enf = _ct_loader.CDLL(path)")
    assert plaintext_ready < zero < dlopen
    assert "_nx_zeroize_key_material()\n            _nx_wipe(blob_data)" in src


def test_hwid_unlock_uses_in_place_mutable_ciphertext_and_zeroizes_pbkdf_key():
    src = _loader()
    assert "_enc = bytearray.fromhex(_pack[\"data\"])" in src
    assert "_enc[_pos + _bi] ^= _block[_bi]" in src
    assert "_key[_zi] = 0" in src
    assert "_auth[_zi] = 0" in src
    assert "bytes(_b ^ _ks" not in src


def test_emitted_xor_decrypt_rejects_short_nxs1_envelope():
    """A truncated NXS1 envelope must raise, not allocate a negative buffer."""
    src = _loader()
    ns = {"__name__": "xor_short_probe"}
    exec(compile(src.replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"),
                 "<xor_short_probe>", "exec"), ns)
    for bad in (b"NXS1", b"NXS1" + b"\x00" * 6, b"NXS1" + b"\x00" * 15):
        try:
            ns["_xor_decrypt"](bad, b"k" * 32)
            raise AssertionError("short NXS1 envelope accepted: %r" % (bad,))
        except ValueError as exc:
            assert "truncated" in str(exc)


def test_emitted_xor_decrypt_rejects_non_32_byte_nxs1_key():
    src = _loader()
    ns = {"__name__": "xor_keylen_probe"}
    exec(compile(src.replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"),
                 "<xor_keylen_probe>", "exec"), ns)
    env = b"NXS1" + b"n" * 16 + b"ciphertext"
    for bad in (b"", b"short", b"k" * 33):
        try:
            ns["_xor_decrypt"](env, bad)
            raise AssertionError("non-32-byte NXS1 key accepted: %r" % (bad,))
        except ValueError as exc:
            assert "32 bytes" in str(exc)
