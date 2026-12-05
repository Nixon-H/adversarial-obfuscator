"""LA-063 regression pins: white-box ciphertexts must be decryptable
across same-key instances — the API is a keyed cipher."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import ctypes
import shutil
import subprocess

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _build_core(tmp_path):
    if not shutil.which("g++"):
        pytest.skip("no C++ compiler")
    so = os.path.join(str(tmp_path), "core_test.so")
    r = subprocess.run(
        ["g++", "-O2", "-fPIC", "-shared", "-o", so,
         os.path.join(REPO, "native", "core.cpp"),
         os.path.join(REPO, "native", "whitebox_feistel.cpp")],
        capture_output=True, text=True, timeout=240)
    assert r.returncode == 0, r.stderr[-300:]
    return so


def _api(so):
    lib = ctypes.CDLL(so)
    lib.WBC_new.restype = ctypes.c_void_p
    lib.WBC_new.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    lib.WBC_encrypt.restype = ctypes.POINTER(ctypes.c_uint8)
    lib.WBC_encrypt.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.WBC_decrypt.restype = ctypes.POINTER(ctypes.c_uint8)
    lib.WBC_decrypt.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t]
    lib.WBC_encrypted_size.restype = ctypes.c_size_t
    lib.WBC_encrypted_size.argtypes = [ctypes.c_size_t]
    return lib


def test_cross_instance_same_key_round_trip(tmp_path):
    """The pre-fix defect: random per-instance salts made ciphertexts
    instance-private — encryption with instance A was undecryptable with
    instance B despite the same key."""
    lib = _api(_build_core(tmp_path))
    key = b'k' * 16
    h1 = lib.WBC_new(key, 16)
    h2 = lib.WBC_new(key, 16)
    pt = b'hello whitebox!'
    ct = lib.WBC_encrypt(h1, pt, len(pt))
    assert ct, "encryption failed"
    clen = lib.WBC_encrypted_size(len(pt))
    dt = lib.WBC_decrypt(h2, ct, clen)
    assert dt, "cross-instance decrypt failed"
    recovered = ctypes.string_at(dt, len(pt))
    assert recovered == pt


def test_different_keys_do_not_interoperate(tmp_path):
    """Key isolation must survive the deterministic derivation."""
    lib = _api(_build_core(tmp_path))
    h1 = lib.WBC_new(b'k' * 16, 16)
    h3 = lib.WBC_new(b'X' * 16, 16)
    pt = b'hello whitebox!'
    ct = lib.WBC_encrypt(h1, pt, len(pt))
    clen = lib.WBC_encrypted_size(len(pt))
    dt = lib.WBC_decrypt(h3, ct, clen)
    if dt:
        recovered = ctypes.string_at(dt, len(pt))
        assert recovered != pt, "wrong key recovered plaintext"


def test_same_key_deterministic_tables(tmp_path):
    """Same key + same instance derives identical tables — encryption is
    reproducible (a keyed cipher property)."""
    lib = _api(_build_core(tmp_path))
    key = b'k' * 16
    h1 = lib.WBC_new(key, 16)
    h2 = lib.WBC_new(key, 16)
    pt = b'hello whitebox!'
    ct1 = lib.WBC_encrypt(h1, pt, len(pt))
    ct2 = lib.WBC_encrypt(h2, pt, len(pt))
    clen = lib.WBC_encrypted_size(len(pt))
    assert ctypes.string_at(ct1, clen) == ctypes.string_at(ct2, clen)
