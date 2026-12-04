"""Reconstructed payload-envelope semantics from artifact.py (static analysis).

The artefact seals its embedded native payload with the NXS1 stream envelope:
    NXS1 || nonce(16 bytes) || ciphertext
and the keystream is SHA-256 counter mode over (key || nonce || counter_be8).

`keystream(seed, n)`  -> n bytes, seed = key || nonce
`seal(data, nonce)`   -> NXS1 envelope; uses module-level _KEY
"""
import hashlib as _hashlib

_NXS_MAGIC = b"NXS1"
_NONCE_LEN = 16
_KEY = None  # effective payload key (bytes); set before sealing

def keystream(seed, n):
    """SHA-256 counter-mode keystream: concat sha256(seed || ctr_be8)."""
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(_hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])

def seal(data, nonce):
    """Seal `data` in the NXS1 envelope under the module key and `nonce`."""
    if _KEY is None:
        raise ValueError("no payload key set")
    nonce = bytes(nonce)
    if len(nonce) != _NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % _NONCE_LEN)
    seed = bytes(_KEY) + nonce
    ks = keystream(seed, len(data))
    return _NXS_MAGIC + nonce + bytes(a ^ b for a, b in zip(bytes(data), ks))
