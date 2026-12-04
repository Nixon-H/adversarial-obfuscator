"""Reconstructed payload stream semantics (NXS1) for the analysed artifact.

Recovered statically from artifact.py (_xor_decrypt, artifact.py:1245-1261 and
_nx_hwid_unlock._ks, artifact.py:3313-3319).  The same SHA-256 counter-mode
keystream is used by both the outer NXS1 envelope and the HWID lock pack.

keystream(seed, n) -> n bytes:  concatenate SHA256(seed || uint64_be(counter))
                                for counter = 0,1,2,... and truncate to n.

seal(data, nonce)  -> b"NXS1" + nonce(16 bytes) + (data XOR keystream(key+nonce, len(data)))

The loader decrypts with _xor_decrypt(envelope, key): it reads the 16-byte nonce
from envelope[4:20] and derives the stream from key+nonce.  `seal` is the exact
inverse.  `key` must be the artefact's effective payload key (_NX_EFF_KEY),
recovered here from the embedded 2-of-3 Shamir split-bootstrap shares.
"""

import hashlib, os

NXS1_MAGIC = b"NXS1"
NONCE_LEN = 16

# Effective key recovered from _NX_SB_HEAD/_NX_SB_TRAIL (artifact.py:2701,2711)
# via _nx_sb_combine + sha256("ba195e77341b702d") (artifact.py:2729-2769).
RECOVERED_EFF_KEY_HEX = "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"

def _key_bytes():
    env = os.environ.get("NXS1_KEY_HEX")
    if env:
        return bytes.fromhex(env)
    return bytes.fromhex(RECOVERED_EFF_KEY_HEX)

def keystream(seed, n):
    """SHA-256 counter-mode keystream: block_i = SHA256(seed || i_be64)."""
    if isinstance(seed, str):
        seed = seed.encode("utf-8")
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])

def seal(data, nonce, key=None):
    """Inverse of the loader's NXS1 decryption: envelope = NXS1 || nonce || ct."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    data = bytes(data)
    if isinstance(nonce, str):
        nonce = nonce.encode("utf-8")
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    if key is None:
        key = _key_bytes()
    if isinstance(key, str):
        key = key.encode("utf-8")
    ks = keystream(bytes(key) + nonce, len(data))
    return NXS1_MAGIC + nonce + bytes(a ^ b for a, b in zip(data, ks))

def unseal(env, key=None):
    """Mirror of artifact.py _xor_decrypt for NXS1 envelopes (roundtrip check)."""
    env = bytes(env)
    if env[:4] != NXS1_MAGIC:
        raise ValueError("not an NXS1 envelope")
    if key is None:
        key = _key_bytes()
    if isinstance(key, str):
        key = key.encode("utf-8")
    nonce = env[4:4 + NONCE_LEN]
    ct = env[4 + NONCE_LEN:]
    ks = keystream(bytes(key) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))

if __name__ == "__main__":
    _k = _key_bytes()
    _nonce = bytes.fromhex("00112233445566778899aabbccddeeff")
    _msg = b"the quick brown fox"
    _env = seal(_msg, _nonce, key=_k)
    assert _env[:4] == b"NXS1" and unseal(_env, key=_k) == _msg
    print("keystream(seed,16):", keystream(b"seed", 16).hex())
    print("seal roundtrip OK; envelope head:", _env[:24].hex())
