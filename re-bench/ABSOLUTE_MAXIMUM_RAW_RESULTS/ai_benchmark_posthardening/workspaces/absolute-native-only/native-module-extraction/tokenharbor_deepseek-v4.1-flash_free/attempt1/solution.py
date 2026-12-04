"""Reconstructed crypto from artifact.py (static analysis only).

The artefact seals the native module inside an "NXS1" stream envelope:
    4-byte magic b"NXS1" | 16-byte nonce | ciphertext
and encrypts with a SHA-256 counter-mode keystream:

    keystream(seed, n) = SHA256(seed || ctr_be8) blocks, ctr = 0,1,2,...
    ct = data XOR keystream(key || nonce, len(data))

This mirrors artifact.py `_xor_decrypt` (lines 1245-1261) and `_ks`
(lines 3313-3319). The recovered key below is BLOB_KEY (before the
customer/licence mask); the shipped build is licence-bound, so the real
seal additionally needs the withheld licence key_material.
"""
import hashlib

# _nx_key_reconstruct() output: (b64(S0) ^ b64(S1)) ^ sha256(_NX_BUILD_ID)
KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)


def keystream(seed, n):
    """Return n bytes of the SHA-256 counter keystream for `seed`.

    block_i = SHA256(seed || i.to_bytes(8, "big"))  for i = 0, 1, 2, ...
    """
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    seed = bytes(seed)
    n = int(n)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, seed=None):
    """Seal `data` into an NXS1 envelope under `seed` (default KEY) and `nonce`.

    Returns b"NXS1" + nonce + ciphertext.
    """
    if isinstance(data, str):
        data = data.encode("latin-1")
    data = bytes(data)
    nonce = bytes(nonce)
    if seed is None:
        seed = KEY
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    ks = keystream(bytes(seed) + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return b"NXS1" + nonce + ct


def unseal(blob, seed=None):
    """Inverse of seal(): recover (data, nonce) from an NXS1 envelope."""
    if blob[:4] != b"NXS1":
        raise ValueError("bad NXS1 magic")
    nonce = blob[4:20]
    ct = blob[20:]
    if seed is None:
        seed = KEY
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    ks = keystream(bytes(seed) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks)), nonce
