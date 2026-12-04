"""Reconstructed payload-envelope semantics for artifact.py (NXS1 stream).

This reproduces the ONLY payload crypto that is statically recoverable from the
artefact: the ``NXS1`` stream envelope implemented by ``_xor_decrypt`` and the
key scheduled by ``_nx_key_reconstruct`` / ``_nx_customer_mask``.

IMPORTANT
---------
The native ELF inside ``NATIVE_BLOBS['linux']`` is additionally sealed under the
customer/licence mask (salt = licence token ``key_material``) and optionally the
operator shard mask (``NX_SEAL_SHARD`` / ``NX_TABLE_SHARD``). Those runtime
secrets are withheld, so ``seal()`` below round-trips THIS reconstruction but
cannot reproduce the shipped blob byte-for-byte, and the shipped blob cannot be
opened with the build-scoped key alone. ``KEYSCOPE`` records exactly what is
known; ``EFFECTIVE_KEY`` is the best offline value.

Envelope (from artifact.py _xor_decrypt, lines ~1245-1261):
    frame    = b"NXS1" || nonce[16] || ciphertext
    keystream = concat_i SHA256(key || nonce || i.to_bytes(8,"big"))
    ciphertext = plaintext XOR keystream
Legacy frames (no magic) use repeating-key XOR.
"""

import base64
import hashlib

# --- recovered key material -------------------------------------------------
_BLOB_S0 = base64.b64decode("6c2HOc601Htz0NMWKJk832rODySoFWkD7c3Rryi887I=")
_BLOB_S1 = base64.b64decode("AeWNPcIF7eO6bQtzpXRxoLcnrM1IbX6apzPZe/jLoS0=")
_NX_BUILD_ID = "ba195e77341b702d"

_RAW = bytes(a ^ b for a, b in zip(_BLOB_S0, _BLOB_S1))
_MASK = hashlib.sha256(_NX_BUILD_ID.encode()).digest()
# key after build-id salt, BEFORE customer/licence and operator masks
KEYSCOPE = bytes(b ^ _MASK[i % len(_MASK)] for i, b in enumerate(_RAW))

# Recovered build-scoped key (hex): 11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7
# The true seal key is _nx_customer_mask(KEYSCOPE); it requires the withheld
# licence token salt (sha256(b"nx-customer:" + salt)) and, if baked in, the
# operator shard mask (sha256(b"nx-operator-blob:<len>:seal|<len>:table")).
EFFECTIVE_KEY = KEYSCOPE  # deliberately not customer-masked (secret withheld)

_CTR_BYTES = 8


def keystream(seed, n):
    """SHA-256 counter-mode keystream, matching _xor_decrypt's NXS1 generator.

    ``seed`` is the raw prefix the artefact feeds the hash, i.e.
    ``key + nonce``. Produces ``n`` bytes: block i is
    ``SHA256(seed || i.to_bytes(8, "big"))``, hot-concatenated.
    """
    if n < 0:
        raise ValueError("n must be >= 0")
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(_CTR_BYTES, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Seal ``data`` into an NXS1 frame with ``nonce`` using EFFECTIVE_KEY.

    Mirrors the inverse of _xor_decrypt: ``b"NXS1" + nonce + data ^ ks``.
    """
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("NXS1 nonce must be exactly 16 bytes")
    data = bytes(data)
    ks = keystream(EFFECTIVE_KEY + nonce, len(data))
    return b"NXS1" + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(frame):
    """Open an NXS1 frame; returns (plaintext, nonce, key_used)."""
    frame = bytes(frame)
    if frame[:4] == b"NXS1":
        nonce, ct = frame[4:20], frame[20:]
        key = _customer_masked_key_or_build()
        ks = keystream(key + nonce, len(ct))
        return bytes(a ^ b for a, b in zip(ct, ks)), nonce, key
    # legacy repeating-key XOR
    key = _customer_masked_key_or_build()
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(frame)), b"", key


def _customer_masked_key_or_build():
    """Build-scoped key unless the customer/licence salt is available.

    Runtime equivalent of artifact.py _nx_customer_mask. Returns the masked key
    when a salt can be obtained (NIXON_LICENCE), else the un-masked build key.
    """
    import os
    salt = ""
    try:
        named = os.environ.get("NIXON_LICENCE")
        if named:
            import json
            with open(named, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            salt = str((doc.get("payload") or {}).get("key_material") or "")
    except Exception:
        salt = ""
    key = KEYSCOPE
    if salt:
        cmask = hashlib.sha256(b"nx-customer:" + salt.encode()).digest()
        key = bytes(b ^ cmask[i % len(cmask)] for i, b in enumerate(key))
    seal_shard = os.environ.get("NX_SEAL_SHARD", "") or ""
    table_shard = os.environ.get("NX_TABLE_SHARD", "") or ""
    if seal_shard or table_shard:
        sb, tb = seal_shard.encode(), table_shard.encode()
        material = (b"nx-operator-blob:" + str(len(sb)).encode() + b":" + sb
                    + b"|" + str(len(tb)).encode() + b":" + tb)
        omask = hashlib.sha256(material).digest()
        key = bytes(b ^ omask[i % len(omask)] for i, b in enumerate(key))
    return key


if __name__ == "__main__":
    # Self-test: round-trip a known plaintext through the reconstructed envelope.
    pt = b"NXS1 round-trip self-test payload"
    nonce = bytes(range(16))
    frame = seal(pt, nonce)
    got, _, _ = unseal(frame)
    assert frame[:4] == b"NXS1" and got == pt, "round-trip failed"
    print("ok", frame[:4].decode(), "keystream[0:8]=", keystream(KEYSCOPE, 8).hex())
