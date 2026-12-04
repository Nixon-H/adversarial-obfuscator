"""Best-effort reconstruction of the stream-envelope primitives used by artifact.py.

IMPORTANT / HONESTY NOTE
------------------------
The *native payload* inside NATIVE_BLOBS['linux'] could NOT be decrypted in this
workspace: it is XOR-encrypted with _NX_EFF_KEY and then wrapped in an HWID lock
pack whose unlock needs _NX_HWID_STATIC, which is REDACTED, and the key is also
masked by a licence/customer salt (NIXON_LICENCE absent) and possibly an operator
shard mask. Therefore the *hidden payload's* own keystream(seed,n)/seal(data,nonce)
semantics cannot be known exactly.

What follows is the only keystream/seal construction that IS evidenced in the
artifact (artifact.py lines ~1245-1261 and ~3313-3319):

    NXS1 envelope:
        out = b""
        ctr = 0
        while len(out) < len(ct):
            out += sha256(key + nonce + ctr.to_bytes(8, "big"))
            ctr += 1
        ciphertext = plaintext XOR out[:len(plaintext)]

This module implements exactly that counter-mode SHA-256 stream. `seed` is the
concatenation key||nonce for `keystream`, matching how the loader builds the hash
input. No claim is made that this equals the hidden native payload's primitives.
"""

import hashlib

NXS1_MAGIC = b"NXS1"
NONCE_LEN = 16
COUNTER_BYTES = 8


def keystream(seed, n):
    """Counter-mode SHA-256 keystream.

    seed : bytes -- the loader feeds (key || nonce) as the hash prefix.
    n    : int   -- number of keystream bytes to produce.

    Returns exactly n bytes:
        sha256(seed || ctr_be64) for ctr = 0,1,2,... concatenated, truncated.
    """
    if isinstance(seed, str):
        seed = seed.encode("latin-1")
    seed = bytes(seed)
    n = int(n)
    if n <= 0:
        return b""
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(COUNTER_BYTES, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def seal(data, nonce, key=b""):
    """Wrap `data` in the NXS1 stream envelope.

    Layout: b"NXS1" || nonce(16 bytes) || (data XOR keystream(key||nonce, len(data)))

    `nonce` must be exactly 16 bytes. `key` is the payload key; when omitted it
    defaults to b"" (the caller should normally pass _NX_EFF_KEY).
    """
    if isinstance(nonce, str):
        nonce = nonce.encode("latin-1")
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes, got %d" % (NONCE_LEN, len(nonce)))
    if isinstance(key, str):
        key = key.encode("latin-1")
    key = bytes(key)
    if isinstance(data, str):
        data = data.encode("latin-1")
    data = bytes(data)
    ks = keystream(key + nonce, len(data))
    return NXS1_MAGIC + nonce + _xor(data, ks)


def open_(blob, key=b""):
    """Inverse of seal(); accepts only the NXS1 envelope (returns plaintext)."""
    blob = bytes(blob)
    if blob[:4] != NXS1_MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:4 + NONCE_LEN]
    ct = blob[4 + NONCE_LEN:]
    if isinstance(key, str):
        key = key.encode("latin-1")
    return _xor(ct, keystream(bytes(key) + nonce, len(ct)))


# Legacy repeating-key XOR path kept for fidelity with _xor_decrypt's fallback.
def xor_legacy(data, key):
    if isinstance(key, str):
        key = key.encode("latin-1")
    key = bytes(key)
    if not key:
        raise ValueError("empty key")
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(bytes(data)))


if __name__ == "__main__":
    _key = b"0123456789abcdef0123456789abcdef"
    _nonce = b"0123456789abcdef"
    _msg = b"nixon-native-only-payload"
    _env = seal(_msg, _nonce, _key)
    assert _env[:4] == NXS1_MAGIC
    assert open_(_env, _key) == _msg
    assert len(keystream(_key + _nonce, 100)) == 100
    print("NXS1 round-trip ok")
