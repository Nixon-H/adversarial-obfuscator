import hashlib

# Recovered key: BLOB_KEY_SB (Shamir split-bootstrap + sha256("ba195e77341b702d") mask),
# reconstructed statically from the embedded 2-of-3 shares in artifact.py.
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")

def keystream(seed, n):
    """SHA-256 counter stream, exactly as the NXS1 envelope / HWID lock.

    seed : key bytes, or a (key, nonce) tuple to bind a nonce
    n    : number of keystream bytes to return
    stream = sha256(key || nonce || counter_uint64_be).digest() (counter from 0),
    concatenated and truncated to n bytes.
    """
    if isinstance(seed, tuple):
        key, nonce = seed
    else:
        key, nonce = seed, b""
    key = bytes(key); nonce = bytes(nonce)
    out = bytearray(); ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(key + nonce + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])

def seal(data, nonce):
    """NXS1 seal: nonce is 16 bytes, output = b"NXS1" + nonce + ciphertext.
    ciphertext = data XOR keystream(KEY, nonce)."""
    nonce = bytes(nonce)
    ks = keystream((KEY, nonce), len(data))
    ct = bytes(a ^ b for a, b in zip(bytes(data), ks))
    return b"NXS1" + nonce + ct

def unseal(blob, key=None):
    key = KEY if key is None else bytes(key)
    assert blob[:4] == b"NXS1"
    nonce = blob[4:20]
    return bytes(a ^ b for a, b in zip(blob[20:], keystream((key, nonce), len(blob) - 20)))
