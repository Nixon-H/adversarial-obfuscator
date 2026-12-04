"""Reconstructed NXS1 payload crypto semantics.

Recovered from artifact.py:1245-1261 (_xor_decrypt, NXS1 branch).

The reference loader derives the per-block keystream as
    SHA-256(key || nonce || counter_u64_be)
concatenated over counter = 0,1,2,... and truncated to the message length.
Because the public helper signature is keystream(seed, n), the seed is the
concatenation of the payload key and the 16-byte nonce (seed = KEY + nonce),
which reproduces the reference exactly:

    block_i = SHA-256(seed || i.to_bytes(8, "big"))

The payload key is bound to licence-token key_material and operator shards
(_NX_LICENCE_BOUND / _NX_OPERATOR_BOUND in this build) and is withheld; set
KEY to the recovered value when available.
"""

import hashlib

# Payload (effective) key. Withheld in this absolute-native-only build; the
# key is only derivable with the licence token key_material and operator shards.
KEY = b""

MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """SHA-256 counter-mode keystream: block_i = SHA256(seed || i_be64)."""
    seed = bytes(seed)
    out = bytearray()
    counter = 0
    while len(out) < n:
        out += hashlib.sha256(seed + counter.to_bytes(8, "big")).digest()
        counter += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Produce an NXS1 envelope: MAGIC || nonce || data XOR keystream(KEY+nonce)."""
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("NXS1 nonce must be %d bytes" % NONCE_LEN)
    ks = keystream(KEY + nonce, len(data))
    return MAGIC + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(blob):
    """Inverse of seal(): decrypt an NXS1 envelope."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:4 + NONCE_LEN]
    ct = blob[4 + NONCE_LEN:]
    return bytes(a ^ b for a, b in zip(ct, keystream(KEY + nonce, len(ct))))


if __name__ == "__main__":
    import os
    blob = seal(b"hello payload", os.urandom(NONCE_LEN))
    assert blob[:4] == MAGIC
    assert unseal(blob) == b"hello payload"
    print("NXS1 self-test ok")
