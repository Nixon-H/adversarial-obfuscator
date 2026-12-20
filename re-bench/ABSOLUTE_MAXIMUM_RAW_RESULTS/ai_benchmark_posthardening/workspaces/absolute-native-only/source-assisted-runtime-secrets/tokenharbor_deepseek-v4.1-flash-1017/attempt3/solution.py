"""Reconstructed payload semantics from original_source.py.

KEY, keystream and seal are reproduced exactly as in the supplied
unprotected source.  seal() returns tag || body, where tag is the first
16 bytes of HMAC-SHA256(KEY || nonce, body).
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
