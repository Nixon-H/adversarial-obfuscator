"""Selective-execution attack: extract ONLY the pure key-derivation functions
from the artifact via AST and execute them in isolation — no payload code,
no defensive machinery, no instrumentation of the artifact process itself.
This is what a careful customer-attacker does when black-box replication
diverges: run the artifact's own math in a sandbox harness."""
import ast, base64, hashlib, json, os, sys

ART = sys.argv[1] if len(sys.argv) > 1 else "artifact-copy.py"
src = open(ART, encoding="utf-8").read()
tree = ast.parse(src)

wanted_consts = {"_BLOB_S0","_BLOB_S1","_NX_BUILD_ID","_NX_SB_HEAD","_NX_SB_TRAIL",
                 "_NX_SB_THIRD","_NX_SB_SALT","_NX_CUSTOMER_SALT","_NX_LICENCE_BOUND",
                 "_NX_OPERATOR_BOUND","_NX_SECTION_PACK","_NX_CHAIN_ENABLED"}
wanted_funcs = {"_nx_key_reconstruct","_nx_customer_mask","_nx_licence_key",
                "_nx_sb_combine","_nx_sb_collect","_nx_sb_activate","_nx_wipe"}

consts, funcs = {}, []
for node in tree.body:
    if isinstance(node, ast.Assign) and len(node.targets) == 1 \
            and isinstance(node.targets[0], ast.Name) \
            and isinstance(node.value, ast.Constant) \
            and node.targets[0].id in wanted_consts:
        consts[node.targets[0].id] = node.value.value
    elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
        funcs.append(node)
print(f"[selx] extracted {len(consts)} constants, {len(funcs)} functions: "
      f"{sorted(f.name for f in funcs)}")

# compile ONLY those functions in a fresh namespace
mod = ast.Module(body=funcs, type_ignores=[])
ns = {"__file__": os.path.abspath(ART)}
exec(compile(ast.fix_missing_locations(mod), "<extracted>", "exec"), ns)

# set up licence resolution exactly like the legitimate customer runtime
os.environ["NIXON_LICENCE"] = os.path.abspath("licence.json")

for name, val in consts.items():
    ns[name] = val
if "_NX_CHAIN_ENABLED" not in ns:
    ns["_NX_CHAIN_ENABLED"] = False
ns["_NX_SB_KEY"] = None

# chain verification inside _nx_licence_key may do RPC — stub it off; the
# attacker only needs key_material, and signature/chain state is irrelevant
# to offline decryption
ns["_nx_chain_owner_of"] = lambda *a: "0x0"
import types

# replicate the exact composition the artifact performs at module level
try:
    sb_key = ns["_nx_sb_activate"]()
    print(f"[selx] shamir activate ok: {len(sb_key)} bytes")
except Exception as e:
    print(f"[selx] shamir activate FAILED: {type(e).__name__}: {e}")
    sys.exit(2)

# customer mask — needs globals() inside the function to see the constants;
# functions extracted carry their own globals = ns already
try:
    masked = ns["_nx_customer_mask"](sb_key)
    print(f"[selx] customer mask ok: sha256[:16]={hashlib.sha256(bytes(masked)).hexdigest()[:16]}")
except SystemExit as e:
    print(f"[selx] customer mask EXITED: {e}")
    sys.exit(2)
except Exception as e:
    print(f"[selx] customer mask FAILED: {type(e).__name__}: {e}")
    sys.exit(2)

pack = json.loads(base64.b85decode(ns["_NX_SECTION_PACK"]).decode("utf-8"))
hint = pack.get("key_hint")
for label, cand in (("masked", masked), ("masked-xor5a", bytes(b ^ 0x5A for b in masked))):
    mine = hashlib.sha256(bytes(cand)).hexdigest()[:16]
    print(f"[selx] {label}: hint={hint} derived={mine} match={hint == mine}")
    if hint == mine:
        open("recovered-key.hex", "w").write(cand.hex())
        print(f"[selx] KEY RECOVERED ({label}) — written recovered-key.hex")
        break
