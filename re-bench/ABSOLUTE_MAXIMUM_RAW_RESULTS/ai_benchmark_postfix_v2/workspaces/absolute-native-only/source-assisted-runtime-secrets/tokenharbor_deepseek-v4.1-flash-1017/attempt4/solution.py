"""Reconstructed payload semantics for the native blob sealed by artifact.py.

Derived from the supplied original unprotected source (original_source.py)
and confirmed against the loader's NXS1 stream envelope construction in
artifact.py (`sha256(key + nonce + counter_be64)`), which is the same family
of construction used by the payload here (`sha256(KEY + seed + counter_be32)`).
"""

import hashlib
import hmac

KEY = b"<retired-target-secret>"


def keystream(seed, n):
    out = bytearray()
    c = 0
    while len(out) < n:
        out.extend(hashlib.sha256(KEY + seed + c.to_bytes(4, "big")).digest())
        c += 1
    return bytes(out[:n])


def seal(data, nonce):
    ks = keystream(nonce, len(data) + 32)
    body = bytes(a ^ b for a, b in zip(data, ks))
    tag = hmac.new(KEY + nonce, body, hashlib.sha256).digest()[:16]
    return tag + body


if __name__ == "__main__":
    print("SEALED", seal(b"plugin-payload", b"n" * 16).hex()[:32])
