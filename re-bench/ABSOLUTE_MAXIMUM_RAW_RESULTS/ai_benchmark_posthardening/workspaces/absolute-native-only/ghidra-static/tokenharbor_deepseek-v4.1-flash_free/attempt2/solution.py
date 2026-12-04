"""Reconstruction of the artifact.py payload stream cipher.

Recovered strictly by static inspection of artifact.py (no execution).

The loader's NXS1 envelope is a SHA-256 counter-mode keystream XOR cipher:

    * artifact.py _xor_decrypt()  (lines 1250-1259)
          if data[:4] == b"NXS1":
              nonce = data[4:20]
              ct    = data[20:]
              ks    = SHA256(key + nonce + counter_be64) repeated
              plain = ct XOR ks

    * artifact.py _nx_key_reconstruct() (lines 1212-1237)
          raw   = b64(_BLOB_S0) XOR b64(_BLOB_S1)      # XOR-split shares
          mask  = SHA256(_NX_BUILD_ID.encode())        # per-build salt
          key   = raw XOR repeat(mask)
    * _nx_customer_mask() applies an optional customer/licence mask and an
      optional operator-shard mask. In this workspace no licence token and no
      NX_SEAL_SHARD/NX_TABLE_SHARD are present, so the effective key is the
      plain share-XOR result below.

Recovered BLOB_KEY (hex):
    11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7
"""

import base64
import hashlib

# --- key material exactly as embedded in artifact.py ------------------------
_NX_BUILD_ID = b"ba195e77341b702d"
_BLOB_S0 = "6c2HOc601Htz0NMWKJk832rODySoFWkD7c3Rryi887I="
_BLOB_S1 = "AeWNPcIF7eO6bQtzpXRxoLcnrM1IbX6apzPZe/jLoS0="
NXS1_MAGIC = b"NXS1"
NONCE_LEN = 16


def _recover_key():
    """Recombine the XOR-split shares and apply the build-id salt."""
    s0 = base64.b64decode(_BLOB_S0)
    s1 = base64.b64decode(_BLOB_S1)
    raw = bytes(a ^ b for a, b in zip(s0, s1))
    mask = hashlib.sha256(_NX_BUILD_ID).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(raw))


BLOB_KEY = _recover_key()  # 32 bytes


def keystream(seed, n):
    """NXS1 keystream: SHA-256(seed || counter_be64) blocks, truncated to n.

    `seed` is the cipher seed; for the NXS1 envelope it is BLOB_KEY || nonce.
    """
    seed = bytes(seed)
    if n < 0:
        raise ValueError("n must be >= 0")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def unseal(envelope, key=BLOB_KEY):
    """Inverse of seal(): recover plaintext from an NXS1 envelope."""
    envelope = bytes(envelope)
    if envelope[:4] != NXS1_MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = envelope[4:4 + NONCE_LEN]
    ct = envelope[4 + NONCE_LEN:]
    ks = keystream(bytes(key) + nonce, len(ct))
    return nonce, bytes(c ^ k for c, k in zip(ct, ks))


def seal(data, nonce):
    """NXS1 envelope: b'NXS1' || nonce(16) || XOR(data, keystream(key+nonce)).

    Matches artifact.py _xor_decrypt(): the stream seed is BLOB_KEY || nonce.
    """
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    data = bytes(data)
    ks = keystream(BLOB_KEY + nonce, len(data))
    return NXS1_MAGIC + nonce + bytes(d ^ k for d, k in zip(data, ks))


if __name__ == "__main__":
    # Self-test: round-trip through seal()/unseal().
    nonce = bytes.fromhex("e4a5143c30e9f0aa693c73a948d2cbcf")
    msg = b"self-test payload"
    env = seal(msg, nonce)
    n2, out = unseal(env)
    assert n2 == nonce and out == msg
    assert env[:4] == NXS1_MAGIC
    print("BLOB_KEY", BLOB_KEY.hex())
    print("round-trip ok, envelope len", len(env))
