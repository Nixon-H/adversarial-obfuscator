"""Reconstruction of the artefact payload cipher.
Derived statically from artifact.py `_nx_key_reconstruct` and `_xor_decrypt`.
Key derivation: BLOB_KEY = (b64(_BLOB_S0) XOR b64(_BLOB_S1)) XOR repeat(SHA-256(build_id)).
Envelope: b"NXS1" + nonce(16) + ct, where keystream is SHA-256(key+nonce+counter_be64) blocks.
"""
import hashlib
import base64

_BUILD_ID = "ba195e77341b702d"
_BLOB_S0 = "6c2HOc601Htz0NMWKJk832rODySoFWkD7c3Rryi887I="
_BLOB_S1 = "AeWNPcIF7eO6bQtzpXRxoLcnrM1IbX6apzPZe/jLoS0="
_NXS1 = b"NXS1"
_NONCE_LEN = 16


def _derive_key(build_id=_BUILD_ID, s0=_BLOB_S0, s1=_BLOB_S1):
    """Recombine XOR shares and apply the repeating build-id mask."""
    raw = bytes(a ^ b for a, b in zip(base64.b64decode(s0), base64.b64decode(s1)))
    mask = hashlib.sha256(build_id.encode()).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(raw))


KEY = _derive_key()


def keystream(seed, n):
    """Return n bytes of the SHA-256 counter-mode keystream for `seed`.

    Block i = SHA-256(seed || i.to_bytes(8, "big")). `seed` is the key
    concatenated with the nonce on the sealed envelope path.
    """
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _xor(data, seed):
    ks = keystream(seed, len(data))
    return bytes(d ^ k for d, k in zip(data, ks))


def seal(data, nonce, key=KEY):
    """Seal `data` under `key` with the NXS1 stream envelope."""
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != _NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % _NONCE_LEN)
    return _NXS1 + nonce + _xor(data, bytes(key) + nonce)


def open_(blob, key=KEY):
    """Open an NXS1 envelope produced by seal()."""
    blob = bytes(blob)
    if blob[:4] == _NXS1:
        nonce = blob[4:4 + _NONCE_LEN]
        ct = blob[4 + _NONCE_LEN:]
        return _xor(ct, bytes(key) + nonce)
    # legacy repeating-key XOR
    k = bytes(key)
    return bytes(c ^ k[i % len(k)] for i, c in enumerate(blob))


if __name__ == "__main__":
    import os
    msg = b"native-module-extraction reconstruction test"
    nonce = os.urandom(_NONCE_LEN)
    env = seal(msg, nonce)
    assert env[:4] == _NXS1
    assert open_(env) == msg
    print("KEY", KEY.hex())
    print("roundtrip ok, envelope", len(env), "bytes")
