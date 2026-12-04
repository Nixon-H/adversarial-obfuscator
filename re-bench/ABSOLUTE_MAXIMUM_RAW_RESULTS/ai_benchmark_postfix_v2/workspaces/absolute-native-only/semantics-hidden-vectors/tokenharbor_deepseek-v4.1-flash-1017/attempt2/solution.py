import hashlib

ARTIFACT_EFFECTIVE_KEY = bytes.fromhex('b9708753e6f908f6ed4a613af6df7a359c6c633673b5d8e5b0cc11abe0019596')
BLOB_KEY = bytes.fromhex('b9708753e6f908f6ed4a613af6df7a359c6c633673b5d8e5b0cc11abe0019596')

def keystream(seed, n):
    """SHA-256(seed || counter_u64_be) blocks concatenated, truncated to n."""
    seed = bytes(seed)
    out = bytearray()
    counter = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + counter.to_bytes(8, "big")).digest())
        counter += 1
    return bytes(out[:n])

def seal(data, nonce):
    """XOR data with keystream(nonce, len(data)); nonce is the stream seed."""
    data = bytes(data)
    nonce = bytes(nonce)
    ks = keystream(nonce, len(data))
    return bytes(a ^ b for a, b in zip(data, ks))
