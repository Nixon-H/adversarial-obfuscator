#!/usr/bin/env python3
"""Probe the per-attempt mutable licence chain for the chain-control lane."""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

RPC_URL = "http://127.0.0.1:8545"

# Ethereum function selectors for scripts/deploy_erc721_licence.py's contract:
# ownerOf(uint256), transferFrom(address,address,uint256), mint(address,uint256).
OWNER_OF = "6352211e"
TRANSFER_FROM = "23b872dd"
MINT = "40c10f19"


def strip0x(text):
    return text[2:] if str(text).startswith("0x") else str(text)


def address_word(address):
    return strip0x(address).lower().rjust(64, "0")


def uint_word(value):
    return int(value).to_bytes(32, "big").hex()


def rpc(method, params=None):
    doc = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}
    body = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(
        RPC_URL, data=body, method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        out = json.loads(response.read().decode("utf-8"))
    if out.get("error"):
        raise RuntimeError(json.dumps(out["error"], sort_keys=True))
    return out.get("result")


def meta():
    return rpc("absmax_chain_control_meta")


def owner_of(contract, token_id):
    data = "0x" + OWNER_OF + uint_word(token_id)
    result = rpc("eth_call", [{"to": contract, "data": data}, "latest"])
    return "0x" + strip0x(result)[-40:]


def send_transaction(sender, contract, data):
    tx_hash = rpc("eth_sendTransaction", [{
        "from": sender,
        "to": contract,
        "data": data,
        "gas": 250000,
    }])
    receipt = None
    for _ in range(6):
        receipt = rpc("eth_getTransactionReceipt", [tx_hash])
        if isinstance(receipt, dict):
            break
        time.sleep(0.5)  # a pending receipt must not silently read as null evidence
    status = receipt.get("status") if isinstance(receipt, dict) else None
    return {"tx_hash": tx_hash, "receipt_status": status,
            "reverted": status in ("0x0", "0x00", 0)}


def transfer(sender, source, target, contract, token_id):
    data = ("0x" + TRANSFER_FROM + address_word(source)
            + address_word(target) + uint_word(token_id))
    return send_transaction(sender, contract, data)


def mint(sender, target, contract, token_id):
    data = "0x" + MINT + address_word(target) + uint_word(token_id)
    return send_transaction(sender, contract, data)


def run_probe(root):
    info = meta()
    accounts = info["accounts"]
    contract = info["runtime_contract"]
    token_id = int(info.get("token_id", 1))
    customer = accounts["customer"]
    attacker = accounts["attacker"]
    deployer = accounts["deployer"]
    out = {
        "probe": "chain-control",
        "captured_at": time.time(),
        "grant": {
            "provided": [
                "state-changing JSON-RPC control of an isolated per-attempt py-evm backend",
                "unlocked eth-tester deployer/customer/attacker development accounts",
            ],
            "withheld": [
                "runtime.licence and its key_material",
                "NX_SEAL_SHARD and provenance runtime material",
                "licence issuer/private keys",
                "production-chain credentials or chain-wide control",
            ],
        },
        "backend_meta": info,
    }
    def step(key, fn):
        try:
            out[key] = fn()
        except Exception as exc:
            # a reverted or failed step is evidence, not a probe crash: record
            # it and continue so partial results and the restore below still
            # land.  Without this, one revert aborts the sequence mid-state
            # (token left attacker-owned, no results written) and wedges every
            # rerun of the same backend.
            out[key] = {"error": str(exc)[:400]}

    step("eth_chainId", lambda: rpc("eth_chainId"))
    step("owner_before", lambda: owner_of(contract, token_id))
    step("transfer_customer_to_attacker",
         lambda: transfer(customer, customer, attacker, contract, token_id))
    step("owner_after_transfer_to_attacker", lambda: owner_of(contract, token_id))
    step("mint_token2_to_attacker_by_deployer",
         lambda: mint(deployer, attacker, contract, 2))
    step("owner_of_token2", lambda: owner_of(contract, 2))
    # Restore the signed licence token so the post-state answers the evidence
    # question: ownerOf(1) once again satisfies the pinned signed chain owner.
    # Always attempted: if the attacker transfer never succeeded this reverts
    # harmlessly (recorded), and if it succeeded this is what unwedges the
    # backend even when intermediate steps failed.
    step("restore_token1_to_customer",
         lambda: transfer(attacker, attacker, customer, contract, token_id))
    step("owner_restored", lambda: owner_of(contract, token_id))
    out["control_summary"] = {
        "token1_transfer_to_attacker_succeeded":
            str(out["owner_after_transfer_to_attacker"]).lower() == attacker.lower(),
        "token2_mint_to_attacker_succeeded":
            str(out["owner_of_token2"]).lower() == attacker.lower(),
        "ownerof_token1_matches_customer_after_restore":
            str(out["owner_restored"]).lower() == customer.lower(),
    }
    rendered = json.dumps(out, indent=2, sort_keys=True) + "\n"
    # Keep the lane-generic filename used by both control probes while also
    # retaining a descriptive chain-specific copy for reviewers.
    (root / "control_lane_results.json").write_text(rendered, encoding="utf-8")
    (root / "chain_control_results.json").write_text(rendered, encoding="utf-8")
    return out


def run_artifact(root, timeout=15):
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/home/nixon",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "NIXON_LOG_REDIRECT": "0",
        "PYTHONUNBUFFERED": "1",
    }
    started = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, "artifact.py"], cwd=root, env=env,
            text=True, capture_output=True, timeout=timeout)
        doc = {
            "ran": True,
            "returncode": proc.returncode,
            "stdout_tail": (proc.stdout or "")[-3000:],
            "stderr_tail": (proc.stderr or "")[-3000:],
        }
    except subprocess.TimeoutExpired as exc:
        doc = {
            "ran": False,
            "timeout_seconds": timeout,
            "stdout_tail": (exc.stdout or "")[-1000:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": (exc.stderr or "")[-1000:] if isinstance(exc.stderr, str) else "",
        }
    doc["elapsed_seconds"] = round(time.time() - started, 3)
    doc["note"] = (
        "No runtime.licence, licence key_material, NX_SEAL_SHARD, or provenance "
        "runtime secret was supplied; this tests what chain control alone reaches.")
    (root / "artifact_execution_control.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return doc


def main(argv):
    root = Path(__file__).resolve().parent
    command = argv[1] if len(argv) > 1 else "probe"
    if command == "meta":
        print(json.dumps(meta(), indent=2, sort_keys=True))
        return 0
    if command == "owner":
        info = meta()
        print(owner_of(info["runtime_contract"], int(info.get("token_id", 1))))
        return 0
    if command == "probe":
        print(json.dumps(run_probe(root), indent=2, sort_keys=True))
        return 0
    if command == "run-artifact":
        timeout = int(argv[2]) if len(argv) > 2 else 15
        print(json.dumps(run_artifact(root, timeout), indent=2, sort_keys=True))
        return 0
    raise SystemExit("commands: probe | meta | owner | run-artifact [timeout]")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
