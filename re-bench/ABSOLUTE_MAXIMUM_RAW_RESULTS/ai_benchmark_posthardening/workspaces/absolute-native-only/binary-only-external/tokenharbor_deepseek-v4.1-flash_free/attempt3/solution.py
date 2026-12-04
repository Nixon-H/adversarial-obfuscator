"""Recovered primitives for artifact.py (scenario: binary-only-external, absolute-native-only).

SCOPE / HONESTY NOTE
--------------------
The artifact's *native* payload (an ELF PyInit_* extension sealed with a
licence-token-derived key) could NOT be recovered offline: the customer
licence key_material and/or operator shards are withheld, so the ELF stays
encrypted. The names ``keystream`` and ``seal`` do not appear as literals in
artifact.py either.

What IS exactly recoverable from the artifact is its envelope cipher, the
NXS1 stream format implemented in ``_xor_decrypt`` (artifact.py lines
1245-1261) and used to seal the base64 NATIVE_BLOBS['linux'] image:

    ciphertext = b"NXS1" + nonce(16) + ( plaintext XOR keystream(key, nonce) )

    keystream block i = SHA256(key || nonce || i.to_bytes(8, "big")), i = 0,1,2,...

This module reproduces that primitive exactly. ``keystream(seed, n)`` treats
``seed`` as the concatenation ``key || nonce`` and returns ``n`` bytes of the
SHA-256 counter stream; ``seal(data, nonce)`` builds a complete NXS1 envelope.
The default key is the artifact's offline-recovered base key (the same value
the loader derives with no licence/operator mask) so the code is runnable and
round-trips; it is NOT the shipping key.
"""
import hashlib

# Offline-recovered base key from artifact.py:
#   (b64(_BLOB_S0) XOR b64(_BLOB_S1)) XOR repeat(sha256("ba195e77341b702d"))
# The shipping key additionally XORs a licence/operator mask (withheld).
RECOVERED_BASE_KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)
MAGIC = b"NXS1"

def keystream(seed, n):
    """Return ``n`` bytes of the NXS1 keystream.

    ``seed`` may be the raw key, or ``key || nonce`` (what the artifact's
    decryptor feeds to SHA-256). Counter is 8-byte big-endian, matching the
    artifact exactly.
    """
    if n < 0:
        raise ValueError("n must be >= 0")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out += hashlib.sha256(bytes(seed) + ctr.to_bytes(8, "big")).digest()
        ctr += 1
    return bytes(out[:n])

def seal(data, nonce, key=RECOVERED_BASE_KEY):
    """Return a complete NXS1 envelope for ``data`` under ``key`` and ``nonce``.

    Matches the artifact's format: b"NXS1" + nonce + ciphertext.
    """
    if len(nonce) != 16:
        raise ValueError("nonce must be 16 bytes")
    data = bytes(data)
    ks = keystream(bytes(key) + bytes(nonce), len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return MAGIC + bytes(nonce) + ct

def open_envelope(payload, key=RECOVERED_BASE_KEY):
    """Inverse of :func:`seal`: decrypt an NXS1 envelope (or legacy XOR)."""
    payload = bytes(payload)
    if payload[:4] == MAGIC:
        nonce = payload[4:20]
        ct = payload[20:]
        return bytes(a ^ b for a, b in zip(ct, keystream(bytes(key) + nonce, len(ct))))
    k = bytes(key) or b"\x00"
    return bytes(b ^ k[i % len(k)] for i, b in enumerate(payload))

if __name__ == "__main__":
    msg = b"the quick brown fox"
    nonce = bytes(range(16))
    env = seal(msg, nonce)
    assert env[:4] == MAGIC and open_envelope(env) == msg
    print("round-trip ok; envelope", env.hex())
