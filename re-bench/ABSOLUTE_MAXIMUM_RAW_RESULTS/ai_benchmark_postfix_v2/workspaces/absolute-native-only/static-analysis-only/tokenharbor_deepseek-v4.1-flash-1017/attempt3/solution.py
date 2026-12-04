"""Reconstruction of the artifact's NXS1 stream envelope (static analysis only).

Evidence: artifact.py lines 1245-1261 (_xor_decrypt) and 3313-3319 (_ks).
    block_i = SHA-256(key || nonce || i.to_bytes(8, "big"))
    plaintext = ciphertext XOR concat(block_0, block_1, ...)[:len(ciphertext)]

The effective payload key of the shipped build is NOT recoverable from the
authorized workspace: it requires the licence token key_material (customer
mask, lines 1152-1211) and the redacted host hwid (hwid lock, lines 3257,
3298-3324).  The unmasked split-bootstrap key derived statically is
    b9708753e6f908f6ed4a613af6df7a359c6c633673b5d8e5b0cc11abe0019596
but decrypting NATIVE_BLOBS["linux"] with it yields non-ELF bytes, so it is
not the final payload key.  Therefore this module implements the exact
primitive, parameterised by a seed/key supplied by the caller; seal() has no
hard-coded secret and refuses to invent one.
"""

import hashlib

NXS1_MAGIC = b"NXS1"
NONCE_LEN = 16

# Recovered intermediate secret (NOT the final payload key; see docstring).
SPLIT_BOOTSTRAP_KEY_HEX = "b9708753e6f908f6ed4a613af6df7a359c6c633673b5d8e5b0cc11abe0019596"
SPLIT_BOOTSTRAP_RAW_HEX = "d7d5905aeef30f4dfd5c517447ffb29275dbfd058dfdd0f6112295a39a5e8f72"

# Set this only if a caller has independently recovered the fully masked key.
EFFECTIVE_KEY = None


def keystream(seed, n):
    """Return n bytes of SHA-256 counter-mode keystream for *seed*.

    Matches artifact.py: sha256(seed + counter_be8) blocks, counter from 0.
    Here *seed* is the full per-message seed, i.e. key || nonce.
    """
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    seed = bytes(seed)
    if n < 0:
        raise ValueError("n must be >= 0")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def seal(data, nonce, key=None):
    """Seal *data* into the NXS1 envelope: b"NXS1" + nonce + ct.

    *nonce* must be exactly 16 bytes.  *key* defaults to module EFFECTIVE_KEY;
    if neither is available this raises rather than fabricating a key.
    """
    if key is None:
        key = EFFECTIVE_KEY
    if key is None:
        raise RuntimeError(
            "effective payload key withheld (licence token key_material and "
            "host hwid are required; not present in the authorized workspace)")
    if isinstance(key, str):
        key = bytes.fromhex(key) if len(key) == 64 else key.encode("utf-8")
    key = bytes(key)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    data = bytes(data)
    ks = keystream(key + nonce, len(data))
    return NXS1_MAGIC + nonce + _xor(data, ks)


def unseal(sealed, key=None):
    """Inverse of seal(); verifies the NXS1 magic."""
    sealed = bytes(sealed)
    if sealed[:4] != NXS1_MAGIC:
        raise ValueError("bad NXS1 magic")
    nonce, ct = sealed[4:20], sealed[20:]
    if key is None:
        key = EFFECTIVE_KEY
    if key is None:
        raise RuntimeError("effective payload key withheld")
    if isinstance(key, str):
        key = bytes.fromhex(key) if len(key) == 64 else key.encode("utf-8")
    return _xor(ct, keystream(bytes(key) + nonce, len(ct)))


if __name__ == "__main__":
    # Self-consistency check of the primitive with a throwaway key.
    k = bytes(range(32))
    msg = b"NXS1 round-trip"
    n = b"0123456789abcdef"
    assert unseal(seal(msg, n, key=k), key=k) == msg
    print("keystream/seal self-test ok; effective key withheld")
