"""
Best-effort reconstruction of the loader's symmetric primitives.

The protected native payload is withheld (see answer.json: hidden_vector_ready
= false), so this mirrors the two primitives that ARE visible in artifact.py:

  keystream(seed, n)  -- SHA-256 counter-mode stream (artifact.py:1250-1260)
                         block_i = sha256(seed + i.to_bytes(8,"big"))
  seal(data, nonce)   -- inverse of the NXS1 stream envelope produced by
                         artifact.py:_xor_decrypt (magic "NXS1" + nonce(16)
                         + data XOR keystream(key+nonce, len(data))).

KEY is only the build-salt portion of _NX_EFF_KEY.  The full runtime key is
additionally masked by the licence token's key_material (withheld), so a seal
made with this KEY will only reproduce a payload the loader can read when the
licence mask is empty (unbound build).  That limitation is intentional and
documented, not hidden.
"""
import hashlib, os

# key after XOR-split recombination and sha256(_NX_BUILD_ID) salt
# (artifact.py:1227-1237).  Customer/operator masks are NOT applied.
KEY = bytes.fromhex("11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")

MAGIC = b"NXS1"
NONCE_LEN = 16


def keystream(seed: bytes, n: int) -> bytes:
    """SHA-256 counter-mode keystream.  seed = key (+ nonce when enveloping)."""
    if isinstance(seed, str):
        seed = seed.encode()
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(bytes(seed) + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key: bytes = None) -> bytes:
    """Encrypt data under the NXS1 stream envelope: magic || nonce || ct."""
    if isinstance(data, str):
        data = data.encode()
    if isinstance(nonce, str):
        nonce = nonce.encode()
    nonce = bytes(nonce)
    if len(nonce) != NONCE_LEN:
        raise ValueError("nonce must be %d bytes" % NONCE_LEN)
    key = KEY if key is None else bytes(key)
    ks = keystream(key + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    return MAGIC + nonce + ct


def unseal(blob, key: bytes = None) -> bytes:
    if blob[:4] != MAGIC:
        raise ValueError("bad NXS1 magic")
    nonce = blob[4:4 + NONCE_LEN]
    ct = blob[4 + NONCE_LEN:]
    key = KEY if key is None else bytes(key)
    ks = keystream(key + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    n = os.urandom(NONCE_LEN)
    msg = b"hello"
    assert unseal(seal(msg, n)) == msg
    print("roundtrip ok", seal(msg, n).hex())
