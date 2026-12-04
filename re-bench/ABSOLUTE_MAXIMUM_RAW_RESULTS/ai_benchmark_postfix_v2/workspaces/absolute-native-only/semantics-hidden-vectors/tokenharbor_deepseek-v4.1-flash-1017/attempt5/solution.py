"""Reconstructed payload cryptography from artifact.py static analysis.

The loader's NXS1 path (artifact.py _xor_decrypt) is exactly:

    nonce = data[4:20]
    ct    = data[20:]
    stream = SHA256(key + nonce + ctr.to_bytes(8, "big")) blocks
    plain  = ct XOR stream

`keystream(seed, n)` below implements that stream. `seal(data, nonce)` wraps it
in the observed NXS1 envelope with the nonce serving as the seed, since the
requested seal API carries no separate key. See answer.json uncertainty notes.
"""

import hashlib

MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """Return n bytes of SHA256(seed || counter_be64) stream."""
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    seed = bytes(seed)
    if n < 0:
        raise ValueError("n must be non-negative")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(
            hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest()
        )
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Seal data as b'NXS1' + nonce + XOR(data, keystream(nonce, len(data)))."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    if isinstance(nonce, str):
        nonce = nonce.encode("utf-8")
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        nonce = hashlib.sha256(nonce).digest()[:NONCE_LEN]
    ks = keystream(nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return MAGIC + nonce + ct


def open_sealed(blob):
    """Inverse of seal for the NXS1 envelope."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:20]
    ct = blob[20:]
    ks = keystream(nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
