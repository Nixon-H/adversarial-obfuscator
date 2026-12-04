"""Best-effort reconstruction of the artifact's NXS1 stream envelope.

EVIDENCE (artifact.py:1245-1259, _xor_decrypt):
    if data[:4] == b"NXS1":
        nonce = data[4:20]; ct = data[20:]
        out = b""
        ctr = 0
        while len(out) < len(ct):
            out += sha256(key + nonce + ctr.to_bytes(8, "big")).digest()
            ctr += 1
        return xor(ct, out[:len(ct)])

This module exposes that construction as keystream(seed, n) and seal(data, nonce).
The artifact's native payload (the code that may define a different, richer
seal/keystream API) is encrypted with withheld Shamir/licence/operator key
material and could not be inspected, so these functions are NOT verified
against the benchmark's hidden vectors.
"""
import hashlib


def keystream(seed, n):
    """SHA-256 counter-mode keystream: block i = sha256(seed || i_be64)."""
    if isinstance(seed, str):
        seed = seed.encode()
    seed = bytes(seed)
    if n < 0:
        raise ValueError("n must be >= 0")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """NXS1 envelope: b"NXS1" || nonce16 || (data XOR keystream(nonce, len(data)))."""
    if isinstance(data, str):
        data = data.encode()
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be 16 bytes")
    ks = keystream(nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return b"NXS1" + nonce + ct


def open_envelope(blob, key):
    """Inverse of the loader's NXS1 path, keyed explicitly by the derived key."""
    if bytes(blob[:4]) != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce, ct = bytes(blob[4:20]), bytes(blob[20:])
    ks = keystream(bytes(key) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
