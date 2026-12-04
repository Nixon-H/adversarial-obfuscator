"""Reconstructed crypto semantics of artifact.py (static analysis only).

Envelope (from _xor_decrypt, artifact.py lines 1245-1261):
    sealed = b"NXS1" + nonce[16] + ciphertext
    keystream(seed=key+nonce, n) = concat( SHA256(seed + counter.to_bytes(8,"big")) )
    ciphertext = plaintext XOR keystream

The module-level KEY is the independently derived, licence-unmasked build key.
The real artifact applies a licence-token mask on top of it (see _nx_customer_mask);
without the token the real payload is not decryptable, but the algorithm below is exact.
"""
import hashlib

# b64(_BLOB_S0) XOR b64(_BLOB_S1), then XOR sha256(_NX_BUILD_ID) (unmasked)
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")
KEY_HEX = "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
BUILD_ID = "ba195e77341b702d"


def keystream(seed, n):
    """Return n bytes of the SHA-256 counter keystream over seed."""
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Seal data under KEY with a 16-byte nonce; returns the NXS1 envelope."""
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be 16 bytes")
    ks = keystream(KEY + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return b"NXS1" + nonce + ct


def unseal(sealed):
    """Inverse of seal (mirrors artifact._xor_decrypt)."""
    sealed = bytes(sealed)
    if sealed[:4] != b"NXS1":
        raise ValueError("bad NXS1 magic")
    nonce = sealed[4:20]
    ct = sealed[20:]
    ks = keystream(KEY + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    test = seal(b"hello nixon", b"0123456789abcdef")
    assert unseal(test) == b"hello nixon"
    print("self-test ok", test[:4])
