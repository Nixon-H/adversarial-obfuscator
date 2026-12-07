#!/usr/bin/env python3
"""Local eth-tester/py-evm JSON-RPC bridge for licence-contract testing.

This is not a mocked ownerOf implementation: contract bytecode is compiled
from scripts/deploy_erc721_licence.py and executed by py-evm through
eth-tester. The HTTP layer only adapts JSON-RPC transport to the in-process
EVM backend, because eth-tester does not itself provide a server.
"""
import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from eth_tester import EthereumTester, PyEVMBackend
from eth_utils import keccak

ZERO = "0x" + "00" * 20

def hx(data):
    if isinstance(data, str):
        return data if data.startswith("0x") else "0x" + data
    return "0x" + bytes(data).hex()

def strip0x(x):
    return x[2:] if str(x).startswith("0x") else str(x)

def encode_call(signature, *values):
    sel = keccak(text=signature)[:4].hex()
    words=[]
    for v in values:
        if isinstance(v, str) and v.startswith("0x"):
            words.append(strip0x(v).lower().rjust(64,"0"))
        else:
            words.append(int(v).to_bytes(32,"big").hex())
    return "0x" + sel + "".join(words)

def norm_tx(tx):
    out = dict(tx or {})
    if "data" not in out and "input" in out:
        out["data"] = out.pop("input")
    return out

def deploy_contract(t, deployer, bytecode, gas_price=2_000_000_000):
    txh = t.send_transaction({"from": deployer, "data": hx(bytecode), "gas": 3_000_000,
                              "gas_price": gas_price, "value": 0})
    receipt = t.get_transaction_receipt(txh)
    if int(receipt.get("status", 0)) != 1:
        raise RuntimeError("deployment reverted")
    return receipt["contract_address"], receipt

def send(t, sender, to, data, gas=250_000):
    txh = t.send_transaction({"from": sender, "to": to, "data": data,
                              "gas": gas, "gas_price": 2_000_000_000, "value": 0})
    receipt = t.get_transaction_receipt(txh)
    return txh, receipt

