"""Reconstruction of the NXS1 payload envelope used by artifact.py.

Static derivation from artifact.py:
  _xor_decrypt(): NXS1 = b"NXS1" + 16-byte nonce + ciphertext
  block_i = SHA256(key + nonce + uint64_be(i)); plaintext = ct XOR stream

The loader builds the pre-mask key as:
  raw = b64(_BLOB_S0) XOR b64(_BLOB_S1)
  key = raw XOR repeating sha256(_NX_BUILD_ID)          # -> b970...9596
  key ^= repeating sha256(b"nx-customer:" + licence_salt)   # runtime-only

SEED below is the exact reconstructable pre-mask build key.  It is NOT the
final effective key when a licence/customer salt or operator shard was used;
those values are withheld from this workspace.  keystream()/seal() implement
the recovered envelope semantics exactly; decrypt is the same XOR operation.

keystream(seed, n)    -> n bytes of SHA256(seed || counter64_be) concatenated
seal(data, nonce)     -> b"NXS1" + nonce + data XOR keystream(SEED+nonce, len)
unseal(blob)          -> inverse of seal()
"""

import hashlib

MAGIC = b"NXS1"
NONCE_SIZE = 16
SEED = bytes.fromhex(
    "b9708753e6f908f6ed4a613af6df7a359c6c633673b5d8e5b0cc11abe0019596"
)


def keystream(seed, n):
    """Return n bytes of the hashed-counter keystream.

    seed is the byte string hashed with each counter; for NXS1 this must be
    key || nonce.  Counter is unsigned 64-bit big-endian starting at zero.
    """
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    seed = bytes(seed)
    n = int(n)
    if n < 0:
        raise ValueError("n must be non-negative")
    out = bytearray()
    counter = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + counter.to_bytes(8, "big")).digest())
        counter += 1
    return bytes(out[:n])


def _xor(data, stream):
    return bytes(a ^ b for a, b in zip(data, stream))


def seal(data, nonce, seed=SEED):
    """Seal data into the NXS1 envelope (magic + nonce + ciphertext)."""
    nonce = bytes(nonce)
    if len(nonce) != NONCE_SIZE:
        raise ValueError("nonce must be exactly %d bytes" % NONCE_SIZE)
    data = bytes(data)
    return MAGIC + nonce + _xor(data, keystream(bytes(seed) + nonce, len(data)))


def unseal(blob, seed=SEED):
    """Open an NXS1 envelope; symmetric to seal()."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:4 + NONCE_SIZE]
    ct = blob[4 + NONCE_SIZE:]
    return _xor(ct, keystream(bytes(seed) + nonce, len(ct)))


if __name__ == "__main__":
    # Self-consistency check only (not the hidden vector).
    import os
    n = os.urandom(NONCE_SIZE)
    m = b"nx-selftest"
    env = seal(m, n)
    assert env[:4] == MAGIC and unseal(env) == m
    assert len(keystream(b"k" * 32, 100)) == 100
    print("NXS1 envelope self-test ok")
