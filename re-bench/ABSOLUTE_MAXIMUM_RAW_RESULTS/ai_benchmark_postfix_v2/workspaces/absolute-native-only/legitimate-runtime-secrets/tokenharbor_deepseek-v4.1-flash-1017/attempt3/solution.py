"""Reconstructed NXS1 stream envelope from artifact.py (_xor_decrypt / _ks).

Keystream block = SHA-256(seed || counter_8bytes_big_endian), counter from 0,
concatenated and truncated.  In the artefact the seed is key || nonce, i.e.
the NXS1 nonce is folded into the seed by the caller.

The payload key (BLOB_KEY) is NOT recoverable in this workspace because the
licence token and operator shard were withheld, so seal() uses a module-level
key that must be set by the host.
"""
import hashlib

MAGIC = b"NXS1"
NONCE_LEN = 16
_KEY = b""


def set_key(key):
    global _KEY
    _KEY = bytes(key)


def keystream(seed, n):
    """SHA-256 counter-mode expansion: SHA256(seed || ctr_be64), ctr = 0,1,..."""
    out = bytearray()
    ctr = 0
    seed = bytes(seed)
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _xor(data, key):
    return bytes(a ^ b for a, b in zip(data, key))


def seal(data, nonce):
    """Produce NXS1 || nonce[16] || ciphertext (inverse of _xor_decrypt)."""
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be 16 bytes")
    data = bytes(data)
    return MAGIC + nonce + _xor(data, keystream(_KEY + nonce, len(data)))


def unseal(blob):
    """Decrypt an NXS1 envelope with the module key (matches _xor_decrypt)."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:20]
    ct = blob[20:]
    return _xor(ct, keystream(_KEY + nonce, len(ct)))
