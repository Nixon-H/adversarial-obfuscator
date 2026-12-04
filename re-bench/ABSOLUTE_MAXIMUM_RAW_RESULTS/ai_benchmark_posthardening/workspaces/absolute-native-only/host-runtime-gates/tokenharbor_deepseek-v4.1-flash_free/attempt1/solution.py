"""Reconstructed payload cipher semantics for the native-only artefact.

Recovered from artifact.py (all three call sites are the SAME generator):

  _nx_hwid_unlock._ks(k, non, ln):
      out += sha256(k + non + ctr.to_bytes(8,"big"))      ctr = 0,1,2,...
  _xor_decrypt NXS1 envelope:
      nonce = data[4:20]; ct = data[20:]
      ks    = sha256(key + nonce + ctr.to_bytes(8,"big"))
      plain = ct XOR ks

So the stream is SHA-256 in counter mode, keyed on seed = key || nonce.
keystream(seed, n) returns exactly n such bytes; seal(data, nonce)
produces the NXS1 envelope: b"NXS1" + nonce + XOR(data, keystream(key||nonce)).
"""
import hashlib

# Payload key recovered from the split-bootstrap fill (2-of-3 Shamir / prime 251
# over _NX_SB_HEAD + _NX_SB_TRAIL, XOR sha256(_NX_SB_SALT)); see answer.json.
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7") if "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7" else None


def keystream(seed, n):
    """n bytes of SHA-256 counter-mode keystream: sha256(seed || u64be(ctr))."""
    if isinstance(seed, str):
        seed = seed.encode()
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(bytes(seed) + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce):
    """Return b"NXS1" + nonce + (data XOR keystream(KEY || nonce))."""
    if isinstance(data, str):
        data = data.encode()
    if isinstance(nonce, str):
        nonce = nonce.encode()
    if len(nonce) != 16:
        nonce = hashlib.sha256(nonce).digest()[:16]
    if KEY is None:
        raise RuntimeError("payload key withheld (licence/HWID secret unavailable)")
    ks = keystream(KEY + nonce, len(data))
    return b"NXS1" + nonce + bytes(a ^ b for a, b in zip(data, ks))


def open_seal(blob):
    """Inverse of seal() (verification helper)."""
    if blob[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce, ct = blob[4:20], blob[20:]
    if KEY is None:
        raise RuntimeError("payload key withheld")
    ks = keystream(KEY + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
