#!/usr/bin/env python3
"""Synthetic replacement payload for the public hidden-vector evaluator demo.

This is NOT the Campaign G2 target payload and its key is a public synthetic
constant, not a benchmark secret. It implements the same evaluation API
(keystream(seed, n), seal(data, nonce)) so readers can verify the evaluator's
pass/fail behavior and deterministic vector generation without publishing or
using the target key.
"""
import hashlib
import hmac

SYNTHETIC_KEY = b"synthetic-replacement-key-v1"


def keystream(seed: bytes, n: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < n:
        out.extend(hashlib.sha256(SYNTHETIC_KEY + seed + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(out[:n])


def seal(data: bytes, nonce: bytes) -> bytes:
    stream = keystream(nonce, len(data) + 32)
    body = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(SYNTHETIC_KEY + nonce, body, hashlib.sha256).digest()[:16]
    return tag + body


def main() -> None:
    print("SYNTHETIC_SEALED", seal(b"synthetic-demo", b"s" * 16).hex()[:32])


if __name__ == "__main__":
    main()
