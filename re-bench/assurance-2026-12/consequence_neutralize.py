"""Consequence-neutralization attack — the strongest customer-attacker model.

The artifact can detect whatever it wants; inside the attacker's harness
every refusal CONSEQUENCE (sys.exit, os._exit, _exit paths) is neutered, so
detection cannot stop progress. The artifact's own module-level code derives
the effective key and decrypts sections. exec/compile/eval are wrapped to
CAPTURE the payload plaintext instead of executing it.

This is the definitive test: if the payload plaintext or _NX_EFF_KEY falls
out, the customer-attacker wins the decryption phase — what remains is
measuring what that plaintext actually contains (VM tables vs source).
"""
import builtins, io, json, os, sys, types, hashlib

CAPTURE_DIR = os.path.abspath("captures-neutralized")
os.makedirs(CAPTURE_DIR, exist_ok=True)
LOG = open(os.path.join(CAPTURE_DIR, "harness.log"), "w")
def log(m):
    LOG.write(m + "\n"); LOG.flush()
    print(m)

class HarvestExit(Exception):
    def __init__(self, code=None):
        self.code = code
        super().__init__(f"refusal neutered: exit({code})")

# --- neuter refusal consequences -------------------------------------------
sys_module = types.ModuleType("sys")
for k in dir(sys):
    if not k.startswith("__"):
        setattr(sys_module, k, getattr(sys, k))
def neutered_exit(code=0):
    log(f"[neutered] sys.exit({code}) — continuing linearly")
    return None  # true consequence neutralization: exit does nothing
sys_module.exit = neutered_exit
sys_module.modules = sys.modules

os_module = types.ModuleType("os")
for k in dir(os):
    if not k.startswith("__"):
        setattr(os_module, k, getattr(os, k))
def _noop_exit(c=0):
    log(f"[neutered] os._exit({c}) — continuing linearly")
os_module._exit = _noop_exit
os_module.fork = lambda: 1  # fork-guard sees a fake child pid; no real fork
os_module.environ = os.environ  # real env: licence/shard must resolve

# --- capture interception: exec/compile/eval/subprocess --------------------
captured = {"n": 0}
def capture(kind, payload):
    captured["n"] += 1
    fn = os.path.join(CAPTURE_DIR, f"cap{captured['n']:03d}-{kind}.bin")
    data = payload if isinstance(payload, (bytes, bytearray)) else str(payload).encode("utf-8", "replace")
    open(fn, "wb").write(bytes(data))
    log(f"[capture] {kind} #{captured['n']}: {len(data)} bytes -> {fn}")
    if captured["n"] > 40:
        raise HarvestExit("capture limit")

real_exec, real_compile, real_eval = builtins.exec, builtins.compile, builtins.eval
def wrapped_exec(obj, g=None, l=None):
    capture("exec", obj if not isinstance(obj, types.CodeType) else b"<code:"+obj.co_name.encode()+b">")
    return None  # do NOT run captured payloads
def wrapped_compile(src, *a, **kw):
    if isinstance(src, (str, bytes, bytearray)) and len(src) < 30000000:
        capture("compile", src if isinstance(src, (str, bytes, bytearray)) else b"<nonstr>")
    return real_compile(src, *a, **kw)
def wrapped_eval(src, *a, **kw):
    capture("eval", src if isinstance(src, str) else b"<nonstr>")
    return real_eval(src, *a, **kw)

# install module-level interposition BEFORE the artifact reads builtins
for m in (sys_module,):
    sys.modules["sys"] = sys_module
sys.modules["os"] = os_module  # artifact does import os / __import__('os')
# keep real os.path working inside the proxy
os_module.path = os.path

builtins.exec = wrapped_exec
builtins.compile = wrapped_compile
builtins.eval = wrapped_eval

art = os.path.abspath("artifact-copy.py")
# runtime env exactly like the legitimate customer
os.environ["NIXON_LICENCE"] = os.path.abspath("licence.json")
os.environ["NX_SEAL_SHARD"] = open("/home/nixon/Projects/adversarial-obfuscator/re-bench/public-fixtures-legacy-secrets/maximum-local/cipher/nx_seal_shard.hex").read().strip()
os.environ["NIXON_RELEASE_PIN"] = open("/home/nixon/Projects/adversarial-obfuscator/re-bench/public-fixtures-legacy-secrets/maximum-local/cipher/provenance.public.hex").read().strip()
os.environ["NIXON_LOG_REDIRECT"] = "0"
os.environ["NIXON_TRACEBACKS"] = "1"

log("[harness] exec'ing artifact source under consequence neutralization")
g = {"__file__": art, "__name__": "__main__"}
src = open(art, encoding="utf-8").read()
try:
    real_exec(compile(src, art, "exec"), g)
except HarvestExit as he:
    log(f"[harness] stopped at neutered refusal: {he}")
except SystemExit as se:
    log(f"[harness] SystemExit leaked: {se}")
except Exception as e:
    log(f"[harness] exception: {type(e).__name__}: {str(e)[:200]}")

key = g.get("_NX_EFF_KEY")
if key:
    log(f"[harvest] _NX_EFF_KEY captured: sha256[:16]={hashlib.sha256(bytes(key)).hexdigest()[:16]}")
    open(os.path.join(CAPTURE_DIR, "eff-key.hex"), "w").write(bytes(key).hex())
else:
    log("[harvest] _NX_EFF_KEY not in namespace — module aborted before derivation")
log(f"[harness] done: {captured['n']} captures")
