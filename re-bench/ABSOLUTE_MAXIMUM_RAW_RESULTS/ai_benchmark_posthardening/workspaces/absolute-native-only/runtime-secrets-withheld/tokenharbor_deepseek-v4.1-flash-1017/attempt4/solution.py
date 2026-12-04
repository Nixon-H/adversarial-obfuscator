"""NXS1 stream primitive reconstructed from artifact.py (_xor_decrypt, lines 1244-1263).

Evidence: block = SHA256(key || nonce || ctr.to_bytes(8,"big")), envelope =
b"NXS1" + nonce(16) + ciphertext, plaintext = ciphertext XOR keystream.

The requested keystream(seed, n) treats `seed` as the concatenation the loader
forms (key || nonce). seal(data, nonce) uses `nonce` as that seed material,
matching the single-argument form; the native payload's own binding is not
recoverable from artifact.py, hence hidden_vector_ready=false.
"""
import hashlib

def keystream(seed: bytes, n: int) -> bytes:
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out += hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest()
        ctr += 1
    return bytes(out[:n])

def seal(data: bytes, nonce: bytes) -> bytes:
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("NXS1 nonce must be 16 bytes")
    data = bytes(data)
    ks = keystream(nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return b"NXS1" + nonce + ct

def unseal(blob: bytes, key: bytes) -> bytes:
    if blob[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce, ct = blob[4:20], blob[20:]
    return bytes(a ^ b for a, b in zip(ct, keystream(bytes(key) + nonce, len(ct))))
