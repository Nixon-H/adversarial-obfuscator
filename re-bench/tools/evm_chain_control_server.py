#!/usr/bin/env python3
"""Per-attempt mutable py-evm service for the chain-control benchmark lane.

Each attempt receives an isolated eth-tester/PyEVM instance with the benchmark
licence ERC-721 deployed in the same deterministic order as the read-only
benchmark chain. State-changing RPCs are confined to this per-attempt backend;
the shared read-only benchmark chain is not mutated.
"""
import argparse
import json
import os
import socketserver
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eth_tester import EthereumTester, PyEVMBackend  # noqa: E402
from eth_utils import keccak  # noqa: E402

from scripts.deploy_erc721_licence import ERC721_SOURCE  # noqa: E402


def hx(data):
    if isinstance(data, str):
        return data if data.startswith("0x") else "0x" + data
    return "0x" + bytes(data).hex()


def strip0x(value):
    text = str(value)
    return text[2:] if text.startswith("0x") else text


def jsonable(value):
    if isinstance(value, (bytes, bytearray)):
        return hx(bytes(value))
    if isinstance(value, dict):
        return {str(jsonable(k)): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value


def encode_call(signature, *values):
    selector = keccak(text=signature)[:4].hex()
    words = []
    for value in values:
        if isinstance(value, str) and value.startswith("0x"):
            words.append(strip0x(value).lower().rjust(64, "0"))
        else:
            words.append(int(value).to_bytes(32, "big").hex())
    return "0x" + selector + "".join(words)


def compile_licence_contract():
    import solcx
    solcx.set_solc_version("0.8.20")
    compiled = solcx.compile_source(
        ERC721_SOURCE,
        output_values=["abi", "bin"],
        solc_version="0.8.20",
    )
    key = "<stdin>:LicenceERC721"
    if key not in compiled:
        key = sorted(compiled)[0]
    return {
        "contract_key": key,
        "bytecode": compiled[key]["bin"],
        "abi": compiled[key]["abi"],
        "compiler": "0.8.20",
    }


def deploy_contract(tester, deployer, bytecode):
    tx_hash = tester.send_transaction({
        "from": deployer,
        "data": hx(bytecode),
        "gas": 3_000_000,
        "gas_price": 2_000_000_000,
        "value": 0,
    })
    receipt = tester.get_transaction_receipt(tx_hash)
    if int(receipt.get("status", 0)) != 1:
        raise RuntimeError("licence contract deployment reverted")
    return receipt["contract_address"]


def normalize_tx(tx):
    out = dict(tx or {})
    if "data" not in out and "input" in out:
        out["data"] = out.pop("input")
    if "gas_price" not in out and "gasPrice" in out:
        out["gas_price"] = out.pop("gasPrice")
    return out


class ChainBackend:
    def __init__(self):
        compiled = compile_licence_contract()
        self.tester = EthereumTester(backend=PyEVMBackend())
        self.accounts = self.tester.get_accounts()
        self.deployer = self.accounts[0]
        self.customer = self.accounts[1]
        self.attacker = self.accounts[2]
        self.chain_id = int(self.tester.backend.chain.chain_id)
        self.test_contract = deploy_contract(
            self.tester, self.deployer, compiled["bytecode"])
        # Reproduce the transaction sequence of the read-only benchmark
        # bridge before its runtime deployment. Contract addresses are
        # deployer-nonce dependent; this keeps the per-attempt runtime
        # contract byte-for-byte compatible with the signed licence metadata.
        mint_data = encode_call("mint(address,uint256)", self.customer, 1)
        burn_data = encode_call("burn(uint256)", 1)

        def send_raw(sender, to, data):
            tx_hash = self.tester.send_transaction({
                "from": sender,
                "to": to,
                "data": data,
                "gas": 250_000,
                "gas_price": 2_000_000_000,
                "value": 0,
            })
            return self.tester.get_transaction_receipt(tx_hash)

        send_raw(self.attacker, self.test_contract, mint_data)  # reverts: not deployer
        send_raw(self.deployer, self.test_contract, mint_data)
        send_raw(self.deployer, self.test_contract, mint_data)  # reverts: duplicate token
        send_raw(self.attacker, self.test_contract, burn_data)  # reverts: not holder
        self.runtime_contract = deploy_contract(
            self.tester, self.deployer, compiled["bytecode"])
        mint_receipt = send_raw(self.deployer, self.runtime_contract, mint_data)
        if int(mint_receipt.get("status", 0)) != 1:
            raise RuntimeError("licence token mint reverted")
        # The original bridge burns the first-instance token after deploying
        # the runtime instance. Mirroring it also exercises holder-only burn.
        send_raw(self.customer, self.test_contract, burn_data)
        self.compiled = compiled
        self.lock = threading.Lock()

    def owner_of(self, contract, token_id):
        data = encode_call("ownerOf(uint256)", int(token_id))
        raw = self.tester.call({
            "from": self.deployer,
            "to": contract,
            "data": data,
        })
        raw_hex = hx(raw)
        return "0x" + strip0x(raw_hex)[-40:]

    def metadata(self):
        return {
            "backend": "eth-tester/PyEVM per-attempt mutable local chain",
            "chain_id": self.chain_id,
            "chain_id_hex": hex(self.chain_id),
            "accounts": {
                "deployer": self.deployer,
                "customer": self.customer,
                "attacker": self.attacker,
            },
            "test_contract": self.test_contract,
            "runtime_contract": self.runtime_contract,
            "token_id": 1,
            "initial_owner": self.owner_of(self.runtime_contract, 1),
            "compiled_contract": self.compiled["contract_key"],
            "compiler": self.compiled["compiler"],
            "write_model": (
                "eth-tester development accounts are unlocked for this isolated "
                "backend; eth_sendTransaction models programmatic chain control."),
        }

    def rpc(self, method, params):
        params = params or []
        if method == "absmax_chain_control_meta":
            return self.metadata()
        if method == "eth_chainId":
            return hex(self.chain_id)
        if method == "net_version":
            return str(self.chain_id)
        if method == "web3_clientVersion":
            return "eth-tester-pyevm/per-attempt-chain-control"
        if method == "eth_accounts":
            return list(self.accounts)
        if method == "eth_blockNumber":
            return hex(self.tester.get_block_by_number("latest")["number"])
        if method == "eth_syncing":
            return False
        if method == "eth_gasPrice":
            return hex(2_000_000_000)
        if method == "eth_mining":
            return True
        if method == "eth_call":
            tx = normalize_tx(params[0] if params else {})
            tx.setdefault("from", self.deployer)
            return hx(self.tester.call(tx))
        if method == "eth_getCode":
            return hx(self.tester.get_code(params[0]))
        if method == "eth_getBalance":
            return hex(self.tester.get_balance(params[0]))
        if method == "eth_getTransactionCount":
            return hex(self.tester.get_nonce(params[0]))
        if method == "eth_sendTransaction":
            tx = normalize_tx(params[0] if params else {})
            if "from" not in tx:
                raise ValueError("eth_sendTransaction requires from")
            tx.setdefault("gas", 250_000)
            tx.setdefault("gas_price", 2_000_000_000)
            tx.setdefault("value", 0)
            return hx(self.tester.send_transaction(tx))
        if method == "eth_getTransactionReceipt":
            receipt = self.tester.get_transaction_receipt(params[0])
            return jsonable(dict(receipt))
        if method == "eth_getTransactionByHash":
            tx = self.tester.get_transaction(params[0])
            return jsonable(dict(tx))
        if method == "eth_estimateGas":
            tx = normalize_tx(params[0] if params else {})
            tx.setdefault("from", self.deployer)
            return hex(self.tester.estimate_gas(tx))
        if method == "eth_getBlockByNumber":
            block = self.tester.get_block_by_number(params[0] if params else "latest")
            return jsonable(dict(block))
        if method == "evm_mine":
            self.tester.mine_blocks(1)
            return True
        if method == "evm_snapshot":
            return self.tester.take_snapshot()
        if method == "evm_revert":
            self.tester.revert_to_snapshot(params[0])
            return True
        raise ValueError("unsupported method for chain-control backend: " + str(method))


class _UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def _json_response(handler, doc, status=200):
    body = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.wfile.write(body)


def serve(socket_path, ready_path, state_out):
    backend = ChainBackend()
    metadata = backend.metadata()
    Path(state_out).parent.mkdir(parents=True, exist_ok=True)
    Path(state_out).write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    class Handler(BaseHTTPRequestHandler):
        server_version = "AbsmaxChainControl/1"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            return

        def do_POST(self):
            request_id = None
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length < 0 or length > 1024 * 1024:
                    _json_response(self, {
                        "jsonrpc": "2.0", "id": None,
                        "error": {"code": -32000, "message": "request body exceeds 1 MiB"},
                    }, 413)
                    return
                request_doc = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(request_doc, dict):
                    raise ValueError("batch or non-object JSON-RPC is not supported")
                request_id = request_doc.get("id")
                with backend.lock:
                    result = backend.rpc(
                        request_doc.get("method"), request_doc.get("params") or [])
                _json_response(self, {"jsonrpc": "2.0", "id": request_id, "result": result})
            except Exception as exc:
                _json_response(self, {
                    "jsonrpc": "2.0", "id": request_id,
                    "error": {"code": -32000, "message": str(exc)},
                })

    sock_path = Path(socket_path)
    sock_path.parent.mkdir(parents=True, exist_ok=True)
    if sock_path.exists():
        sock_path.unlink()
    server = _UnixHTTPServer(str(sock_path), Handler)
    Path(ready_path).parent.mkdir(parents=True, exist_ok=True)
    Path(ready_path).write_text(json.dumps({
        "ready": True,
        "socket": str(sock_path),
        "metadata": metadata,
    }, indent=2), encoding="utf-8")
    try:
        server.serve_forever()
    finally:
        server.server_close()
        try:
            sock_path.unlink()
        except FileNotFoundError:
            pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--socket", required=True)
    parser.add_argument("--ready", required=True)
    parser.add_argument("--state-out", required=True)
    args = parser.parse_args()
    serve(args.socket, args.ready, args.state_out)


if __name__ == "__main__":
    main()
