"""Reconstruction of the artifact.py NXS1 payload envelope.

Recovered from _xor_decrypt (artifact.py lines 1245-1261):
  NXS1 || nonce(16) || ciphertext
  keystream block i = SHA-256(key || nonce || i.to_bytes(8,"big"))
  plaintext = ciphertext XOR keystream

The 32-byte key below is the key recovered from the XOR-split shares and the
2-of-3 split-bootstrap (both agree):
  11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7
"""
import hashlib

KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)
MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """Return n bytes of the artifact's SHA-256 counter keystream.

    seed is bytes (for the envelope this is KEY || nonce), n is the number
    of keystream bytes required.
    """
    if n < 0:
        raise ValueError("n must be >= 0")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out += hashlib.sha256(bytes(seed) + ctr.to_bytes(8, "big")).digest()
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Seal data into the NXS1 envelope with the recovered key."""
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be exactly %d bytes" % NONCE_LEN)
    data = bytes(data)
    ks = keystream(KEY + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return MAGIC + nonce + ct


def unseal(blob):
    """Inverse of seal(); mirrors _xor_decrypt's NXS1 branch."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:4 + NONCE_LEN]
    ct = blob[4 + NONCE_LEN:]
    ks = keystream(KEY + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    # self-check round trip
    n = bytes.fromhex("e4a5143c" + "00" * 12)
    msg = b"NXS1 self-test payload" * 4
    blob = seal(msg, n)
    assert blob[:4] == MAGIC and len(blob) == 4 + 16 + len(msg)
    assert unseal(blob) == msg
    print("ok", len(blob))
