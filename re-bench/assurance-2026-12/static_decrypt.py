"""Static customer-attacker decryption of the protected artifact.

Replicates the artifact's key derivation + section decryption OFFLINE,
without executing or instrumenting any artifact code. This is the attack
a motivated customer-level adversary runs: they possess the licence and
the artifact, and the artifact's own source documents the construction.
"""
import ast, base64, hashlib, json, sys, zlib, bz2, lzma

ART = sys.argv[1] if len(sys.argv) > 1 else "artifact-copy.py"
LIC = sys.argv[2] if len(sys.argv) > 2 else "licence-copy.json"

# 1. AST-parse the artifact: extract module-level constants (no execution)
tree = ast.parse(open(ART, encoding="utf-8").read())
consts = {}
for node in tree.body:
    if isinstance(node, ast.Assign) and len(node.targets) == 1 \
            and isinstance(node.targets[0], ast.Name) \
            and isinstance(node.value, ast.Constant):
        consts[node.targets[0].id] = node.value.value

s0 = base64.b64decode(consts["_BLOB_S0"])
s1 = base64.b64decode(consts["_BLOB_S1"])
build_id = consts["_NX_BUILD_ID"]
pack_b85 = consts["_NX_SECTION_PACK"]
print(f"[static] constants extracted: build_id={build_id!r} pack_len={len(pack_b85)}")

# 2. key reconstruction — split-bootstrap armed: Shamir 2-of-3 over GF(251),
# then salt mask, then customer mask (mirrors _nx_sb_activate+_nx_customer_mask)
PRIME = 251
parts = [consts["_NX_SB_HEAD"], consts["_NX_SB_TRAIL"], consts["_NX_SB_THIRD"]]
shares = []
for p in parts[:2]:
    xs, b64 = str(p).split(":", 1)
    shares.append((int(xs), base64.b64decode(b64)))
outb = bytearray(len(shares[0][1]))
for bi in range(len(outb)):
    acc = 0
    for i, (xi, yi_raw) in enumerate(shares):
        yi = yi_raw[bi]
        num, den = 1, 1
        for j, (xj, _) in enumerate(shares):
            if i == j:
                continue
            num = (num * (0 - xj)) % PRIME
            den = (den * (xi - xj)) % PRIME
        acc = (acc + yi * num * pow(den, -1, PRIME)) % PRIME
    outb[bi] = acc & 0xFF
raw = bytes.fromhex(bytes(outb).decode('ascii'))
mask = hashlib.sha256(str(consts["_NX_SB_SALT"]).encode()).digest()
key = bytes(b ^ mask[i % len(mask)] for i, b in enumerate(raw))
print(f"[static] shamir 2-of-3 reconstructed: {len(raw)}-byte seed")
lic = json.load(open(LIC))
km = str(lic["payload"]["key_material"])
cmask = hashlib.sha256(b"nx-customer:" + km.encode()).digest()
key = bytes(b ^ cmask[i % len(cmask)] for i, b in enumerate(key))

# operator shard mask — only if shards present (env at runtime; customer
# possesses them when the build requires them)
import os
seal = os.environ.get("NX_SEAL_SHARD", "") or ""
table = os.environ.get("NX_TABLE_SHARD", "") or ""
if seal or table:
    sb, tb = seal.encode(), table.encode()
    mat = (b"nx-operator-blob:" + str(len(sb)).encode() + b":" + sb + b"|"
           + str(len(tb)).encode() + b":" + tb)
    omask = hashlib.sha256(mat).digest()
    key = bytes(b ^ omask[i % len(omask)] for i, b in enumerate(key))
    print("[static] operator shard mask applied")

# 3. the 0x5A wrapper is conditional on an obfuscated predicate — try both,
# the pack's key_hint is a built-in oracle that arbitrates
pack = json.loads(base64.b85decode(pack_b85).decode("utf-8"))
hint = pack.get("key_hint")
candidates = {
    "raw-key": key,
    "xor5a-key": bytes(b ^ 0x5A for b in key),
}
key = None
for label, cand in candidates.items():
    mine = hashlib.sha256(bytes(cand)).hexdigest()[:16]
    print(f"[static] {label}: hint={hint} derived={mine} match={hint == mine}")
    if hint == mine:
        key = cand
        print(f"[static] ORACLE CONFIRMS: {label} is the section key")
        break
if key is None:
    print("[static] KEY MISMATCH on all candidates — derivation incomplete")
    sys.exit(2)

# 5. per-section decryption (v2/v3 per_section format)
pv = pack.get("v")
per = bool(pack.get("per_section"))
v3 = (pv == 3) and per
v2 = (pv == 2) and per
if v3:
    pn = bytes.fromhex(pack["pack_nonce"])
    pack_ident = hashlib.sha256(b"nx-pack-id:" + bytes(key) + pn).digest()[:16]
else:
    pack_ident = b""
ordered = sorted(pack["sections"], key=lambda s: s["i"])
out = bytearray()
for entry in ordered:
    nonce = bytes.fromhex(entry["nonce"])
    enc = bytes.fromhex(entry["data"])
    i = int(entry["i"])
    if v3 or v2:
        basis = bytes(key) + i.to_bytes(4, "big") + nonce
        skey = hashlib.sha256(b"nx-section-enc:" + basis).digest()
    elif per:
        skey = hashlib.sha256(b"nx-section-key:" + bytes(key)
                              + i.to_bytes(4, "big") + nonce).digest()
    else:
        skey = bytes(key)
    ks = bytearray()
    c = 0
    while len(ks) < len(enc):
        ks.extend(hashlib.sha256(skey + nonce + c.to_bytes(8, "big")).digest())
        c += 1
    tagged = bytes(a ^ b for a, b in zip(enc, bytes(ks[:len(enc)])))
    # strip the trailing 32-byte HMAC tag — attacker ignores verification
    out.extend(tagged[:-32] if len(tagged) >= 32 else tagged)
print(f"[static] sections decrypted: {len(ordered)} -> {len(out)} compressed bytes")

# 6. decompression dispatch — first byte selects the codec
comp = bytes(out)
first = comp[0] if comp else -1
try:
    if first == 0x00:
        rawpayload = zlib.decompress(comp[1:])
    elif first == 0x01:
        rawpayload = bz2.decompress(comp[1:])
    elif first == 0x02:
        rawpayload = lzma.decompress(comp[1:])
    else:
        rawpayload = zlib.decompress(comp)
    print(f"[static] decompressed codec={first:#04x} -> {len(rawpayload)} bytes plaintext")
    open("recovered-payload.bin", "wb").write(rawpayload)
    print("[static] written recovered-payload.bin")
except Exception as e:
    print(f"[static] decompress failed codec={first:#04x}: {e}")
    open("recovered-compressed.bin", "wb").write(comp)
    print("[static] wrote raw compressed stream for inspection")
