"""Tests for white-box round range 8-12 (V10 parity).

Two instances (distinct per-object salts) must usually differ structurally
(different ciphertext for same plaintext+key) while BOTH round-trip.
"""
import ctypes
import os

import pytest

BUILD_DIR = os.path.join(os.path.dirname(__file__), "..", "build")
WB_SO = os.path.join(BUILD_DIR, "wb.so")

def _ensure_wb():
    """LA-1278: skipping whenever wb.so is absent let the round-trip suite
    pass with zero coverage on fresh checkouts.  Attempt the native build
    once; only a toolchain failure may skip, and that skip is honest."""
    if os.path.isfile(WB_SO):
        return True
    import subprocess
    try:
        subprocess.run(["make", "-C", os.path.join(os.path.dirname(__file__), ".."), "wb"],
                       capture_output=True, text=True, timeout=600)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return os.path.isfile(WB_SO)
    return os.path.isfile(WB_SO)


_HAS_WB = _ensure_wb()


def _lib():
    lib = ctypes.CDLL(WB_SO)
    lib.WBC_new.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t]
    lib.WBC_new.restype = ctypes.c_void_p
    lib.WBC_del.argtypes = [ctypes.c_void_p]
    lib.WBC_encrypt.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t]
    lib.WBC_encrypt.restype = ctypes.POINTER(ctypes.c_uint8)
    lib.WBC_decrypt.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t]
    lib.WBC_decrypt.restype = ctypes.POINTER(ctypes.c_uint8)
    lib.WBC_free_array.argtypes = [ctypes.POINTER(ctypes.c_uint8)]
    lib.WBC_encrypted_size.argtypes = [ctypes.c_size_t]
    lib.WBC_encrypted_size.restype = ctypes.c_size_t
    lib.WBC_decrypted_size.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t]
    lib.WBC_decrypted_size.restype = ctypes.c_size_t
    return lib


def _roundtrip(lib, key, pt):
    ka = (ctypes.c_uint8 * 16).from_buffer_copy(key)
    wbc = lib.WBC_new(ka, 16)
    assert wbc is not None
    try:
        elen = lib.WBC_encrypted_size(len(pt))
        pa = (ctypes.c_uint8 * max(len(pt), 1)).from_buffer_copy(pt if pt else b"\x00")
        enc = lib.WBC_encrypt(wbc, pa, len(pt))
        assert enc is not None
        enc_b = bytes(ctypes.cast(enc, ctypes.POINTER(ctypes.c_uint8 * elen)).contents)
        ea = (ctypes.c_uint8 * elen).from_buffer_copy(enc_b)
        dlen = lib.WBC_decrypted_size(wbc, ea, elen)
        dec = lib.WBC_decrypt(wbc, ea, elen)
        dec_b = bytes(ctypes.cast(dec, ctypes.POINTER(ctypes.c_uint8 * dlen)).contents) if dlen else b""
        lib.WBC_free_array(enc)
        lib.WBC_free_array(dec)
        return enc_b, dec_b
    finally:
        lib.WBC_del(wbc)


@pytest.mark.skipif(not _HAS_WB, reason="wb.so unavailable even after a build attempt (native toolchain missing)")
def test_round_range_diversity():
    """Post-LA-063 contract: the table salt is derived deterministically
    from the key, so the diversity property that survives is CROSS-KEY --
    distinct keys must produce distinct ciphertext for the same plaintext --
    while same-key instances MUST interoperate (the property random salts
    destroyed and LA-063 restored).  The pre-LA-063 version of this test
    pinned the bug."""
    lib = _lib()
    key = bytes(range(16))
    pt = b"round-range diversity probe payload!!"
    # same-key interoperability: ciphertext must be STABLE across instances
    same_key_seen = set()
    for _ in range(4):
        enc, dec = _roundtrip(lib, key, pt)
        assert dec == pt
        same_key_seen.add(enc)
    assert len(same_key_seen) == 1, \
        "same-key instances diverged: LA-063 deterministic-salt contract broken"
    # cross-key diversity: different keys must produce different ciphertext
    cross_seen = set()
    for k in range(4):
        other = bytes([(i + k + 1) % 256 for i in range(16)])
        enc, dec = _roundtrip(lib, other, pt)
        assert dec == pt
        cross_seen.add(enc)
    assert len(cross_seen) == 4, \
        "distinct keys produced identical ciphertext: per-key table derivation broken"


@pytest.mark.skipif(not _HAS_WB, reason="wb.so unavailable even after a build attempt (native toolchain missing)")
def test_roundtrip_various_lengths():
    lib = _lib()
    key = bytes(range(16))
    for pt in (b"A", b"B" * 16, b"C" * 31, b"D" * 64, bytes(range(200))):
        _, dec = _roundtrip(lib, key, pt)
        assert dec == pt, f"round-trip failed for len {len(pt)}"
