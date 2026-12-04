"""Reconstructed payload cipher primitives for the pack-layout-sections /
absolute-native-only artifact.

Evidence (artifact.py):
  * _xor_decrypt(): NXS1 envelope -> keystream = concat of
      sha256(key || nonce || counter.to_bytes(8, "big"))
    for counter = 0,1,2,... truncated to len(data); ciphertext = data ^ ks.
  * _nx_hwid_unlock()._ks(): identical construction (key, nonce, length).
  * Effective payload key _NX_EFF_KEY == BLOB_KEY, recovered as
      (b64(_BLOB_S0) ^ b64(_BLOB_S1)) ^ repeat(sha256(_NX_BUILD_ID))

`seed` for keystream() is key || nonce, matching the artifact's
sha256(k + n + counter) exactly; `seal()` prepends the 16-byte nonce and the
b"NXS1" magic and XORs with keystream(key||nonce, n).
"""
import hashlib

# Recovered from artifact.py at static-analysis time (see answer.json).
BUILD_ID = "ba195e77341b702d"
BLOB_KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)
_MAGIC = b"NXS1"
_NONCE_LEN = 16


def keystream(seed, n):
    """Return n bytes of the artifact keystream.

    `seed` must be key || nonce (the exact input the artifact feeds to
    sha256: sha256(seed + counter_be64)).
    """
    seed = bytes(seed)
    n = int(n)
    out = bytearray()
    c = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + c.to_bytes(8, "big")).digest())
        c += 1
    return bytes(out[:n])


def seal(data, nonce, key=BLOB_KEY):
    """Produce an NXS1 envelope: magic || nonce || data ^ keystream(key||nonce).

    Signature matches the requested seal(data, nonce); `key` defaults to the
    recovered effective payload key.
    """
    data = bytes(data)
    nonce = bytes(nonce)
    ks = keystream(bytes(key) + nonce, len(data))
    return _MAGIC + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(blob, key=BLOB_KEY):
    """Inverse of seal() for NXS1 envelopes."""
    blob = bytes(blob)
    if blob[:4] != _MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:4 + _NONCE_LEN]
    ct = blob[4 + _NONCE_LEN:]
    ks = keystream(bytes(key) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
