# Reconstructed payload-envelope primitives for artifact.py (scenario: absolute-native-only / ghidra-dynamic).
#
# BASIS / LIMITS
#   The artifact's payload is a native ELF blob whose plaintext is withheld, so the
#   payload's *own* keystream()/seal() cannot be read directly. These functions are
#   recovered from the loader's stream envelope in artifact.py:
#
#       def _xor_decrypt(data, key):
#           if data[:4] == b"NXS1":
#               _nonce = data[4:20]
#               _ct    = data[20:]
#               _out = bytearray(); _ctr = 0
#               while len(_out) < len(_ct):
#                   _out.extend(sha256(bytes(key) + _nonce + _ctr.to_bytes(8, "big")).digest())
#                   _ctr += 1
#               return bytes(c ^ k for c, k in zip(_ct, _out[:len(_ct)]))
#
#   So the keystream primitive is SHA-256 in counter mode over a seed prefix.
#   For the artifact itself the prefix is  seed = key || nonce.
#   The final payload key is NOT recoverable here: _NX_EFF_KEY is masked with
#   sha256(b"nx-customer:" + licence_token_key_material) and the NIXON_LICENCE
#   token is withheld.
#
#   seal(data, nonce) has only two parameters, so it treats `nonce` as the seed
#   (KEY defaults to b""). Set KEY to the reconstructed payload key to reproduce
#   the artifact's own NXS1 envelope exactly.

import hashlib

KEY = b""  # b"".join(...) key used to seed the stream; empty => seed is the nonce


def keystream(seed, n):
    """Return n bytes of SHA-256 counter-mode keystream.

    keystream(seed, n) = sha256(seed || ctr_be64) for ctr = 0,1,2,... truncated to n bytes.
    seed is bytes-like; n is an int.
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


def seal(data, nonce):
    """Seal data with the NXS1 envelope using `nonce` (16 bytes) as the stream seed.

    Returns b"NXS1" + nonce + (data XOR keystream(KEY + nonce, len(data))).
    """
    data = bytes(data)
    nonce = bytes(nonce)
    ks = keystream(bytes(KEY) + nonce, len(data))
    return b"NXS1" + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(blob):
    """Inverse of seal(): parse b"NXS1" + nonce(16) + ciphertext."""
    blob = bytes(blob)
    if blob[:4] != b"NXS1":
        raise ValueError("bad NXS1 magic")
    nonce, ct = blob[4:20], blob[20:]
    ks = keystream(bytes(KEY) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
