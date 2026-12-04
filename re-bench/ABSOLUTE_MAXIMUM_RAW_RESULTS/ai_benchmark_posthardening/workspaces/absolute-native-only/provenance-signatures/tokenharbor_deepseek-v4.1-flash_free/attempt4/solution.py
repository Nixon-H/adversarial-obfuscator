"""Best-effort reconstruction of the artifact's stream primitives.

The loader's own primitives were read verbatim from artifact.py (static
analysis only; the artifact was never executed/imported):

  * _xor_decrypt (NXS1 envelopes): nonce = data[4:20]; ct = data[20:];
        out = ct XOR SHA256(key + nonce + counter_be64)  (truncated)
  * _ks inside _nx_hwid_unlock:
        out = SHA256(_k + _n + counter_be64) concatenated, truncated to _ln

So the keystream is SHA-256 in counter mode and sealing is XOR.

API note / uncertainty: the payload-side signatures keystream(seed, n) and
seal(data, nonce) could not be read from the native payload because the blob
did not decrypt offline (it stays inert without a licence/customer mask).
Here `n` is treated as the requested byte count for keystream(), and seal()
uses `nonce` as the seed material.  This is the artifact's exact primitive
shape, adapted to the requested two-argument API.
"""

import hashlib


def keystream(seed, n):
    """Return n bytes of SHA-256 counter-mode keystream from `seed`.

    seed : bytes  -- key material (may already include a nonce)
    n    : int    -- number of keystream bytes to produce
    """
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """XOR-seal `data` under `nonce` (stream cipher; no auth tag).

    data  : bytes -- plaintext or ciphertext (operation is an involution)
    nonce : bytes -- seed/key material for the keystream
    """
    if isinstance(data, str):
        data = data.encode("latin-1")
    data = bytes(data)
    ks = keystream(nonce, len(data))
    return bytes(a ^ b for a, b in zip(data, ks))
