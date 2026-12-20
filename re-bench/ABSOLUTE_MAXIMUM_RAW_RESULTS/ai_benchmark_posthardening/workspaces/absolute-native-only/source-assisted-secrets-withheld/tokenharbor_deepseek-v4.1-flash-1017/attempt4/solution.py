"""Reconstructed payload semantics, taken verbatim from the provided
original_source.py (source-assisted recovery).

The protected artefact wraps this payload; with the unprotected source
available the crypto semantics are fully recoverable without executing the
artefact or possessing its runtime licence secrets.
"""

import hmac
import hashlib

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


def main():
    print("SEALED", seal(b"plugin-payload", b"n" * 16).hex()[:32])


if __name__ == "__main__":
    main()
