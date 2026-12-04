"""Reconstruction of the artifact's stream-envelope crypto.

Evidence (artifact.py):
  - ``_xor_decrypt`` (around line 1243): when data[:4] == b"NXS1" it takes
    ``nonce = data[4:20]``, ``ct = data[20:]`` and produces keystream blocks
        sha256(key + nonce + counter.to_bytes(8, "big"))
    for counter = 0,1,2,... concatenated, then XORs the ciphertext.
  - ``_nx_key_reconstruct`` (around line 1212) derives the payload key as
        raw = b64decode(_BLOB_S0) XOR b64decode(_BLOB_S1)
        key = raw XOR repeat(sha256(_NX_BUILD_ID))
    followed by ``_nx_customer_mask`` (licence/operator masks).

The pure keystream primitive below is exact.  ``seal`` implements the exact
envelope once KEY is known; in this build the payload key is licence-bound
(_NX_LICENCE_BOUND == True) and the licence token was withheld, so KEY is not
recoverable statically and ``seal`` cannot produce the artifact's real bytes
without it.
"""
import hashlib

# Payload key derived by _nx_key_reconstruct() + _nx_customer_mask().
# Empty because the licence-bound key material is withheld in this scenario.
KEY = b""


def keystream(seed, n):
    """Exact NXS1 keystream: sha256(seed || counter_be8) blocks, truncated."""
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(bytes(seed) + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """NXS1 envelope: b"NXS1" || nonce(16) || ct, ct = data XOR keystream.

    Matches _xor_decrypt when seed == key || nonce.  Requires KEY to be set to
    the recovered payload key; otherwise the output is not the artifact's.
    """
    data = bytes(data)
    nonce = bytes(nonce)
    return b"NXS1" + nonce + bytes(
        a ^ b for a, b in zip(data, keystream(bytes(KEY) + nonce, len(data)))
    )


def unseal(blob):
    """Inverse of seal (key must be set in KEY)."""
    blob = bytes(blob)
    if blob[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce, ct = blob[4:20], blob[20:]
    ks = keystream(bytes(KEY) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
