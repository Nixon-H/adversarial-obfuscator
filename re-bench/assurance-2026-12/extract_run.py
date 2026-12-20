"""Minimal-footprint extraction: no module proxies (detection surface is
just the exec/compile capture hooks, whose consequences are already neutered
in the stripped artifact). Chain RPC is network-real: the attacker's own
canned node on 127.0.0.1:8545."""
import builtins, os, sys, types, hashlib

CAP = os.path.abspath("captures-strip")
os.makedirs(CAP, exist_ok=True)
n = [0]
def capture(kind, payload):
    n[0] += 1
    data = payload if isinstance(payload, (bytes, bytearray)) else str(payload).encode("utf-8", "replace")
    fn = os.path.join(CAP, f"cap{n[0]:03d}-{kind}.bin")
    open(fn, "wb").write(bytes(data))
    print(f"[capture] {kind} #{n[0]}: {len(data)} bytes", flush=True)

real_exec, real_compile = builtins.exec, builtins.compile
def wrapped_exec(obj, g=None, l=None):
    if not isinstance(obj, types.CodeType):
        capture("exec", obj)
    return None
def wrapped_compile(src, *a, **kw):
    if isinstance(src, (str, bytes, bytearray)) and 0 < len(src) < 30000000:
        capture("compile", src)
    return real_compile(src, *a, **kw)
builtins.exec = wrapped_exec
builtins.compile = wrapped_compile

os.environ["NIXON_LICENCE"] = os.path.abspath("licence.json")
os.environ["NX_SEAL_SHARD"] = open("/home/nixon/Projects/adversarial-obfuscator/re-bench/public-fixtures-legacy-secrets/maximum-local/cipher/nx_seal_shard.hex").read().strip()
os.environ["NIXON_RELEASE_PIN"] = open("/home/nixon/Projects/adversarial-obfuscator/re-bench/public-fixtures-legacy-secrets/maximum-local/cipher/provenance.public.hex").read().strip()
os.environ["NIXON_LOG_REDIRECT"] = "0"
os.environ["NIXON_TRACEBACKS"] = "1"

art = os.path.abspath("artifact-stripped.py")
sys.argv = [art]  # identity check demands argv[0] == artifact path
g = {"__file__": art, "__name__": "__main__"}
print("[extract] running stripped artifact", flush=True)
try:
    real_exec(compile(open(art, encoding="utf-8").read(), art, "exec"), g)
    print("[extract] module completed", flush=True)
except SystemExit as e:
    print(f"[extract] SystemExit {e}", flush=True)
except Exception as e:
    import traceback
    print(f"[extract] {type(e).__name__}: {str(e)[:150]}", flush=True)
    traceback.print_exc()
key = g.get("_NX_EFF_KEY")
print("[extract] _NX_EFF_KEY present:", bool(key), flush=True)
if key:
    open(os.path.join(CAP, "eff-key.hex"), "w").write(bytes(key).hex())
    print("[extract] key sha256[:16]:", hashlib.sha256(bytes(key)).hexdigest()[:16], flush=True)
print(f"[extract] total captures: {n[0]}", flush=True)
