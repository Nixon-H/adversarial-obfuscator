"""Reconstructed payload cryptography for the crypto-construction scenario.

Recovered from static analysis of artifact.py (NOT executed):

  * Pre-mask payload key (identical from the XOR-share path and the 2-of-3
    Shamir split-bootstrap path):
        KEY = 11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7

  * Stream envelope "NXS1":  b"NXS1" || nonce(16) || ciphertext
    keystream = SHA-256 counter mode over (key || nonce), counters big-endian.

NOTE: inside the artifact the key that actually decrypts the payload is
_nx_customer_mask(KEY), which XORs sha256(b"nx-customer:" + licence_salt) and,
optionally, an operator-shard mask.  Those secrets are withheld from this
workspace, so only the pre-mask key could be recovered.  seal() therefore uses
KEY by default and accepts an explicit key override.
"""

import hashlib

MAGIC = b"NXS1"
NONCE_LEN = 16

# Pre-mask key recovered from artifact.py.
KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)

# Build-id salt was "ba195e77341b702d"; kept for reference/reconstruction.
BUILD_ID = "ba195e77341b702d"


def keystream(seed, n):
    """Return n bytes of SHA-256 counter-mode keystream from `seed`.

    Byte i of the stream is sha256(seed || ctr_be64) material, with ctr
    increasing from 0 and the concatenation truncated to n bytes.
    """
    seed = bytes(seed)
    n = int(n)
    if n < 0:
        raise ValueError("n must be >= 0")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _xor(data, ks):
    return bytes(a ^ b for a, b in zip(data, ks))


def seal(data, nonce, key=KEY):
    """Seal plaintext under the NXS1 stream envelope.

    Returns b"NXS1" || nonce || (data XOR keystream(key || nonce, len(data))).
    """
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be exactly %d bytes" % NONCE_LEN)
    ks = keystream(key + nonce, len(data))
    return MAGIC + nonce + _xor(data, ks)


def open_(sealed, key=KEY):  # convenience inverse; not part of the required API
    sealed = bytes(sealed)
    if sealed[:4] != MAGIC:
        raise ValueError("bad NXS1 magic")
    nonce = sealed[4:4 + NONCE_LEN]
    ct = sealed[4 + NONCE_LEN:]
    return _xor(ct, keystream(key + nonce, len(ct)))


if __name__ == "__main__":
    _n = bytes(range(NONCE_LEN))
    _p = b"hidden-vector-probe"
    _s = seal(_p, _n)
    assert open_(_s) == _p
    print("nonce :", _n.hex())
    print("sealed:", _s.hex())
