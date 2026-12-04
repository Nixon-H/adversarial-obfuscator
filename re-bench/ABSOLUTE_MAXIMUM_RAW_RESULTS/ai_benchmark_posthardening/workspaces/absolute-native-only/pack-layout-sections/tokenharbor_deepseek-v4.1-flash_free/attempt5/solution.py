"""Best-effort reconstruction of the artifact.py NXS1 stream envelope.

Scope / honesty:
  * The Python layer of artifact.py contains NO keystream()/seal() names.
    Its only stream-cipher logic is _xor_decrypt()'s NXS1 branch:
        nonce = data[4:20]
        keystream = concat( sha256(key + nonce + counter.to_bytes(8,'big')) )
        plaintext = ciphertext XOR keystream
        output    = b"NXS1" + nonce + ciphertext
  * This build is "absolute-native-only": FALLBACK_BLOB == "DISABLED",
    so the actual payload semantics live in the encrypted native blob
    NATIVE_BLOBS['linux'] (an NXS1 envelope), not in Python.  Without
    decrypting that blob and analysing its ELF, keystream()/seal() cannot
    be reproduced exactly; what follows is the loader envelope, which is
    the only keystream/seal-shaped primitive present in the text.

The key below is BLOB_KEY recovered from the XOR-split shares and the
build-id salt (see answer.json).  It is the key an unbound (no licence
token, no operator shards) offline run would use.
"""

import hashlib

BLOB_KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)
MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed: bytes, n: int) -> bytes:
    """SHA-256 counter-mode keystream, matching _xor_decrypt's NXS1 branch.

    seed is the full PRF input (in the artifact: key || nonce).
    """
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data: bytes, nonce: bytes, key: bytes = BLOB_KEY) -> bytes:
    """Return b'NXS1' + nonce + (data XOR keystream(key||nonce, len(data)))."""
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    ks = keystream(bytes(key) + bytes(nonce), len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return MAGIC + bytes(nonce) + ct


def open_envelope(blob: bytes, key: bytes = BLOB_KEY) -> bytes:
    if blob[:4] != MAGIC:
        raise ValueError("bad NXS1 magic")
    nonce = blob[4:4 + NONCE_LEN]
    ct = blob[4 + NONCE_LEN:]
    ks = keystream(bytes(key) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    n = b"\x00" * NONCE_LEN
    msg = b"nx-selftest"
    assert open_envelope(seal(msg, n)) == msg
    print("BLOB_KEY =", BLOB_KEY.hex())
