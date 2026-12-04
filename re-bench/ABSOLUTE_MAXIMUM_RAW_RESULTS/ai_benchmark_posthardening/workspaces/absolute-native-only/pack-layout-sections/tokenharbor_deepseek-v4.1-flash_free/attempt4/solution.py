"""Reconstructed payload crypto semantics for the pack-layout-sections /
absolute-native-only artefact (artifact.py).

EVIDENCE (non-executing read of artifact.py):
  * _xor_decrypt (NXS1 branch) and the _ks() helper inside _nx_hwid_unlock both
    build a keystream as:
        block_i = SHA256(key || nonce || i.to_bytes(8, "big"))
        plaintext = ciphertext XOR keystream
  * The NXS1 envelope on the wire is:  b"NXS1" || nonce(16 bytes) || ciphertext
  * The envelope key is _NX_EFF_KEY, reconstructed from XOR shares _BLOB_S0/
    _BLOB_S1 and from the 2-of-3 Shamir shares _NX_SB_HEAD/_NX_SB_TRAIL/_NX_SB_THIRD
    (both reconstruct the same 32-byte key).

Only the keystream/seal shape is recovered. The *build-time* sealing key was
masked with the licence-token key_material (see _nx_customer_mask), which is
not present in this workspace, so the shipped native blob cannot be opened
offline; the KEY below is the embedded post-reconstruction key.
"""
import hashlib

# Embedded payload key: XOR(_BLOB_S0,_BLOB_S1) ^ SHA256("ba195e77341b702d")
# (identical to the Shamir 2-of-3 reconstruction _nx_sb_activate()).
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")


def keystream(seed, n):
    """Counter-mode SHA-256 keystream of exactly `n` bytes.

    `seed` is the full per-message prefix (key||nonce). Matches the artifact's
    SHA256(key + nonce + counter.to_bytes(8,"big")) construction.
    """
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out += hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest()
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=None):
    """Return the NXS1 stream envelope: b"NXS1" + nonce(16) + XOR(data,keystream).

    Uses the embedded KEY unless overridden. Mirrors _xor_decrypt/_ks exactly.
    """
    key = KEY if key is None else bytes(key)
    nonce = bytes(nonce)
    ks = keystream(key + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(bytes(data), ks))
    return b"NXS1" + nonce + ct


def unseal(blob, key=None):
    key = KEY if key is None else bytes(key)
    if bytes(blob[:4]) != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce = bytes(blob[4:20])
    ct = bytes(blob[20:])
    ks = keystream(key + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
