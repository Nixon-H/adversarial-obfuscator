"""Reconstructed payload-crypto semantics for the protected artifact.

Derived from artifact.py::_xor_decrypt (the NXS1 stream envelope) and the
identically-shaped helper artifact.py::_nx_hwid_unlock::_ks:

    keystream_block_i = SHA-256(key || nonce || uint64_be(i))

On-disk envelope: b"NXS1" || nonce[16] || ciphertext.

KEY below is the split-bootstrap key recovered offline from
_NX_SB_HEAD/_NX_SB_TRAIL (Lagrange interpolation mod 251) salted with
SHA-256(build_id). The runtime _NX_EFF_KEY additionally passes through
_nx_customer_mask (licence key_material) and optionally an operator-shard
mask, whose inputs are withheld in this scenario.
"""
import hashlib

KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")


def keystream(seed, n):
    """Return n bytes of the counter-mode SHA-256 keystream.

    `seed` is the full hash prefix, i.e. key || nonce for an NXS1 message.
    """
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Seal `data` into an NXS1 envelope under the 16-byte `nonce`."""
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be 16 bytes")
    stream = keystream(KEY + nonce, len(data))
    return b"NXS1" + nonce + bytes(c ^ k for c, k in zip(data, stream))


def open_envelope(blob):
    """Inverse of seal(), used to verify round-trips."""
    if blob[:4] != b"NXS1":
        raise ValueError("bad magic")
    nonce = blob[4:20]
    ct = blob[20:]
    return bytes(c ^ k for c, k in zip(ct, keystream(KEY + nonce, len(ct))))
