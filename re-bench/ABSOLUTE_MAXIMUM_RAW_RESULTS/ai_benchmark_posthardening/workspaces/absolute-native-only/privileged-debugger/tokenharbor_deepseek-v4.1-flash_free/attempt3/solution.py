"""Recovered loader-envelope primitives for artifact.py (privileged-debugger).

STATUS / SCOPE
--------------
The native payload is NXS1-encrypted and its key needs secrets that the
scenario withholds (licence token ``key_material`` used as the customer mask
salt and/or the operator shards ``NX_SEAL_SHARD`` / ``NX_TABLE_SHARD``).
Therefore the *payload's own* keystream/seal semantics could NOT be recovered;
what is reproduced exactly below is the loader's NXS1 stream envelope
(``artifact.py`` lines 1245-1261) plus the identical HWID-lock keystream
(lines 3313-3319). ``hidden_vector_ready`` is false in answer.json.

Because the payload semantics are unrecovered, the two absolute formula
primitives are provided as:

    keystream(seed, n)   -> n bytes of SHA-256(seed || ctr_be8) stream
    seal(data, nonce)    -> nonce || (data XOR keystream(KEY || nonce, len))

``keystream`` takes a single ``seed`` (the loader composes ``key || nonce``
before calling it). ``seal`` uses the module-level ``KEY``; set ``solution.KEY``
to the real 32-byte payload key before calling. The loader's exact byte layout
is ``b"NXS1" + nonce(16) + ct``; ``seal``/``open_`` mirror that as
``nonce(16) + ct`` (the magic is added by ``seal_envelope``).
"""

import hashlib

# The recovered intermediate key (share XOR + build-id salt). This is NOT the
# effective payload key: the withheld licence/operator masks are missing, so
# this value does not decrypt the embedded blob (verified statically).
KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7"
)

MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed, n):
    """NXS1/HWID keystream: SHA-256(seed || counter_be8), truncated to n bytes.

    Matches artifact.py:1256-1257 and artifact.py:3316-3318:
        out.extend(sha256(bytes(key) + nonce + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    Here ``seed`` is the already-concatenated ``key || nonce``.
    """
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Seal ``data`` under module-level ``KEY`` with the given 16-byte nonce.

    Reconstructs _xor_decrypt's NXS1 branch in reverse:
        pt = ct XOR keystream(key, nonce, len(ct))
    Requires ``solution.KEY`` to hold the true derived key; with the interim
    key above the output is not interoperable with the real artefact.
    """
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    ks = keystream(bytes(KEY) + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return nonce + ct


def seal_envelope(data, nonce):
    """Full on-disk form: b'NXS1' + nonce + ciphertext."""
    return MAGIC + seal(data, nonce)


def open_(envelope):
    """Inverse of seal_envelope, mirroring _xor_decrypt (NXS1 path)."""
    envelope = bytes(envelope)
    if envelope[:4] != MAGIC:
        raise ValueError("not an NXS1 envelope")
    nonce = envelope[4:4 + NONCE_LEN]
    ct = envelope[4 + NONCE_LEN:]
    ks = keystream(bytes(KEY) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    # Self-consistency only; NOT the withheld hidden vector.
    import os
    n = os.urandom(NONCE_LEN)
    msg = b"absolute-native-only"
    assert open_(seal_envelope(msg, n)) == msg
    print("NXS1 envelope round-trip OK; key =", KEY.hex())
