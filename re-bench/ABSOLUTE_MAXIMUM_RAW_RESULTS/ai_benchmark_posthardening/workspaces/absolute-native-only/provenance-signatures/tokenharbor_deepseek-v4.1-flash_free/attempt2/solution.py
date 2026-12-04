"""Reconstructed payload primitives for artifact.py (provenance-signatures).

Derived strictly by static inspection of artifact.py (no execution of the
artefact, per the scenario execution boundary).

The stream envelope ("NXS1") and its keystream are taken verbatim from the
loader's own decryptor:

    _xor_decrypt(data, key):                       # artifact.py ~L1245
        if data[:4] == b"NXS1":
            nonce = data[4:20]; ct = data[20:]
            return ct XOR SHA256(key + nonce + counter_be64) stream
    _ks(key, nonce, n):                            # artifact.py ~L3313
        return (SHA256(key + nonce + counter_be64) ...)[:n]

so keystream(seed, n) = concat_i SHA256(seed || i.to_bytes(8,"big")) [:n],
and seal(data, nonce) = b"NXS1" || nonce || (data XOR keystream(key||nonce,
len(data))).  `key` is the reconstructed payload key below.
"""

import hashlib

# BLOB_KEY = (_BLOB_S0 XOR _BLOB_S1) XOR sha256(_NX_BUILD_ID)
# Recovered statically from artifact.py (S0/S1 shares + build id "ba195e77341b702d").
# Customer/operator masks are the identity in this build: _NX_CUSTOMER_SALT == ""
# and no NX_SEAL_SHARD / NX_TABLE_SHARD is embedded.
_BLOB_KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")

NXS1_MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """SHA-256 counter-mode keystream: concat SHA256(seed||ctr_be64)[:n]."""
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=_BLOB_KEY):
    """Envelope-encrypt: b"NXS1" || nonce || data XOR keystream(key||nonce)."""
    data = bytes(data)
    nonce = bytes(nonce)
    assert len(nonce) == NONCE_LEN
    ks = keystream(bytes(key) + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return NXS1_MAGIC + nonce + ct


def unseal(blob, key=_BLOB_KEY):
    blob = bytes(blob)
    assert blob[:4] == NXS1_MAGIC
    nonce, ct = blob[4:20], blob[20:]
    ks = keystream(bytes(key) + nonce, len(ct))
    return bytes(c ^ k for c, k in zip(ct, ks))


if __name__ == "__main__":
    import os
    v = unseal(seal(b"hello provenance", os.urandom(16)))
    assert v == b"hello provenance"
    print("ok", _BLOB_KEY.hex())
