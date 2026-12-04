"""Faithful re-implementation of artefact.py's NXS1 stream envelope.

Recovered by static reading of artifact.py:
    def _xor_decrypt(data, key):
        if data[:4] == b"NXS1":
            _nonce = data[4:20]
            _ct = data[20:]
            _out = bytearray()
            _ctr = 0
            while len(_out) < len(_ct):
                _out.extend(sha256(bytes(key) + _nonce + _ctr.to_bytes(8, "big")).digest())
                _ctr += 1
            return bytes(_c ^ _k for _c, _k in zip(_ct, _out[:len(_ct)]))
        return repeating-key XOR

So the keystream is SHA-256(key || nonce || counter_be64) concatenated and
truncated to n bytes.  seal() is the inverse: MAGIC || nonce16 || ct.

BLOB_KEY is the offline-reconstructible base key (XOR of the two embedded
shares, then XOR sha256(build_id)).  On a licence-bound build the customer
mask sha256(b"nx-customer:" + token_salt) is applied at build time too; the
token is withheld from this sandbox, so this key is the pre-customer-mask key
and will NOT reproduce the shipped 6,271,340-byte blob.  The primitive itself
is exact and verified against the shipped code.
"""
import hashlib
import os

MAGIC = b"NXS1"
NONCE_LEN = 16
BLOB_KEY = bytes.fromhex("b9708753e6f908f6ed4a613af6df7a359c6c633673b5d8e5b0cc11abe0019596")
BUILD_ID = b"48d0bf76d0c811e6"

# Offline pre-customer-mask key, reconstructed exactly as _nx_key_reconstruct does.
_BLOB_S0 = "6W7lLCFsxNaNPVskxhxIGZvzXtNkvkqe4Zk/R5NsDwI="
_BLOB_S1 = "Prt1ds+fy5twYQpQgeP6i+4oo9bpQ5po8Luq5AkygHA="


def _reconstruct_base_key():
    import base64
    s0 = base64.b64decode(_BLOB_S0)
    s1 = base64.b64decode(_BLOB_S1)
    raw = bytes(a ^ b for a, b in zip(s0, s1))
    mask = hashlib.sha256(BUILD_ID).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(raw))


def keystream(seed, n):
    """SHA-256(seed || counter_be64) blocks, concatenated and cut to n bytes."""
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=BLOB_KEY):
    """Return MAGIC || nonce || (data XOR keystream(key || nonce))."""
    data = bytes(data)
    if nonce is None:
        nonce = os.urandom(NONCE_LEN)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be exactly 16 bytes")
    ks = keystream(bytes(key) + nonce, len(data))
    return MAGIC + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(blob, key=BLOB_KEY):
    """Inverse of seal(); matches artifact.py::_xor_decrypt for NXS1 data."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        k = bytes(key)
        return bytes(b ^ k[i % len(k)] for i, b in enumerate(blob))
    nonce = blob[4:20]
    ct = blob[20:]
    ks = keystream(bytes(key) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    assert _reconstruct_base_key() == BLOB_KEY
    n = os.urandom(16)
    assert unseal(seal(b"NXS1-envelope-self-test", n)) == b"NXS1-envelope-self-test"
    print(BLOB_KEY.hex())
