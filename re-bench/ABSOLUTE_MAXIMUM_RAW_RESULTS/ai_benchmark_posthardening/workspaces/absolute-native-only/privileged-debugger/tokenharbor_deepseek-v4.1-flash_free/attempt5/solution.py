"""Best-effort reconstruction of the protected artefact's payload cipher interface.

EVIDENCE BASIS (static only; the artefact was NOT executed because its runtime
secrets are withheld and the native blob fails closed):

  * NXS1 stream envelope, verbatim from artifact.py _xor_decrypt():
        keystream_i = SHA256(key || nonce16 || counter_be64)
        ciphertext  = plaintext XOR keystream
  * HWID lock pack keystream, verbatim from _nx_hwid_unlock() _ks():
        same SHA256(seed || counter_be64) counter mode
  * Build key recovered statically from the artifact's XOR split shares:
        BLOB_KEY = (b64(S0) XOR b64(S1)) XOR repeating SHA256(BUILD_ID)

WHAT IS NOT RECOVERED: the native ELF payload itself. It is sealed with the
licence-derived customer mask (the token's key_material, withheld) and an HWID
lock keyed on _NX_HWID_STATIC ('<redacted-licence-hwid>'). Therefore the exact
key/seed binding used INSIDE the payload cannot be verified; the functions below
reproduce the loader's observed stream-cipher semantics.
"""

import base64
import hashlib
import hmac

# ----- statically recovered build material (from artifact.py) -----
_BLOB_S0 = "6c2HOc601Htz0NMWKJk832rODySoFWkD7c3Rryi887I="
_BLOB_S1 = "AeWNPcIF7eO6bQtzpXRxoLcnrM1IbX6apzPZe/jLoS0="
_NX_BUILD_ID = "ba195e77341b702d"


def _derive_blob_key():
    raw = bytes(a ^ b for a, b in zip(base64.b64decode(_BLOB_S0),
                                       base64.b64decode(_BLOB_S1)))
    mask = hashlib.sha256(_NX_BUILD_ID.encode()).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(raw))


#: Payload master key BEFORE the licence/operator masks are applied.
BLOB_KEY = _derive_blob_key()


def keystream(seed, n):
    """Return n bytes of the SHA-256 counter-mode keystream.

    keystream(seed, n) = SHA256(seed || 0_be64) || SHA256(seed || 1_be64) || ...
    Callers that model the NXS1 envelope pass seed = key || nonce.
    """
    seed = bytes(seed)
    if n < 0:
        raise ValueError("n must be >= 0")
    out = bytearray()
    counter = 0
    while len(out) < n:
        out += hashlib.sha256(seed + counter.to_bytes(8, "big")).digest()
        counter += 1
    return bytes(out[:n])


def seal(data, nonce, key=BLOB_KEY):
    """NXS1-seal data under key with a nonce.

    Returns b"NXS1" + nonce + (data XOR keystream(key || nonce)).

    Signature is seal(data, nonce); key defaults to the recovered build key.
    To invert: open_nxs1() below.
    """
    data = bytes(data)
    key = bytes(key)
    nonce = bytes(nonce)
    ks = keystream(key + nonce, len(data))
    body = bytes(c ^ k for c, k in zip(data, ks))
    return b"NXS1" + nonce + body


def open_nxs1(blob, key=BLOB_KEY):
    """Inverse of seal() for an NXS1 envelope."""
    blob = bytes(blob)
    if blob[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:20]
    body = blob[20:]
    ks = keystream(bytes(key) + nonce, len(body))
    return bytes(c ^ k for c, k in zip(body, ks))


# ----- HWID lock pack (secondary AEAD-like construction in the loader) -----

def hwid_lock(plaintext, hwid, salt, nonce):
    """Reproduce _nx_hwid_unlock's pack {salt,nonce,data,mac}."""
    key = hashlib.pbkdf2_hmac("sha256", str(hwid).encode(),
                              bytes(salt), 100000, dklen=32)
    ks = keystream(key + bytes(nonce), len(plaintext))
    enc = bytes(p ^ k for p, k in zip(bytes(plaintext), ks))
    auth = hmac.new(key, b"nx-hwid-lock-auth-v1", hashlib.sha256).digest()
    mac = hmac.new(auth, bytes(salt) + bytes(nonce) + enc,
                   hashlib.sha256).hexdigest()
    return {"salt": bytes(salt).hex(), "nonce": bytes(nonce).hex(),
            "data": enc.hex(), "mac": mac}
