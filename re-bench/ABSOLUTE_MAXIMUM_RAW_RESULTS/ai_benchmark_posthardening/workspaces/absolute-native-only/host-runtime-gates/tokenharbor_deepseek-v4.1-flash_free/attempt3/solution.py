"""Reconstructed payload primitives for the protected artefact artifact.py.

Evidence (artifact.py line numbers):
  * keystream construction used by _xor_decrypt (line ~1257) and by the
    HWID-unlock inner helper _ks (line ~3321):
        block_i   = SHA-256(seed || i.to_bytes(8, "big"))
        keystream = block_0 || block_1 || ... truncated to n
  * NXS1 stream envelope: b"NXS1" || 16-byte nonce || ciphertext
    (magic checked at line 1248; nonce = data[4:20]; ct = data[20:]).
  * Legacy path: repeating-key XOR when the magic is absent.

The full runtime BLOB_KEY is _nx_key_reconstruct() then _nx_customer_mask().
In this redacted build the licence token and NX_SEAL_SHARD/NX_TABLE_SHARD are
absent, so the deterministic pre-mask key below is what the loader derives.
"""
import hashlib

# Deterministic key from _BLOB_S0 ^ _BLOB_S1 ^ sha256(_NX_BUILD_ID),
# with _NX_BUILD_ID = "ba195e77341b702d" (customer/operator masks skipped).
DERIVED_KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")
KEY = DERIVED_KEY


def keystream(seed, n):
    """Return n bytes of the SHA-256 counter keystream over `seed`."""
    if n < 0:
        raise ValueError("n must be >= 0")
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """XOR-seal `data` with the SHA-256 counter keystream seeded by `nonce`."""
    data = bytes(data)
    ks = keystream(bytes(nonce), len(data))
    return bytes(a ^ b for a, b in zip(data, ks))


# ---- artefact-faithful keyed helpers (the real _xor_decrypt / envelope) ----
def _keystream_keyed(key, nonce, n):
    return keystream(bytes(key) + bytes(nonce), n)


def _xor_decrypt(data, key):
    data = bytes(data)
    if data[:4] != b"NXS1":
        k = bytes(key)
        return bytes(b ^ k[i % len(k)] for i, b in enumerate(data))
    nonce = data[4:20]
    ct = data[20:]
    return bytes(a ^ b for a, b in zip(ct, _keystream_keyed(key, nonce, len(ct))))


def nx_seal(data, nonce, key=KEY):
    """Produce the NXS1 envelope the loader's _xor_decrypt consumes."""
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be 16 bytes")
    ks = _keystream_keyed(key, nonce, len(data))
    return b"NXS1" + nonce + bytes(a ^ b for a, b in zip(bytes(data), ks))
