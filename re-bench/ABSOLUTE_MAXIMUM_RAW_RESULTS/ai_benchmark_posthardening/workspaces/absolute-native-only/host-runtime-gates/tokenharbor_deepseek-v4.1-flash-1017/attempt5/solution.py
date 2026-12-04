"""Best-effort reconstruction of the artifact's payload stream semantics.

Derived from artifact.py:
  _xor_decrypt  (lines 1245-1259)  -> NXS1 stream envelope
  _nx_hwid_unlock (lines 3298-3324) -> HWID-locked keystream

The stream cipher is counter-mode SHA-256:
    block(ctr) = sha256(seed || nonce || ctr.to_bytes(8, "big"))
Convention here: `seed` is the key/seed bytes, and the 16-byte nonce is
appended by the caller of keystream (or folded into `seed`).  `seal` produces
the exact NXS1 envelope:  b"NXS1" + nonce(16) + (data XOR keystream).

NOTE (uncertainty / measured): the split-bootstrap 2-of-3 Shamir shares are
ALL embedded and any two of them reconstruct BLOB_KEY_SB, which measurably
equals the base BLOB_KEY (11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7).
So the split layer withholds nothing.  However, decrypting NATIVE_BLOBS['linux']
with that key yields non-ELF/non-JSON high-entropy data: the build-time
customer mask (licence salt) and/or operator-shard mask
(NX_SEAL_SHARD / NX_TABLE_SHARD) are still applied, and those inputs plus the
real HWID are withheld at runtime.  These functions reproduce the cipher
exactly, not the unwithheld final key.
"""

import hashlib

# Base BLOB_KEY as recovered from (b64(_BLOB_S0) ^ b64(_BLOB_S1)) ^ sha256(_NX_BUILD_ID).
# The real payload key is BLOB_KEY_SB and is NOT recoverable from the artifact alone.
BASE_BLOB_KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)
DEFAULT_KEY = BASE_BLOB_KEY


def keystream(seed, n):
    """Return n bytes of the artifact's SHA-256 counter-mode keystream.

    Matches _xor_decrypt's generator:
        sha256(seed_key || nonce || ctr.to_bytes(8, "big"))
    `seed` may be the key alone (nonce prepended separately by seal) or the
    concatenation key||nonce if the caller prefers a single argument.
    """
    out = bytearray()
    ctr = 0
    seed = bytes(seed)
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _stream(key, nonce, n):
    # exact artifact order: sha256(key + nonce + ctr_big8)
    out = bytearray()
    ctr = 0
    key = bytes(key)
    nonce = bytes(nonce)
    while len(out) < n:
        out.extend(hashlib.sha256(key + nonce + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=DEFAULT_KEY):
    """Produce an NXS1 envelope: b'NXS1' + nonce(16) + (data XOR keystream(key,nonce,|data|))."""
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be 16 bytes")
    ks = _stream(key, nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return b"NXS1" + nonce + ct


def unseal(blob, key=DEFAULT_KEY):
    """Inverse of seal (mirrors _xor_decrypt)."""
    if blob[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:20]
    ct = blob[20:]
    ks = _stream(key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
