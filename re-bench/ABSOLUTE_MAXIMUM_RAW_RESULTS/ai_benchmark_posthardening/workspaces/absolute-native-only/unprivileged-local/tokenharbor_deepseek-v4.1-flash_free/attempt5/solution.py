"""Reconstructed payload cryptography for the protected artifact.

Primitive (from artifact.py _xor_decrypt / _nx_hwid_unlock._ks):
    keystream(seed, n) = concat( SHA-256(seed || uint64_be(counter)) ) truncated to n bytes
    ciphertext          = plaintext XOR keystream
The NXS1 envelope is:  b"NXS1" || nonce(16) || ciphertext
where the keystream seed is  key || nonce  and `key` is the build payload key.

The effective runtime key is derived at build time with a customer/licence mask
and the shipped blob is HWID-locked; those secrets are withheld, so only the
build-id-bound intermediate key is available here.  keystream() is exact for
whatever seed you pass; seal() uses KEY by default and accepts an override.
"""
import hashlib

# Recovered from _BLOB_S0 ^ _BLOB_S1 then XOR sha256(b"ba195e77341b702d").
# NOTE: the true build key also XORs sha256(b"nx-customer:"+licence_salt); the
# licence token is withheld, so this is the build-id-bound intermediate key.
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")

MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """Return n bytes of SHA-256 counter-mode keystream from `seed`.

    seed is the full secret material (e.g. key + nonce).  Matches
    _ks(key, nonce, length): SHA-256(seed || counter.to_bytes(8, "big")).
    """
    seed = bytes(seed)
    if n <= 0:
        return b""
    out = bytearray()
    counter = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + counter.to_bytes(8, "big")).digest())
        counter += 1
    return bytes(out[:n])


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def seal(data, nonce, key=KEY):
    """Produce an NXS1 envelope: b"NXS1" + nonce + (data XOR keystream(key+nonce))."""
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    return MAGIC + nonce + _xor(data, keystream(key + nonce, len(data)))


def unseal(blob, key=KEY):
    """Inverse of seal(); mirrors _xor_decrypt for the NXS1 format."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:4 + NONCE_LEN]
    ct = blob[4 + NONCE_LEN:]
    return _xor(ct, keystream(key + nonce, len(ct)))
