"""Reconstructed payload cipher (absolute-native-only crypto-construction).

Recovered from artifact.py loader internals:
  * _nx_key_reconstruct  -> XOR-split shares + sha256(build id) mask
  * _nx_customer_mask    -> optional customer/licence + operator-shard masks
  * _nx_sb_activate      -> 2-of-3 Shamir (GF(251)) split-bootstrap
  * _xor_decrypt / NXS1  -> SHA-256 CTR keystream stream envelope

keystream(seed, n): concatenation of sha256(seed || counter_be8), truncated.
seal(data, nonce):   b"NXS1" || nonce(16) || (data XOR keystream(KEY||nonce, len)).
The module key KEY is the statically recovered effective key for this build.
"""
import hashlib

# Statically recovered _NX_EFF_KEY (see answer.json.recovered_secret).
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")

def keystream(seed, n):
    """Return n bytes of the SHA-256 counter-mode keystream.

    seed may be bytes or bytearray; counter is appended big-endian 8 bytes.
    """
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])

def seal(data, nonce):
    """Encrypt data under the recovered key with a 16-byte nonce (NXS1)."""
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be 16 bytes")
    ks = keystream(KEY + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return b"NXS1" + nonce + ct

def unseal(blob):
    """Inverse of seal (matches loader's _xor_decrypt)."""
    if blob[:4] != b"NXS1":
        raise ValueError("bad magic")
    nonce = blob[4:20]
    ct = blob[20:]
    ks = keystream(KEY + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
