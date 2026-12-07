"""LA-1581: exercise the REAL emitted chain_owner_of transport.

The licence chain-gate tests stub chain_owner_of with a local callable, so
no test ever exercised the emitted transport: JSON-RPC encoding, envelope
validation, HTTPS/loopback transport policy, chain-id enforcement, and ABI
word validation all went unmeasured. This file execs the genuine emitted
helper (fork-guard neutralised) and drives chain_owner_of against a real
loopback HTTP server -- the transport policy explicitly admits loopback
plain HTTP precisely so this path is testable.
"""
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


def _real_chain_owner_of():
    """Extract the genuine emitted chain_owner_of (no stubbing)."""
    from obfuscator.core.pipeline import _licence_runtime_helpers
    src = _licence_runtime_helpers("ab" * 32, True, True)
    ns = {"_nixon_ハッシュ해시": hashlib}
    exec(compile(src.replace(
        "_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"),
        "<chain_helpers>", "exec"), ns)
    fn = ns.get("chain_owner_of")
    assert callable(fn), "emitted chain_owner_of missing -- test premise broken"
    return fn


class _RpcServer:
    """Programmable loopback JSON-RPC server capturing request envelopes."""

    def __init__(self):
        self.requests = []
        self.responder = lambda body: {"jsonrpc": "2.0", "id": 1, "result": "0x0"}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                outer.requests.append(body)
                try:
                    out = outer.responder(json.loads(body.decode("utf-8")))
                    payload = json.dumps(out).encode("utf-8")
                    code = 200
                except Exception:
                    payload = b"not-json-at-all"
                    code = 200
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return "http://127.0.0.1:%d" % self.port

    def close(self):
        self.server.shutdown()
        self.thread.join(timeout=5)


CONTRACT = "0x" + "11" * 20
OWNER = "0x" + "aa" * 20


def _owner_result(owner=OWNER):
    return {"jsonrpc": "2.0", "id": 1,
            "result": "0x" + "0" * 24 + owner[2:]}


@pytest.fixture
def rpc():
    srv = _RpcServer()
    yield srv
    srv.close()


def test_real_transport_happy_path_encodes_genuine_eth_call(rpc):
    fn = _real_chain_owner_of()
    rpc.responder = lambda body: _owner_result()
    owner = fn(rpc.url, CONTRACT, 7)
    assert owner == OWNER
    # server-side proof the request is a genuine JSON-RPC eth_call:
    # correct method, correct contract, ownerOf(uint256) selector 0x6352211e
    # with the token id as a canonical 32-byte word
    assert len(rpc.requests) == 1, rpc.requests
    body = json.loads(rpc.requests[0].decode("utf-8"))
    assert body["jsonrpc"] == "2.0"
    assert body["method"] == "eth_call", body
    params = body["params"]
    assert params[0]["to"] == CONTRACT
    assert params[0]["data"] == "0x6352211e" + (7).to_bytes(32, "big").hex()
    assert params[1] == "latest"


def test_real_transport_chain_id_enforced_in_transit(rpc):
    fn = _real_chain_owner_of()
    # wrong chain id: the gate must refuse before ever issuing ownerOf
    responses = iter([
        {"jsonrpc": "2.0", "id": 1, "result": hex(999)},
    ])
    rpc.responder = lambda body: next(responses)
    with pytest.raises(RuntimeError, match="chain mismatch"):
        fn(rpc.url, CONTRACT, 7, expected_chain_id=1)
    # exactly one request went out -- the chain probe; ownerOf never issued
    assert len(rpc.requests) == 1
    assert json.loads(rpc.requests[0].decode())["method"] == "eth_chainId"


def test_real_transport_chain_id_match_proceeds(rpc):
    fn = _real_chain_owner_of()
    def respond(body):
        if body["method"] == "eth_chainId":
            return {"jsonrpc": "2.0", "id": 1, "result": hex(1)}
        return _owner_result()
    rpc.responder = respond
    assert fn(rpc.url, CONTRACT, 7, expected_chain_id=1) == OWNER
    methods = [json.loads(r)["method"] for r in rpc.requests]
    assert methods == ["eth_chainId", "eth_call"], methods


@pytest.mark.parametrize("document", [
    "garbage-non-json",                      # undecodable response
    "[1,2,3]",                               # non-object JSON
    '{"jsonrpc":"2.0","id":2,"result":"0x0"}',  # mismatched envelope id
    '{"jsonrpc":"2.0","id":1,"error":{"message":"node lie"}}',  # error field
    '{"jsonrpc":"2.0","id":1,"result":null}',   # missing/typed-wrong result
    '{"jsonrpc":"2.0","id":1,"result":"0x1234"}',  # short ABI word
    # non-canonical padding -- high bytes nonzero
    '{"jsonrpc":"2.0","id":1,"result":"0x' + "ff" * 12 + "aa" * 20 + '"}',
])
def test_real_transport_malformed_node_responses_fail_closed(rpc, document):
    fn = _real_chain_owner_of()
    if document == "garbage-non-json":
        rpc.responder = lambda body: (_ for _ in ()).throw(ValueError("x"))
    else:
        rpc.responder = lambda body: json.loads(document)
    with pytest.raises((RuntimeError, ValueError)):
        fn(rpc.url, CONTRACT, 7)


def test_real_transport_refuses_plaintext_non_loopback():
    fn = _real_chain_owner_of()
    # a network-routable plaintext endpoint must be refused before any IO
    with pytest.raises(ValueError, match="HTTPS"):
        fn("http://192.0.2.1:8545", CONTRACT, 1)
    # hostname-spelled loopback is deliberately not trusted either
    with pytest.raises(ValueError, match="HTTPS"):
        fn("http://localhost:8545", CONTRACT, 1)
    # octet-trick evasion: 127.evil.com must fail the quad check
    with pytest.raises(ValueError, match="HTTPS"):
        fn("http://127.evil.com:8545", CONTRACT, 1)


def test_real_transport_refuses_malformed_contract():
    fn = _real_chain_owner_of()
    with pytest.raises(ValueError, match="hex address"):
        fn("https://rpc.example", "0x1234", 1)
