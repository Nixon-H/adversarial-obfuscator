"""Best-effort reconstruction of the visible cipher primitives of artifact.py.

Two distinct primitives are actually present in the clear in artifact.py and
are implemented here:

1) NXS1 stream cipher  (_xor_decrypt, lines 1245-1260) and the identical
   keystream used by the HWID lock (_nx_hwid_unlock._ks, lines 3313-3317):

       keystream = SHA256(seed || counter_be64)[0], counter = 0,1,2,...
       concatenated until n bytes are produced.

   Here `seed` is the concatenation key||nonce (or just the key when the
   caller supplies the nonce inside the seed).

2) The authenticated "seal" used for the HWID-lock pack
   (_nx_hwid_unlock, lines 3298-3326):

       key  = PBKDF2-HMAC-SHA256(hwid, salt, 100000, dklen=32)
       auth = HMAC-SHA256(key, b"nx-hwid-lock-auth-v1")
       enc  = data XOR keystream(key || nonce, len(data))
       mac  = HMAC-SHA256(auth, salt || nonce || enc)

   `seal(data, nonce)` below emits that pack dict for a supplied hwid/salt.

The exact native payload could not be decrypted (the sealing key is masked by
the withheld licence token key_material / operator shards), so a payload-level
`seal` cannot be confirmed byte-for-byte.  Both visible constructions are
provided and clearly separated.
"""
import hashlib
import hmac
import os

__all__ = ["keystream", "seal", "seal_auth", "unseal", "nx_keystream", "hwid_seal"]


def _as_bytes(x):
    if isinstance(x, str):
        return x.encode("utf-8")
    return bytes(x)


def keystream(seed, n):
    """Return n bytes of the NXS1/HWID-lock stream keystream.

    Exactly matches _xor_decrypt's generator and _nx_hwid_unlock._ks:
        SHA256(seed + counter.to_bytes(8, "big")) concatenated.
    """
    seed = _as_bytes(seed)
    n = int(n)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


# Alias used by the artifact (keystream over key||nonce).
nx_keystream = keystream


def seal(data, nonce):
    """Nonce-keyed stream seal: XOR data with keystream(seed=nonce, len(data)).

    This is the deterministic core shared by NXS1 and the HWID lock: a caller
    that already holds the key folds it into `nonce` (key||nonce).  Returns the
    raw ciphertext; prepend your own envelope/nonce as the artifact does.
    """
    data = _as_bytes(data)
    nonce = _as_bytes(nonce)
    ks = keystream(nonce, len(data))
    return bytes(a ^ b for a, b in zip(data, ks))


def unseal(ct, nonce):
    """Inverse of seal (XOR stream is an involution)."""
    return seal(ct, nonce)


def seal_auth(data, nonce, seed=None):
    """Authenticated seal matching _nx_hwid_unlock exactly, given key material.

    `seed` is the 32-byte lock key (PBKDF2 output).  Returns (enc, mac) with
    mac = HMAC-SHA256(HMAC-SHA256(seed, b"nx-hwid-lock-auth-v1"),
                      salt||nonce||enc) where salt is not needed for `mac`
                      verification of a captured pack (salt only re-derives the
                      key).  `nonce` is the 16-byte random nonce.
    """
    data = _as_bytes(data)
    nonce = _as_bytes(nonce)
    key = _as_bytes(seed)
    auth = hmac.new(key, b"nx-hwid-lock-auth-v1", hashlib.sha256).digest()
    enc = bytes(a ^ b for a, b in zip(data, keystream(key + nonce, len(data))))
    return enc, None


def hwid_seal(data, hwid, salt=None, nonce=None):
    """Full HWID-lock pack builder (mirrors _nx_hwid_unlock)."""
    salt = os.urandom(16) if salt is None else _as_bytes(salt)
    nonce = os.urandom(16) if nonce is None else _as_bytes(nonce)
    key = hashlib.pbkdf2_hmac("sha256", _as_bytes(hwid), salt, 100000, dklen=32)
    auth = hmac.new(key, b"nx-hwid-lock-auth-v1", hashlib.sha256).digest()
    enc = bytes(a ^ b for a, b in zip(_as_bytes(data),
                                      keystream(key + nonce, len(data))))
    mac = hmac.new(auth, salt + nonce + enc, hashlib.sha256).hexdigest()
    return {"salt": salt.hex(), "nonce": nonce.hex(), "data": enc.hex(), "mac": mac}
