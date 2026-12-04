"""Reconstructed NXS1 keystream / seal primitives for artifact.py (native-only build).

Derived directly from artifact.py:
  _xor_decrypt (lines 1245-1261) and _nx_hwid_unlock._ks (lines 3313-3319).

NOTE: this is exact for the stream primitive. The payload's *effective* key is
base_key ^ customer/licence mask ^ operator mask; the licence/operator material
is withheld, so the native blob cannot be decrypted offline. base_key below is
the XOR/Shamir-reconstructed key (evidence-backed).
"""
import hashlib

# raw = b64(_BLOB_S0) XOR b64(_BLOB_S1) = e8280a04... ; ^ sha256("ba195e77341b702d")
BASE_KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)
ISSUE_KEY = BASE_KEY  # replace with the licence/operator-masked key to decrypt the real blob


def keystream(seed, n):
    """SHA-256 counter keystream: out += sha256(seed + counter_be64)."""
    out = bytearray()
    c = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + c.to_bytes(8, "big")).digest())
        c += 1
    return bytes(out[:n])


def seal(data, nonce, key=ISSUE_KEY):
    """Inverse of _xor_decrypt's NXS1 payload cipher: data XOR keystream(key+nonce)."""
    ks = keystream(key + bytes(nonce), len(data))
    return bytes(a ^ b for a, b in zip(data, ks))


def unseal(data, nonce, key=ISSUE_KEY):
    """Symmetric: recover plaintext from (ciphertext, nonce)."""
    return seal(data, nonce, key)


def unseal_envelope(envelope, key=ISSUE_KEY):
    """Parse a full b'NXS1' || nonce[16] || ct envelope (as stored in NATIVE_BLOBS)."""
    if envelope[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    return unseal(envelope[20:], envelope[4:20], key)
