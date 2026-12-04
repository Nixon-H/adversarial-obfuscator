"""Reconstructed cipher semantics from artifact.py.

Effective payload key recovered from the split-bootstrap chain:
    KEY = SHA256(b"ba195e77341b702d") XOR shamir_2of3_GF251(HEAD, TRAIL)
The artefact's content envelope (NXS1) is a SHA-256 counter stream:
    keystream_i = SHA256(key || nonce || counter_be8)
    ciphertext  = plaintext XOR keystream
This module exposes that construction as keystream(seed, n) and
seal(data, nonce).  (Loader-side `_xor_decrypt` and the HWID `_ks`
helper are the same primitive with the nonce folded into `seed`.)

NOTE: the native module itself is additionally HWID-sealed with a
redacted static HWID, so its plaintext/payload semantics could not be
recovered; this file faithfully reproduces the loader-observable cipher.
"""
import hashlib

# _NX_EFF_KEY recovered from _nx_sb_activate() + _nx_customer_mask() (identity mask).
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")


def keystream(seed, n):
    """Emit `n` bytes of SHA-256 counter keystream: SHA256(seed || ctr_be8)."""
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out += hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest()
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """NXS1 seal/open: XOR data with the stream keyed by KEY and nonce."""
    data = bytes(data)
    stream = keystream(KEY + bytes(nonce), len(data))
    return bytes(a ^ b for a, b in zip(data, stream))
