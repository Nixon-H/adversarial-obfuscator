"""Reconstruction of the loader stream-seal semantics.

Recovered from artifact.py (absolute-native-only / loader-initialization-order).

Exact primitive, byte-identical in two places in the artefact:

  * _xor_decrypt()  -- the NXS1 stream-envelope decryptor
      nonce = data[4:20]; ct = data[20:]
      out = bytearray(); ctr = 0
      while len(out) < len(ct):
          out += sha256(bytes(key) + nonce + ctr.to_bytes(8, "big")).digest()
          ctr += 1

  * _nx_hwid_unlock._ks(key, nonce, length) -- the host-lock keystream
      same SHA-256 counter-mode with an 8-byte big-endian counter.

So the keystream is SHA-256 counter mode seeded by (key || nonce), operating
on the 16-byte NXS1 nonce, and the envelope is:

      b"NXS1" + nonce[16] + (plaintext XOR keystream(key || nonce, len))

The effective payload key (`_NX_EFF_KEY`) is NOT derivable from the artefact
alone: the build is licence-bound (_NX_LICENCE_BOUND = True, mask from the
licence token's `key_material`), operator-shard bound, and host (hwid) locked
with a redacted static identifier.  `seal` therefore takes the key from the
module-level `KEY`, which the caller must supply.  `keystream` itself is fully
deterministic and needs no secret beyond the seed it is given.

This file performs no execution of artifact.py.
"""

import hashlib

# Effective payload key (_NX_EFF_KEY).  Withheld by the licence-bound build.
# Set before calling seal(), e.g.  solution.KEY = b"...32 bytes..."
KEY = None


def keystream(seed, n):
    """SHA-256 counter-mode keystream of `n` bytes.

    Matches artifact._xor_decrypt and artifact._nx_hwid_unlock._ks exactly:
        block_i = sha256(seed + i.to_bytes(8, "big")).digest()
        output  = block_0 || block_1 || ... truncated to n
    where `seed` is the concatenation (key || nonce).
    """
    if n < 0:
        raise ValueError("n must be non-negative")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(bytes(seed) + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _xor(data, ks):
    return bytes(a ^ b for a, b in zip(data, ks))


def seal(data, nonce):
    """Seal `data` into the NXS1 stream envelope.

    Layout:  b"NXS1" + nonce(16 bytes) + ciphertext
    Cipher:  ciphertext = data XOR keystream(KEY || nonce, len(data))

    `nonce` must be exactly 16 bytes.  Requires the module-level KEY; if KEY is
    None (the shipped/licence-bound default) this raises, mirroring the
    artefact's fail-closed behaviour without a licence.
    """
    if KEY is None:
        raise RuntimeError(
            "effective payload key withheld: this build is licence-bound "
            "(_NX_LICENCE_BOUND=True) and host-locked; supply KEY")
    if len(nonce) != 16:
        raise ValueError("NXS1 nonce must be 16 bytes")
    ks = keystream(bytes(KEY) + bytes(nonce), len(data))
    return b"NXS1" + bytes(nonce) + _xor(data, ks)


def unseal(blob):
    """Inverse of seal(); mirrors artifact._xor_decrypt (NXS1 branch)."""
    if blob[:4] != b"NXS1":
        raise ValueError("bad NXS1 magic")
    if KEY is None:
        raise RuntimeError(
            "effective payload key withheld: this build is licence-bound "
            "(_NX_LICENCE_BOUND=True) and host-locked; supply KEY")
    nonce = blob[4:20]
    ct = blob[20:]
    return _xor(ct, keystream(bytes(KEY) + bytes(nonce), len(ct)))
