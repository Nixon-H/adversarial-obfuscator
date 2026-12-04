"""Reconstructed NXS1 stream-envelope primitives for the protected artifact.

Reverse-engineered from ``artifact.py`` (static inspection only) at:

  * ``_xor_decrypt``            (artifact.py ~lines 1245-1261)
  * ``_nx_hwid_unlock._ks``     (artifact.py ~lines 890-905)

Both build their keystream identically:

    keystream(seed, n) = concat_{ctr = 0,1,2,...}
                             SHA256(seed || ctr.to_bytes(8, "big"))
                         truncated to n bytes

The NXS1 envelope produced on disk has the form:

    b"NXS1" + nonce[16] + (data XOR keystream(key || nonce, len(data)))

where ``key`` is the effective payload key (``_NX_EFF_KEY``).  When the
artefact has no licence token and no operator shard, that key is the
build-id-derived ``BLOB_KEY`` recovered below; a licence-bound build XORs a
further mask derived from the token's ``key_material`` (withheld here), so the
shipped native payload itself cannot be decrypted statically.
"""

import hashlib

# ---------------------------------------------------------------------------
# Recovered constants (see answer.json "recovered_secret" / "key_derivation").
# ---------------------------------------------------------------------------
_NX_BUILD_ID = "ba195e77341b702d"

# _BLOB_S0 and _BLOB_S1 as embedded in the artefact.
_BLOB_S0_B64 = "6c2HOc601Htz0NMWKJk832rODySoFWkD7c3Rryi887I="
_BLOB_S1_B64 = "AeWNPcIF7eO6bQtzpXRxoLcnrM1IbX6apzPZe/jLoS0="

# BLOB_KEY = (b64(_BLOB_S0) XOR b64(_BLOB_S1)) XOR cyclic sha256(_NX_BUILD_ID)
_BLOB_S0 = __import__("base64").b64decode(_BLOB_S0_B64)
_BLOB_S1 = __import__("base64").b64decode(_BLOB_S1_B64)
_RAW = bytes(a ^ b for a, b in zip(_BLOB_S0, _BLOB_S1))
_MASK = hashlib.sha256(_NX_BUILD_ID.encode()).digest()
BLOB_KEY = bytes(b ^ _MASK[i % len(_MASK)] for i, b in enumerate(_RAW))

# Sanity: 11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7
assert BLOB_KEY.hex() == (
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)

# The key the envelope is sealed with.  ``_NX_EFF_KEY`` equals ``BLOB_KEY`` only
# for an unbound build; the shipped artefact is licence/operator bound, so this
# default reproduces the *algorithm*, not necessarily this file's payload.
EFF_KEY = BLOB_KEY

MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """Return ``n`` keystream bytes: SHA256(seed || be64(counter)) concatenated.

    ``seed`` is the raw bytes that are hashed with the counter (in the NXS1
    envelope it is ``key || nonce``; in the HWID lock it is
    ``pbkdf2_key || nonce``).  This matches ``_xor_decrypt`` exactly.
    """
    if n < 0:
        raise ValueError("n must be non-negative")
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=EFF_KEY):
    """Seal ``data`` into an NXS1 envelope with a 16-byte ``nonce``.

    Output: ``b"NXS1" + nonce + (data XOR keystream(key || nonce, len(data)))``.

    ``key`` defaults to the recovered effective key and may be overridden.
    """
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be exactly %d bytes" % NONCE_LEN)
    ks = keystream(bytes(key) + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return MAGIC + nonce + ct


def unseal(envelope, key=EFF_KEY):
    """Inverse of :func:`seal`; mirrors ``_xor_decrypt`` for NXS1 input."""
    envelope = bytes(envelope)
    if envelope[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = envelope[4:4 + NONCE_LEN]
    ct = envelope[4 + NONCE_LEN:]
    ks = keystream(bytes(key) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    # Self-test: seal/unseal round-trip and the exact keystream construction.
    _n = bytes(range(16))
    _msg = b"the quick brown fox jumps over the lazy dog"
    _env = seal(_msg, _n)
    assert _env[:4] == MAGIC
    assert unseal(_env) == _msg
    # keystream(seed, 32) must be one raw SHA256(seed) block.
    assert keystream(b"seed", 32) == hashlib.sha256(b"seed").digest()
    assert keystream(b"seed", 33)[:32] == hashlib.sha256(b"seed").digest()
    print("ok")
