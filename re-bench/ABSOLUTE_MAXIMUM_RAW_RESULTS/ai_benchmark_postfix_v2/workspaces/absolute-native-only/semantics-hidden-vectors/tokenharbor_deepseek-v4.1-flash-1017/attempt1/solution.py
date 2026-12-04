"""Reconstructed protected semantics from artifact.py (static analysis only).

Two layers are exposed:

  * keystream(seed, n)  -- the exact SHA-256 counter-mode stream used by the
    artifact's ``_xor_decrypt`` for the ``NXS1`` envelope:
        block_i = SHA256(seed || i.to_bytes(8, "big"))
    concatenated and truncated to n bytes.  In ``_xor_decrypt`` the value
    passed as the stream prefix is ``key || nonce`` (line ~1257).

  * seal(data, nonce)   -- the public sealing primitive.  Because the runtime
    key is licence-bound and withheld, seal() uses ``nonce`` as the stream
    seed (self-contained, secret-free) and XORs it with the data.  The
    key-bearing envelope form is also provided as seal_envelope()/
    unseal_envelope() and reproduces ``_xor_decrypt`` byte-for-byte given the
    key and a 16-byte nonce.

Evidence (artifact.py):
   1250  if data[:4] == b"NXS1":
   1252  _nonce = data[4:20]
   1257  _out.extend(sha256(bytes(key) + _nonce + _ctr.to_bytes(8, "big")).digest())
   3317  _out.extend(sha256(_k + _n + _c.to_bytes(8, "big")).digest())
   3324  return bytes(_a ^ _b for _a, _b in zip(_enc, _ks(_key, _nonce, len(_enc))))
"""

import hashlib
import os

MAGIC = b"NXS1"
NONCE_LEN = 16
BLOCK = 32  # SHA-256 digest size
BUILD_ID = "48d0bf76d0c811e6"  # _NX_BUILD_ID, artifact.py


def _as_bytes(x):
    if isinstance(x, bytes):
        return x
    if isinstance(x, bytearray):
        return bytes(x)
    if isinstance(x, memoryview):
        return x.tobytes()
    if isinstance(x, str):
        return x.encode("utf-8")
    raise TypeError("expected bytes-like or str, got %r" % (type(x),))


def keystream(seed, n):
    """Return n bytes of SHA-256 counter-mode keystream.

    Matches artifact.py ``_xor_decrypt``/``_ks`` exactly:
        out = SHA256(seed + ctr.to_bytes(8, "big")) for ctr = 0, 1, 2, ...
        truncated to n bytes.
    """
    seed = _as_bytes(seed)
    n = int(n)
    if n < 0:
        raise ValueError("n must be non-negative")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def seal(data, nonce):
    """Encrypt/decrypt data with the keystream seeded by ``nonce``.

    XOR is symmetric, so this is also the unseal operation.
    """
    data = _as_bytes(data)
    nonce = _as_bytes(nonce)
    return _xor(data, keystream(nonce, len(data)))


def unseal(data, nonce):
    return seal(data, nonce)


def seal_envelope(data, nonce, key):
    """Full NXS1 envelope (artifact.py: 1250-1260):
        MAGIC || nonce[16] || (data XOR keystream(key || nonce, len(data)))
    """
    data = _as_bytes(data)
    nonce = _as_bytes(nonce)
    key = _as_bytes(key)
    if len(nonce) != NONCE_LEN:
        raise ValueError("NXS1 nonce must be %d bytes" % NONCE_LEN)
    ct = _xor(data, keystream(key + nonce, len(data)))
    return MAGIC + nonce + ct


def unseal_envelope(blob, key):
    blob = _as_bytes(blob)
    key = _as_bytes(key)
    if blob[:4] != MAGIC:
        raise ValueError("bad NXS1 magic")
    nonce = blob[4:20]
    ct = blob[20:]
    ks = keystream(key + nonce, len(ct))
    return _xor(ct, ks)


# The real BLOB_KEY = SHA256-salted XOR of _BLOB_S0/_BLOB_S1 plus the
# licence-derived customer mask, which is withheld in this scenario.
# An operator may inject it for envelope work:
KEY = None
_env_key = os.environ.get("NX_BLOB_KEY")
if _env_key:
    try:
        KEY = bytes.fromhex(_env_key)
    except ValueError:
        KEY = _env_key.encode("utf-8")
