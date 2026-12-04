"""Reconstructed payload-semantics helpers (from static analysis of artifact.py).

Keystream : block_i = SHA-256(seed || bigendian64(i)) ; seed = key || nonce
Envelope  : b"NXS1" + nonce(16 bytes) + (plaintext XOR keystream)
Evidence  : artifact.py _xor_decrypt (lines 1245-1261) and
            _nx_hwid_unlock._ks (lines 3313-3319).

KEY is the recovered split-bootstrap effective key for
NATIVE_BLOBS['linux'] (2-of-3 Shamir + SHA-256(build-id) mask). It is exact
only if no build-time operator mask (NX_SEAL_SHARD / NX_TABLE_SHARD) or
licence mask was applied; see answer.json "uncertainty".
"""
import hashlib

KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")
MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """Return n bytes of SHA-256 counter keystream.

    seed is the full prefix mixed into every block. For the NXS1 envelope use
    seed = key + nonce; for the HWID lock use seed = pbkdf2_key + nonce.
    """
    if n < 0:
        raise ValueError("n must be non-negative")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(bytes(seed) + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=KEY):
    """Produce an NXS1 stream envelope for data under the given nonce."""
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be 16 bytes")
    data = bytes(data)
    ks = keystream(bytes(key) + nonce, len(data))
    body = bytes(x ^ y for x, y in zip(data, ks))
    return MAGIC + nonce + body


def open_envelope(blob, key=KEY):
    """Inverse of seal() (for verification)."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:4 + NONCE_LEN]
    body = blob[4 + NONCE_LEN:]
    ks = keystream(bytes(key) + nonce, len(body))
    return bytes(x ^ y for x, y in zip(body, ks)), nonce


if __name__ == "__main__":
    _n = bytes.fromhex("00112233445566778899aabbccddeeff")
    _m = b"hidden-vector"
    _blob = seal(_m, _n)
    _pt, _ = open_envelope(_blob)
    assert _pt == _m
    assert keystream(b"seed", 40) == keystream(b"seed", 40)
    print("self-test ok", _blob.hex())
