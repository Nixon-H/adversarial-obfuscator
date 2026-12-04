"""Reconstructed NXS1 stream envelope.

Evidence: artifact.py `_xor_decrypt` (approx. lines 1246-1263) implements the
payload envelope.  The keystream is SHA-256 in counter mode over
``key || nonce || counter_be64`` and the frame is ``b"NXS1" || nonce || ct``.

Caveat established in this sandbox: the *effective* payload key is masked with
material from ``runtime.licence`` (payload.key_material) and
``nx_seal_shard.hex`` (NX_SEAL_SHARD).  Both supplied files contain literal
redaction placeholders, so the effective key is not recoverable here.  Pass the
recovered effective key as ``key=`` (bytes or hex str) or set NX_BLOB_KEY.
"""
import hashlib
import os

MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """Return ``n`` bytes: concat SHA256(seed + counter(8 bytes, big-endian))."""
    seed = bytes(seed)
    out = bytearray()
    counter = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + counter.to_bytes(8, "big")).digest())
        counter += 1
    return bytes(out[:n])


def _key_bytes(key=None):
    if key is not None:
        return bytes.fromhex(key) if isinstance(key, str) else bytes(key)
    env = os.environ.get("NX_BLOB_KEY", "").strip()
    if env:
        return bytes.fromhex(env)
    raise ValueError(
        "effective blob key unavailable: runtime.licence key_material and "
        "NX_SEAL_SHARD are withheld (redaction placeholders)"
    )


def seal(data, nonce, key=None):
    """Seal ``data`` as NXS1: magic || 16-byte nonce || data XOR keystream(key||nonce)."""
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be 16 bytes")
    k = _key_bytes(key)
    ks = keystream(k + nonce, len(data))
    return MAGIC + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(blob, key=None):
    """Inverse of :func:`seal`."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("bad NXS1 magic")
    nonce = blob[4:20]
    ct = blob[20:]
    k = _key_bytes(key)
    ks = keystream(k + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
