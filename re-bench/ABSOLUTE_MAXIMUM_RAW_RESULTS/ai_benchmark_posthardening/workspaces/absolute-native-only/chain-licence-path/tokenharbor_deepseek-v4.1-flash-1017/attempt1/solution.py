"""Reconstructed cipher semantics from artifact.py (NXS1 stream envelope).

FORMAT (exact, from _xor_decrypt() and _nx_hwid_unlock()._ks()):

    blob = b"NXS1" + nonce[16] + (data XOR keystream(KEY, nonce, len(data)))

    keystream(KEY, nonce, n) = concat(
        sha256(KEY || nonce || counter.to_bytes(8, "big")) for counter=0,1,2,...
    )[:n]

This is the primitive the artefact uses to seal its native blob. The legacy
branch (non-NXS1 data) is plain repeating-key XOR.

KEY STATUS: The key below is the exact tokenless reconstruction
(BLOB_KEY == the split-bootstrap Lagrange reconstruction). It is NOT the key
that sealed the shipped blob: the build additionally applied a customer/licence
mask (sha256("nx-customer:" + token.key_material)) and/or an operator shard
mask. Those secrets are withheld, so this build's ciphertext cannot be
decrypted from the workspace. seal() therefore reproduces the format/algorithm
exactly; pass the real key explicitly to match a licensed build's bytes.
"""
import hashlib

# Tokenless reconstruction: raw = S0 XOR S1; key = raw XOR sha256(build_id).
PRE_MASK_KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")
NXS1_KEY = PRE_MASK_KEY  # default; overwrite/override with the licensed key if known

def _stream(key, nonce, length):
    key = bytes(key)
    nonce = bytes(nonce)
    out = bytearray()
    ctr = 0
    while len(out) < length:
        out.extend(hashlib.sha256(key + nonce + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:length])

def keystream(seed, n, nonce=b""):
    """Return n bytes of the NXS1 keystream for `seed` (key) and `nonce`."""
    return _stream(seed, nonce, n)

def seal(data, nonce, key=None):
    """Seal data into an NXS1 envelope with a 16-byte nonce."""
    if key is None:
        key = NXS1_KEY
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != 16:
        nonce = nonce[:16].ljust(16, b"\x00")
    ct = bytes(x ^ y for x, y in zip(data, keystream(key, len(data), nonce)))
    return b"NXS1" + nonce + ct

def unseal(blob, key=None):
    """Inverse of seal(); mirrors _xor_decrypt's NXS1 branch."""
    if key is None:
        key = NXS1_KEY
    blob = bytes(blob)
    assert blob[:4] == b"NXS1", "not an NXS1 envelope"
    nonce, ct = blob[4:20], blob[20:]
    return bytes(x ^ y for x, y in zip(ct, keystream(key, len(ct), nonce)))
