"""Reconstructed payload semantics from static analysis of artifact.py.

Evidence (all references are to artifact.py):
  * _xor_decrypt() NXS1 branch (approx. lines 1245-1260) defines the stream
    envelope:  data[:4]==b"NXS1", data[4:20]=16-byte nonce, data[20:]=ciphertext,
    keystream = SHA256(key || nonce || counter.to_bytes(8,"big")) chained.
  * _nx_hwid_unlock()/`_ks` (approx. lines 3298-3326) uses the identical
    SHA256(key || nonce || counter_be8) construction.

Recovered build key:
  _BLOB_S0 ^ _BLOB_S1 = e8280a040cb13998c9bdd8658ded4d7fdde9a3e9e07817994afe08d4d077529f
  mask = sha256(_NX_BUILD_ID = "ba195e77341b702d")
  BLOB_KEY = 11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7
The customer mask is the identity here because _NX_CUSTOMER_SALT == "" and no
NIXON_LICENCE token is present; the operator mask is the identity because
NX_SEAL_SHARD / NX_TABLE_SHARD are unset.
"""

import hashlib

MAGIC = b"NXS1"
NONCE_LEN = 16

# Recovered effective payload key (NXS1 stream-envelope key).
KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)


def keystream(seed, n):
    """Return n bytes of the NXS1 keystream.

    Mirrors artifact.py:  out = SHA256(seed || counter_be8) repeated/truncated.
    `seed` is the concatenation the caller uses; for the NXS1 envelope it is
    ``KEY + nonce`` (see seal below).
    """
    if isinstance(seed, str):
        seed = seed.encode()
    seed = bytes(seed)
    out = bytearray()
    c = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + c.to_bytes(8, "big")).digest())
        c += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Seal ``data`` into an NXS1 stream envelope with a 16-byte ``nonce``.

    Returns b"NXS1" + nonce + (data XOR keystream(KEY + nonce, len(data))),
    matching artifact.py's _xor_decrypt NXS1 reader exactly.
    """
    if isinstance(data, str):
        data = data.encode()
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    ks = keystream(KEY + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return MAGIC + nonce + ct


if __name__ == "__main__":
    # Deterministic self-vector (algorithm-only; no withheld secret needed).
    d = b"absolute-native-only"
    n = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    assert keystream(b"seed", 4) == hashlib.sha256(b"seed" + (0).to_bytes(8, "big")).digest()[:4]
    assert seal(d, n)[:4] == MAGIC and seal(d, n)[4:20] == n
    print(seal(d, n).hex())
