"""Reconstructed NXS1 keystream/seal used by artifact.py (host-runtime-gates /
absolute-native-only).  Derived from:
  * artifact.py _xor_decrypt():  NXS1 envelope, nonce = data[4:20],
        block = sha256(key + nonce + counter.to_bytes(8,"big")).digest()
  * artifact.py _nx_hwid_unlock()._ks(): the identical SHA-256 counter stream.

Semantics implemented here:
  keystream(seed, n)  -> n bytes of  sha256(seed || counter_uint64_be)
                         (seed is the full per-message seed = key || nonce)
  seal(data, nonce)   -> b"NXS1" + nonce(16) + (data XOR keystream(SEED||nonce, len(data)))

SEED below is the build-id-only key recovered offline.  The shipped artefact
seals with the same key FURTHER masked by the withheld licence token
key_material (and operator shards), so this module reproduces the stream
primitive exactly but not necessarily the exact shipped key.
"""
import base64
import hashlib

_NX_BUILD_ID = "ba195e77341b702d"
_BLOB_S0 = "6c2HOc601Htz0NMWKJk832rODySoFWkD7c3Rryi887I="
_BLOB_S1 = "AeWNPcIF7eO6bQtzpXRxoLcnrM1IbX6apzPZe/jLoS0="


def _reconstruct_build_key():
    s0 = base64.b64decode(_BLOB_S0)
    s1 = base64.b64decode(_BLOB_S1)
    raw = bytes(a ^ b for a, b in zip(s0, s1))
    mask = hashlib.sha256(_NX_BUILD_ID.encode()).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(raw))


SEED = _reconstruct_build_key()

# Build-id-only key recovered offline.  The effective (shipped) key additionally
# folds in the withheld licence key_material via sha256(b"nx-customer:"+salt) and
# any operator-shard mask; those secrets are not present in this workspace.
BUILD_KEY = SEED
NONCE_LEN = 16
MAGIC = b"NXS1"


def keystream(seed, n):
    """SHA-256 counter-mode keystream.

    seed: bytes (per-message seed; callers pass key || nonce).
    n:    number of stream bytes to return.
    """
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Seal data into the NXS1 envelope with a 16-byte nonce.

    Returns b"NXS1" + nonce + ciphertext.
    """
    if isinstance(data, str):
        data = data.encode("utf-8")
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    ks = keystream(BUILD_KEY + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return MAGIC + nonce + ct


def open_sealed(blob, seed=None):
    """Inverse of seal(); same as artifact.py _xor_decrypt for NXS1 input."""
    seed = BUILD_KEY if seed is None else seed
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:4 + NONCE_LEN]
    ct = blob[4 + NONCE_LEN:]
    ks = keystream(seed + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    import os
    nonce = os.urandom(NONCE_LEN)
    msg = b"host-runtime-gates"
    env = seal(msg, nonce)
    assert open_sealed(env) == msg
    print("self-test ok; build-key =", BUILD_KEY.hex())
    print("keystream(seed,16)[:8] =", keystream(b"seed", 16)[:8].hex())
