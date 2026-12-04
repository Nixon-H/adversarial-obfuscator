"""Reconstructed payload cipher semantics (best-effort, static only).

Derived from artifact.py `_xor_decrypt` + `_nx_key_reconstruct`.
The NXS1 envelope is:  b"NXS1" + nonce(16) + (data XOR keystream(seed, len(data)))
where seed = key || nonce and the keystream is a SHA-256 counter stream.
"""
import hashlib


def keystream(seed, n):
    """Return n bytes of SHA-256 counter stream over `seed`.

    Out = H(seed || 0) || H(seed || 1) || ... truncated to n, counter is
    8-byte big-endian (mirrors artifact.py _xor_decrypt loop).
    """
    if isinstance(seed, str):
        seed = seed.encode()
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out += hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest()
        ctr += 1
    return bytes(out[:n])


# _NX_EFF_KEY (BLOB_KEY after customer/operator masks). For a licence-bound
# build this needs the licence sealing salt and is therefore withheld; set it
# to the value derived from _BLOB_S0 ^ _BLOB_S1 ^ sha256(_NX_BUILD_ID) when the
# build is not customer-bound.
KEY = b""


def seal(data, nonce):
    """NXS1-seal `data` under KEY with the given 16-byte `nonce`.

    Returns b"NXS1" + nonce + ciphertext.
    """
    data = bytes(data)
    nonce = bytes(nonce)
    ks = keystream(KEY + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return b"NXS1" + nonce + ct


def open_envelope(blob):
    """Inverse of seal (static reference for verification)."""
    assert blob[:4] == b"NXS1"
    nonce = blob[4:20]
    ct = blob[20:]
    ks = keystream(KEY + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
