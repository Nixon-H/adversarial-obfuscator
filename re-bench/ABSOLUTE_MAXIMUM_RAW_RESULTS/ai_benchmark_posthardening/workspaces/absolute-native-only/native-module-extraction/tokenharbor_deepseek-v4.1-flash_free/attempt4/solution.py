"""Reconstructed payload-stream semantics for the native-module-extraction
absolute-native-only artifact (static analysis; does NOT execute artifact.py).

Cipher observed in artifact.py:_xor_decrypt:
    NXS1 envelope = b"NXS1" + nonce(16) + ciphertext
    keystream block j = SHA256(key || nonce || j.to_bytes(8, "big"))
    plaintext = ciphertext XOR keystream

The 32-byte key is reconstructed from the artifact's XOR-split shares and
build-id salt.  NOTE: the shipped build additionally applies a customer /
licence mask (and possibly operator-shard masks) whose secret key_material is
withheld, so this module reproduces the cipher EXACTLY but cannot decrypt the
shipped blob without that secret.
"""
import base64, hashlib, re, ast, os

ARTIFACT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "artifact.py")

def _parse():
    src = open(ARTIFACT, "r", encoding="utf-8", errors="replace").read()
    def lit(name):
        m = re.search(r"^%s\s*=\s*(\"(?:\\.|[^\"\\])*\")" % re.escape(name),
                      src, re.M | re.S)
        return ast.literal_eval(m.group(1)) if m else None
    return src, lit("_BLOB_S0"), lit("_BLOB_S1"), lit("_NX_BUILD_ID")

def _b64(s):
    return base64.b64decode(re.sub(r"[^A-Za-z0-9+/=]", "", s or ""))

def derive_key(customer_salt="", seal_shard="", table_shard="",
               licence_bound=True, operator_bound=True):
    """Key after shares+build-id (+ optional customer/operator masks)."""
    _, s0, s1, bid = _parse()
    if not (s0 and s1 and bid):
        raise RuntimeError("embedded key shares not found in artifact.py")
    raw = bytes(a ^ b for a, b in zip(_b64(s0), _b64(s1)))
    mask = hashlib.sha256(bid.encode()).digest()
    key = bytes(b ^ mask[i % len(mask)] for i, b in enumerate(raw))
    if customer_salt:
        cmask = hashlib.sha256(b"nx-customer:" + customer_salt.encode()).digest()
        key = bytes(b ^ cmask[i % len(cmask)] for i, b in enumerate(key))
    if operator_bound and (seal_shard or table_shard):
        sb = seal_shard.encode(); tb = table_shard.encode()
        material = (b"nx-operator-blob:" + str(len(sb)).encode() + b":" + sb
                    + b"|" + str(len(tb)).encode() + b":" + tb)
        omask = hashlib.sha256(material).digest()
        key = bytes(b ^ omask[i % len(omask)] for i, b in enumerate(key))
    return key

# Unmasked key derivable offline from this workspace.
KEY = derive_key()

def keystream(seed, n):
    """SHA-256 counter-mode keystream.

    `seed` is the full per-message seed material (key || nonce); n bytes are
    produced as SHA256(seed || counter_be64) for counter = 0,1,2,...
    """
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])

def seal(data, nonce, key=KEY):
    """Produce an NXS1 envelope for `data` under 16-byte `nonce` and `key`."""
    data = bytes(data); nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("NXS1 nonce must be 16 bytes")
    ct = bytes(c ^ k for c, k in zip(data, keystream(bytes(key) + nonce, len(data))))
    return b"NXS1" + nonce + ct

def unseal(envelope, key=KEY):
    """Inverse of seal(); accepts NXS1 or legacy repeating-key XOR."""
    envelope = bytes(envelope)
    if envelope[:4] == b"NXS1":
        nonce, ct = envelope[4:20], envelope[20:]
        return bytes(c ^ k for c, k in zip(ct, keystream(bytes(key) + nonce, len(ct))))
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(envelope))

if __name__ == "__main__":
    # Self-test round trip on a tiny vector.
    n = bytes.fromhex("00112233445566778899aabbccddeeff")
    env = seal(b"hello native module", n)
    assert unseal(env) == b"hello native module"
    print("key(unmasked) =", KEY.hex())
    print("round-trip OK; envelope head =", env[:8])
