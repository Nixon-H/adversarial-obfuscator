import hashlib
# Recovered NXS1 payload key (BLOB_KEY = b64(S0)^b64(S1)^sha256(build_id))
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")

def keystream(seed, n):
    """Deterministic keystream: SHA256(seed || counter_be64) blocks, counter from 0."""
    seed = bytes(seed)
    if isinstance(n, str): n = int(n)
    out = bytearray(); ctr = 0
    while len(out) < n:
        out += hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest()
        ctr += 1
    return bytes(out[:n])

def seal(data, nonce, key=KEY):
    """NXS1 envelope: magic + nonce + XOR(data, keystream(key||nonce))."""
    nonce = bytes(nonce)
    return b"NXS1" + nonce + bytes(c ^ k for c, k in zip(bytes(data), keystream(key + nonce, len(data))))
