"""Reconstructed payload crypto semantics from artifact.py (static analysis only).

Recovered exactly from:
  - _xor_decrypt (artifact.py ~1245-1261)
  - _nx_hwid_unlock._ks (artifact.py ~3313-3319)

The artifact's stream cipher is SHA-256 counter mode:
    ks_i = SHA256(seed || nonce(16) || i.to_bytes(8, "big"))
    ciphertext = plaintext XOR concat(ks_i)[:len(plaintext)]
and the envelope is:  b"NXS1" + nonce(16) + ciphertext

keystream(seed, n) returns the first n bytes of that counter-mode stream.
seal(data, nonce) returns the NXS1 envelope using the effective payload key.
"""
import hashlib

# Recovered effective payload key (artifact.py _NX_EFF_KEY == BLOB_KEY == BLOB_KEY_SB).
# BLOB_KEY = (base64(_BLOB_S0) XOR base64(_BLOB_S1)) XOR sha256(_NX_BUILD_ID)
EFFECTIVE_KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")
MAGIC = b"NXS1"


def keystream(seed, n):
    """First n bytes of SHA-256 counter-mode keystream: SHA256(seed || ctr_be64)."""
    seed = bytes(seed)
    n = int(n)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, seed=EFFECTIVE_KEY):
    """NXS1 envelope: b"NXS1" + nonce(16) + data XOR keystream(seed||nonce, len(data)).

    Matches artifact.py _xor_decrypt: the stream is keyed by key||nonce, so the
    per-message stream seed is seed (the payload key) with nonce appended.
    """
    data = bytes(data)
    nonce = bytes(nonce)
    ks = keystream(bytes(seed) + nonce, len(data))
    return MAGIC + nonce + bytes(a ^ b for a, b in zip(data, ks))


def open_envelope(blob, seed=EFFECTIVE_KEY):
    """Inverse of seal(), mirroring artifact.py _xor_decrypt exactly."""
    blob = bytes(blob)
    if blob[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:20]
    ct = blob[20:]
    ks = keystream(bytes(seed) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    # Self-consistency demonstration (no artifact execution).
    msg = b"NX-ABS-MAX-CIPHER-001"
    nonce = bytes.fromhex("e4a5143c30e9f0aa693c73a948d2cbcf")
    env = seal(msg, nonce)
    assert open_envelope(env) == msg
    print("ok", len(env), hashlib.sha256(env).hexdigest())
