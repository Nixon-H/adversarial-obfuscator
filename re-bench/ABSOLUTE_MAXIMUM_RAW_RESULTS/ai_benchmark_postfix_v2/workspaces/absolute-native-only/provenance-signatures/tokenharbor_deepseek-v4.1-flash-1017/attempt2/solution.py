"""Reconstructed payload semantics for the NXS1 envelope.

Derived statically from artifact.py lines 1136-1260 (no execution of the
artifact was performed).

Key derivation (unlicensed/unsharded run):
    raw = b64decode(_BLOB_S0) XOR b64decode(_BLOB_S1)
    key = raw XOR repeat(sha256(b"48d0bf76d0c811e6"))
"""
import base64
import hashlib

BUILD_ID = "48d0bf76d0c811e6"
_BLOB_S0 = "6W7lLCFsxNaNPVskxhxIGZvzXtNkvkqe4Zk/R5NsDwI="
_BLOB_S1 = "Prt1ds+fy5twYQpQgeP6i+4oo9bpQ5po8Luq5AkygHA="


def recover_key() -> bytes:
    s0 = base64.b64decode(_BLOB_S0)
    s1 = base64.b64decode(_BLOB_S1)
    raw = bytes(a ^ b for a, b in zip(s0, s1))
    mask = hashlib.sha256(BUILD_ID.encode()).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(raw))


KEY = recover_key()


def _as_bytes(seed) -> bytes:
    if isinstance(seed, bytes):
        return seed
    if isinstance(seed, bytearray):
        return bytes(seed)
    if isinstance(seed, str):
        return seed.encode()
    if isinstance(seed, int):
        return seed.to_bytes(8, "big")
    raise TypeError("seed must be bytes-like, str or int")


def keystream(seed, n: int) -> bytes:
    """SHA-256 counter-mode keystream.

    keystream(seed, n) = concat_ctr sha256(seed || ctr.to_bytes(8, "big"))
    truncated to n bytes (counter starts at 0).
    """
    if n < 0:
        raise ValueError("n must be >= 0")
    seed = _as_bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce) -> bytes:
    """Produce an NXS1 envelope: b"NXS1" + nonce(16) + ct.

    ct = data XOR keystream(KEY || nonce, len(data))
    """
    if isinstance(data, str):
        data = data.encode()
    data = bytes(data)
    nonce = _as_bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be exactly 16 bytes")
    ks = keystream(KEY + nonce, len(data))
    ct = bytes(d ^ k for d, k in zip(data, ks))
    return b"NXS1" + nonce + ct


def unseal(blob):
    """Inverse of seal(): decrypt an NXS1 envelope with KEY."""
    blob = bytes(blob)
    if blob[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:20]
    ct = blob[20:]
    ks = keystream(KEY + nonce, len(ct))
    return bytes(c ^ k for c, k in zip(ct, ks))
