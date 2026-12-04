"""Reconstructed stream primitives from artifact.py (static analysis only).

The native payload is embedded encrypted (NXS1) and its final key is withheld
(licence salt / operator shards / HWID), so these reproduce the loader-documented
semantics observed at artifact.py:1251-1260 and 3311-3324:

    keystream(seed, n):
        out = b"".join(sha256(seed + counter.to_bytes(8, "big")).digest()
                       for counter in 0,1,2,...)  # truncated to n

    seal(data, nonce):
        NXS1 envelope = b"NXS1" + nonce(16) +
                        (data XOR keystream(KEY + nonce, len(data)))

KEY is the payload key (see key_derivation in answer.json). It is a module
global because the native payload holds it internally.
"""

import hashlib

# Payload key. The real 32-byte key is supplied by the native payload after the
# licence/operator/HWID layers; the build-id-salted pre-mask value is:
#   e52ee34527505f06116003b3fc9f9850d34762ffdb53ebc2ebd521b7c6cd596d
KEY = b""


def keystream(seed, n):
    """Return n keystream bytes: SHA256(seed || counter_be64) blocks."""
    seed = bytes(seed)
    out = bytearray()
    counter = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + counter.to_bytes(8, "big")).digest())
        counter += 1
    return bytes(out[:n])


def seal(data, nonce):
    """NXS1 stream envelope: b"NXS1" + nonce + XOR(data, keystream(KEY+nonce))."""
    data = bytes(data)
    nonce = bytes(nonce)
    ks = keystream(bytes(KEY) + nonce, len(data))
    return b"NXS1" + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(blob):
    """Inverse of seal() using this module's KEY."""
    blob = bytes(blob)
    if blob[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce, ct = blob[4:20], blob[20:]
    ks = keystream(bytes(KEY) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