def call(t, caller, to, data):
    return t.call({"from": caller, "to": to, "data": data})

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8545)
    ap.add_argument("--compiled", required=True)
    ap.add_argument("--state-out", required=True)
    ap.add_argument("--ready-file", required=True)
    args = ap.parse_args()

    compiled = json.load(open(args.compiled))
    tester = EthereumTester(backend=PyEVMBackend())
    accounts = tester.get_accounts()
    deployer = accounts[0]
    customer = accounts[1]
    attacker = accounts[2]
    chain_id = int(tester.backend.chain.chain_id)
    bytecode = compiled["bytecode"]

    contract, deploy_receipt = deploy_contract(tester, deployer, bytecode)
    owner_of_1 = encode_call("ownerOf(uint256)", 1)
    mint_1 = encode_call("mint(address,uint256)", customer, 1)
    burn_1 = encode_call("burn(uint256)", 1)

    tests=[]
    def record(name, ok, detail):
        tests.append({"name":name,"ok":bool(ok),"detail":str(detail)})

    # Contract-level negative/positive tests on the initial instance.
    try:
        call(tester, deployer, contract, owner_of_1)
        record("ownerOf_unminted_reverts", False, "call unexpectedly succeeded")
    except Exception as exc:
        record("ownerOf_unminted_reverts", "token does not exist" in str(exc), type(exc).__name__+": "+str(exc)[:160])
    try:
        _txh, bad_mint_receipt = send(tester, attacker, contract, mint_1)
        record("mint_by_non_owner_reverts", int(bad_mint_receipt.get("status",0))==0, "receipt_status="+str(bad_mint_receipt.get("status")))
    except Exception as exc:
        # LA-1201: count pass only for genuine revert-class failures;
        # encoding/backend/connectivity exceptions are INCONCLUSIVE, never pass
        revert_class = any(tok in type(exc).__name__.lower() for tok in ("revert", "validation", "transactionfailed"))
        if revert_class:
            record("mint_by_non_owner_reverts", True, type(exc).__name__+": "+str(exc)[:160])
        else:
            record("mint_by_non_owner_reverts", False, "INCONCLUSIVE non-revert exception counted nowhere as pass: "+type(exc).__name__+": "+str(exc)[:160])
    txh,mint_receipt=send(tester, deployer, contract, mint_1)
    record("mint_by_owner_succeeds", int(mint_receipt.get("status",0))==1, "gas_used="+str(mint_receipt.get("gas_used")))
    try:
        raw=call(tester, deployer, contract, owner_of_1)
        owner = ("0x"+bytes(raw).hex()[-40:]) if not isinstance(raw,str) else ("0x"+strip0x(raw)[-40:])
        record("ownerOf_minted_returns_customer", owner.lower()==customer.lower(), owner)
    except Exception as exc:
        record("ownerOf_minted_returns_customer", False, type(exc).__name__+": "+str(exc)[:160])
    try:
        _txh, double_mint_receipt = send(tester, deployer, contract, mint_1)
        record("double_mint_reverts", int(double_mint_receipt.get("status",0))==0, "receipt_status="+str(double_mint_receipt.get("status")))
    except Exception as exc:
        # LA-1201: count pass only for genuine revert-class failures;
        # encoding/backend/connectivity exceptions are INCONCLUSIVE, never pass
        revert_class = any(tok in type(exc).__name__.lower() for tok in ("revert", "validation", "transactionfailed"))
        if revert_class:
            record("double_mint_reverts", True, type(exc).__name__+": "+str(exc)[:160])
        else:
            record("double_mint_reverts", False, "INCONCLUSIVE non-revert exception counted nowhere as pass: "+type(exc).__name__+": "+str(exc)[:160])
    try:
        _txh, bad_burn_receipt = send(tester, attacker, contract, burn_1)
        record("burn_by_non_holder_reverts", int(bad_burn_receipt.get("status",0))==0, "receipt_status="+str(bad_burn_receipt.get("status")))
    except Exception as exc:
        # LA-1201: count pass only for genuine revert-class failures;
        # encoding/backend/connectivity exceptions are INCONCLUSIVE, never pass
        revert_class = any(tok in type(exc).__name__.lower() for tok in ("revert", "validation", "transactionfailed"))
        if revert_class:
            record("burn_by_non_holder_reverts", True, type(exc).__name__+": "+str(exc)[:160])
        else:
            record("burn_by_non_holder_reverts", False, "INCONCLUSIVE non-revert exception counted nowhere as pass: "+type(exc).__name__+": "+str(exc)[:160])

    # Deploy a second fresh instance for runtime licence binding, leaving token 1 minted.
    runtime_contract, runtime_deploy_receipt = deploy_contract(tester, deployer, bytecode)
    rtxh, rmint = send(tester, deployer, runtime_contract, mint_1)
    runtime_owner_raw = call(tester, deployer, runtime_contract, owner_of_1)
    runtime_owner = ("0x" + bytes(runtime_owner_raw).hex()[-40:]) if not isinstance(runtime_owner_raw, str) else ("0x" + strip0x(runtime_owner_raw)[-40:])
    record("runtime_instance_ownerOf1_customer", runtime_owner.lower()==customer.lower(), runtime_owner)

    # Burn token on first instance and verify revocation behavior there.
    try:
        send(tester, customer, contract, burn_1)
        try:
            call(tester, deployer, contract, owner_of_1)
            record("burn_then_ownerOf_reverts", False, "ownerOf still succeeded")
        except Exception as exc:
            record("burn_then_ownerOf_reverts", True, type(exc).__name__+": "+str(exc)[:160])
    except Exception as exc:
        record("burn_then_ownerOf_reverts", False, "burn call failed: "+type(exc).__name__+": "+str(exc)[:160])

    state = {
        "chain_id": chain_id,
        "chain_id_hex": hex(chain_id),
        "note": "py-evm/eth-tester local EVM; chain id is backend-native, not forced to 31337",
        "accounts": {"deployer":deployer,"customer":customer,"attacker":attacker},
        "test_contract": contract,
        "runtime_contract": runtime_contract,
        "token_id": 1,
        "customer": customer,
        "rpc_url": f"http://{args.host}:{args.port}",
        "contract_tests": tests,
        "deploy": {"gas_used": deploy_receipt.get("gas_used"), "runtime_gas_used": runtime_deploy_receipt.get("gas_used"), "mint_gas_used": rmint.get("gas_used")},
        "compiled_contract": compiled.get("contract_key"),
        "compiler": compiled.get("compiler"),
    }
    os.makedirs(os.path.dirname(args.state_out), exist_ok=True)
    with open(args.state_out,"w") as f: json.dump(state,f,indent=2)

    # LA-1202: one mutable eth-tester shared across HTTP threads
    _TESTER_LOCK = threading.Lock()

    def rpc(method, params):
        if method == "eth_chainId":
            return hex(chain_id)
        if method == "net_version":
            return str(chain_id)
        if method == "eth_call":
            tx = norm_tx((params or [{}])[0])
            # eth-tester accepts a transaction dict. Default sender avoids invalid missing-from validation.
            tx.setdefault("from", deployer)
            result = tester.call(tx)
            return hx(result)
        if method == "eth_blockNumber":
            return hex(tester.get_block_by_number("latest")["number"])
        if method == "eth_getCode":
            return hx(tester.get_code((params or [None])[0]))
        if method == "web3_clientVersion":
            return "eth-tester-pyevm/local-bridge"
        raise ValueError("unsupported method for licence bridge: "+method)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return
        def do_POST(self):
            try:
                # LA-1203: unbounded Content-Length let any local client make
                # each handler allocate arbitrary memory and hold a thread.
                ln=int(self.headers.get("Content-Length","0"))
                if ln > 1024 * 1024:
                    raise ValueError("request body exceeds 1 MiB bridge maximum")
                doc=json.loads(self.rfile.read(ln).decode("utf-8"))
                # LA-1202: eth-tester is a single mutable in-process EVM shared
                # across unsynchronized HTTP threads -- concurrent calls
                # interleave backend state access.  Serialize all rpc dispatch.
                with _TESTER_LOCK:
                    result=rpc(doc.get("method"),doc.get("params") or [])
                out={"jsonrpc":"2.0","id":doc.get("id"),"result":result}
                body=json.dumps(out,separators=(",",":"))
                self.send_response(200)
            except Exception as exc:
                body=json.dumps({"jsonrpc":"2.0","id":None,"error":{"code":-32000,"message":str(exc)}})
                self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

    server=ThreadingHTTPServer((args.host,args.port),Handler)
    with open(args.ready_file,"w") as f: f.write(json.dumps({"rpc_url":state["rpc_url"],"pid":os.getpid(),"chain_id":chain_id,"runtime_contract":runtime_contract,"customer":customer}))
    print(json.dumps({"ready":True,"rpc_url":state["rpc_url"],"chain_id":chain_id,"runtime_contract":runtime_contract,"customer":customer}),flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
