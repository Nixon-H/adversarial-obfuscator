"""Reconstructed stream-envelope primitives for the protected artifact.

Provenance: reconstructed statically from artifact.py's _xor_decrypt (NXS1
envelope), _nx_hwid_unlock, and the split-bootstrap key derivation. The native
payload itself is HWID-sealed behind a redacted secret and was not available,
so these primitives mirror the loader's documented scheme.

NXS1 envelope : b"NXS1" || nonce[16] || ciphertext
keystream     : SHA256(key || nonce || counter_uint64_BE) concatenated
cipher        : plaintext XOR keystream
"""
import hashlib

# Effective key = split-bootstrap 2-of-3 Shamir(HEAD, TRAIL) -> raw XOR sha256("ba195e77341b702d")
KEY = bytes.fromhex('11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7')


def keystream(seed, n, nonce=b""):
    """Return n bytes of the SHA-256 counter keystream: SHA256(seed||nonce||ctr_be8)."""
    seed = bytes(seed)
    nonce = bytes(nonce)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + nonce + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=KEY):
    """NXS1 seal: data XOR SHA256-CTR keystream keyed by key and nonce."""
    data = bytes(data)
    ks = keystream(key, len(data), nonce)
    return bytes(a ^ b for a, b in zip(data, ks))


def unseal(data, nonce, key=KEY):
    """Inverse of seal (XOR is symmetric)."""
    return seal(data, nonce, key)


def wrap(data, nonce, key=KEY):
    """Full NXS1 envelope: magic + nonce + sealed body."""
    return b"NXS1" + bytes(nonce) + seal(data, nonce, key)


def unwrap(blob, key=KEY):
    """Open an NXS1 envelope produced by wrap()."""
    if bytes(blob[:4]) == b"NXS1":
        nonce = bytes(blob[4:20])
        body = bytes(blob[20:])
    else:
        nonce = b""
        body = bytes(blob)
    return seal(body, nonce, key)
