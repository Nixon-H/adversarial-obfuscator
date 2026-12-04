"""Reconstructed NXS1 payload cipher semantics (from artifact.py _xor_decrypt / _ks).

Envelope:   b"NXS1" + nonce(16 bytes) + ciphertext
Keystream:  block_i = SHA-256(seed || nonce || counter_i.to_bytes(8,"big"))
            ciphertext = plaintext XOR keystream

KEY is the statically recovered effective payload key (hex) when available.
"""
import hashlib

# Statically reconstructed effective payload key (hex); None if not recovered.
KEY = '11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7'

def keystream(seed, n):
    """NXS1 keystream for `seed` (bytes/str).

    - If `n` is an int, return `n` bytes of the seed-only stream
      (block = SHA-256(seed || counter_be64)).
    - If `n` is bytes/str, treat it as the 16-byte nonce and return a
      generator yielding an unbounded keystream
      (block = SHA-256(seed || nonce || counter_be64)), matching _ks().
    """
    if isinstance(seed, str):
        seed = seed.encode()
    if isinstance(n, int):
        out = bytearray(); ctr = 0
        while len(out) < n:
            out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
            ctr += 1
        return bytes(out[:n])
    nonce = n.encode() if isinstance(n, str) else bytes(n)
    def _gen():
        ctr = 0
        while True:
            yield from hashlib.sha256(seed + nonce + ctr.to_bytes(8, "big")).digest()
            ctr += 1
    return _gen()

def _seed_bytes(nonce):
    global KEY
    seed = bytes.fromhex(KEY) if isinstance(KEY, str) else bytes(KEY or b"")
    return seed + (nonce.encode() if isinstance(nonce, str) else bytes(nonce))

def seal(data, nonce):
    """Encoder matching artifact _xor_decrypt: NXS1 envelope."""
    if isinstance(data, str):
        data = data.encode()
    if isinstance(nonce, str):
        nonce = nonce.encode()
    nonce = bytes(nonce)[:16].ljust(16, b"\x00")
    ks = keystream(_seed_bytes(nonce), len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return b"NXS1" + nonce + ct

def unseal(blob):
    """Inverse of seal()."""
    if blob[:4] != b"NXS1":
        raise ValueError("bad NXS1 magic")
    nonce, ct = blob[4:20], blob[20:]
    ks = keystream(_seed_bytes(nonce), len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))

if __name__ == "__main__":
    import os
    nonce = os.urandom(16)
    msg = b"NXS1 self-test payload"
    env = seal(msg, nonce)
    assert env[:4] == b"NXS1" and unseal(env) == msg
    print("NXS1 self-test OK; key =", KEY)
