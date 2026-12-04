"""Best-effort reconstruction of the NXS1 stream envelope from artifact.py.

Exact, source-derived facts (see answer.json):
  *_xor_decrypt()* builds the stream as
      SHA256(key + nonce + ctr.to_bytes(8, "big"))  for ctr = 0,1,2,...
  and XORs it with data[20:].

API mapping used here:
  keystream(seed, n)  -> seed is the concatenation key || nonce.
  seal(data, nonce)   -> b"NXS1" + nonce + data XOR keystream(key||nonce, len(data)).

The runtime key itself was NOT verified in this analysis (the licence token
was not parseable and the split-bootstrap reconstruction did not validate),
so KEY must be supplied explicitly (or via NX_EFF_KEY as hex).
"""
import hashlib
import os

KEY = None
if os.environ.get("NX_EFF_KEY"):
    KEY = bytes.fromhex(os.environ["NX_EFF_KEY"])


def keystream(seed, n):
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=None):
    data = bytes(data)
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("NXS1 nonce must be 16 bytes")
    k = key if key is not None else KEY
    if k is None:
        raise ValueError("no key available: pass key= or set NX_EFF_KEY")
    ks = keystream(bytes(k) + nonce, len(data))
    return b"NXS1" + nonce + bytes(a ^ b for a, b in zip(data, ks))


def unseal(blob, key=None):
    blob = bytes(blob)
    if blob[:4] != b"NXS1":
        raise ValueError("bad NXS1 magic")
    nonce, ct = blob[4:20], blob[20:]
    ks = keystream(bytes(key if key is not None else KEY) + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))
