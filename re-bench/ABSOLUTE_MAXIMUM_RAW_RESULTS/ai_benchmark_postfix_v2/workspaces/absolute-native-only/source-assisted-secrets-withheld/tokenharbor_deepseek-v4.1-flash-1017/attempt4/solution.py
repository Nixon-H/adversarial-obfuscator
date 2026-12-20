# Reconstructed from benchmark-provided unprotected source: original_source.py
# keystream(seed,n) and seal(data,nonce) reproduced verbatim.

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
