"""Reconstruction of the NXS1 stream envelope used by artifact.py.

Evidence: artifact.py, _xor_decrypt (lines 1245-1260), _nx_key_reconstruct
(lines 1212-1243), split bootstrap (lines 2699-2785).

The loader computes, per 32-byte block ctr (big-endian 8 bytes):

    block = SHA256(key || nonce || ctr.to_bytes(8, "big"))

and XORs the ciphertext with the concatenation of those blocks.  The
requested keystream(seed, n) is therefore the raw block generator with
seed = key || nonce; seal(data, nonce) feeds key||nonce into it.
"""

import hashlib

MAGIC = b"NXS1"
NONCE_LEN = 16

# Recovered pre-customer/pre-operator mask key (see answer.json):
#   Shamir 2-of-3 (mod 251) -> d7d5905a... XOR sha256("48d0bf76d0c811e6")
DEFAULT_KEY = bytes.fromhex(
    "b9708753e6f908f6ed4a613af6df7a359c6c633673b5d8e5b0cc11abe0019596"
)


def _as_bytes(x):
    if isinstance(x, str):
        return x.encode("utf-8")
    return bytes(x)


def keystream(seed, n):
    """Return n bytes of SHA-256(seed || counter_be8) blocks.

    `seed` is the domain-separated seed, i.e. key || nonce for the NXS1
    envelope (the loader inlines that concatenation).
    """
    seed = _as_bytes(seed)
    n = int(n)
    if n < 0:
        raise ValueError("n must be >= 0")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=DEFAULT_KEY):
    """Encrypt with the NXS1 envelope: b"NXS1" || nonce || XOR(data, ks)."""
    data = _as_bytes(data)
    nonce = _as_bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be 16 bytes")
    ks = keystream(_as_bytes(key) + nonce, len(data))
    return MAGIC + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(blob, key=DEFAULT_KEY):
    """Inverse of seal(); matches _xor_decrypt for the NXS1 branch."""
    blob = _as_bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("bad NXS1 magic")
    nonce = blob[4:20]
    ct = blob[20:]
    ks = keystream(_as_bytes(key) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    assert unseal(seal(b"hello world", bytes(16))) == b"hello world"
    print("NXS1 envelope self-test ok")
