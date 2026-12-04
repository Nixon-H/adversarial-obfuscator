"""Reconstructed NXS1 stream-envelope semantics from artifact.py.

Static reading of artifact.py `_xor_decrypt` (lines 1248-1263) establishes:

    if data[:4] == b"NXS1":
        nonce = data[4:20]
        ct    = data[20:]
        block_i = SHA256(key + nonce + i.to_bytes(8, "big"))
        plaintext = ct XOR (block_0 || block_1 || ...)[:len(ct)]

`keystream(seed, n)` below takes seed = key || nonce, so it reproduces the
same SHA-256 counter stream.  `seal(data, nonce)` is the inverse envelope.

BASE_KEY is the key after the XOR-share recombination and the build-id mask,
BEFORE the licence/customer mask and the optional operator-shard mask.  The
artefact is licence-bound (_NX_CUSTOMER_SALT is empty and
_NX_LICENCE_BOUND is true), so the actual sealing key is
BASE_KEY XOR SHA256(b"nx-customer:" + token_key_material) and possibly
BASE_KEY XOR SHA256(operator material).  The token material is not present in
this workspace, so seal() with BASE_KEY is only exact for a build with no
customer/operator mask.  This file is therefore a semantic reconstruction,
not a working decryption of this particular artefact.
"""
import hashlib

BUILD_ID = b"48d0bf76d0c811e6"
BASE_KEY = bytes.fromhex("b9708753e6f908f6ed4a613af6df7a359c6c633673b5d8e5b0cc11abe0019596")
 # Verified: _BLOB_S0 XOR _BLOB_S1 XOR repeating SHA256(BUILD_ID)

def keystream(seed, n):
    """SHA256(seed + big-endian-64-bit counter), truncated to n bytes.

    Pass seed = key + nonce to match the NXS1 envelope (nonce is 16 bytes).
    """
    if n < 0:
        raise ValueError("n must be non-negative")
    out = bytearray()
    ctr = 0
    seed = bytes(seed)
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])

def seal(data, nonce):
    """Return b"NXS1" + nonce + XOR(data, keystream(BASE_KEY + nonce, len(data)))."""
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("NXS1 nonce must be 16 bytes")
    data = bytes(data)
    ks = keystream(BASE_KEY + nonce, len(data))
    return b"NXS1" + nonce + bytes(a ^ b for a, b in zip(data, ks))

def unseal(envelope, key=None):
    """Inverse of seal(), allowing the real licence-derived key to be supplied."""
    envelope = bytes(envelope)
    if envelope[:4] != b"NXS1":
        raise ValueError("bad NXS1 magic")
    nonce, ct = envelope[4:20], envelope[20:]
    k = BASE_KEY if key is None else bytes(key)
    ks = keystream(k + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
