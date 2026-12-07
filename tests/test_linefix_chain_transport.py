"""LA-1581 pins: chain-gate evidence uses the real JSON-RPC transport.

The branch-only tests in ``test_licence_binding.py`` still stub the owner
lookup, which is appropriate for branch isolation.  These tests supply the
missing independent control: the exact emitted loader helper talks to a real
HTTP JSON-RPC peer, the request bytes and malicious responses are inspected,
and the finality boundary is documented instead of silently implied.
"""

import hashlib
import http.server
import json
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from obfuscator.core.pipeline import _licence_runtime_helpers
from obfuscator.licensing import canonical, chain_owner_of

_OWNER = "0x" + "b" * 40
_CONTRACT = "0x" + "a" * 40
_CHAIN_ID = 1
_TOKEN_ID = 7


def _owner_word(owner=_OWNER):
    return "0x" + "0" * 24 + owner[2:].rjust(40, "0")


@contextmanager
def _recording_rpc(*, chain_id=_CHAIN_ID, owner_result=None, mode=None):
    """Run a real loopback JSON-RPC HTTP server and record raw requests."""
    records = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                request = json.loads(raw.decode("utf-8"))
            except Exception:
                request = None
            records.append({
                "raw": raw,
                "json": request,
                "content_type": self.headers.get("Content-Type"),
                "method": self.command,
            })
            if mode == "drop":
                self.connection.close()
                return
            if mode == "malformed-json":
                body = b"this is not json"
            elif mode == "non-object":
                body = b"[]"
            elif mode == "oversized":
                body = b" " * (1024 * 1024 + 2)
            else:
                result = None
                if isinstance(request, dict):
                    if request.get("method") == "eth_chainId":
                        result = hex(chain_id)
                    elif request.get("method") == "eth_call":
                        result = owner_result or _owner_word()
                response = {"jsonrpc": "2.0", "id": 1, "result": result}
                if mode == "wrong-id":
                    response["id"] = 999
                elif mode == "wrong-version":
                    response["jsonrpc"] = "1.0"
                body = json.dumps(response, separators=(",", ":")).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield SimpleNamespace(
            url="http://127.0.0.1:%d" % server.server_address[1],
            records=records,
            server=server,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _payload(rpc_url):
    return {
        "licence_id": "L-chain-transport",
        "customer": "acme",
        "issued_at": 0,
        "expires_at": int(time.time()) + 3600,
        "features": ["pro"],
        "key_material": "ab" * 32,
        "chain": {
            "rpc": rpc_url,
            "contract": _CONTRACT,
            "token_id": str(_TOKEN_ID),
            "owner": _OWNER,
            "chain_id": str(_CHAIN_ID),
        },
    }


def _loader_namespace(payload):
    token_hash = hashlib.sha256(canonical(payload)).hexdigest()
    src = _licence_runtime_helpers(token_hash, True, True)
    namespace = {"_nixon_ハッシュ해시": hashlib}
    exec(compile(src, "<chain-transport-loader>", "exec"), namespace)
    return namespace


def _write_token(tmp_path, payload):
    path = tmp_path / "chain-transport.licence"
    path.write_text(json.dumps({"payload": payload, "sig": "00"}),
                    encoding="utf-8")
    return path


def test_emitted_chain_gate_performs_real_json_rpc_owner_lookup(tmp_path, monkeypatch):
    """Positive control: real HTTP, exact JSON-RPC shape, exact ABI calldata."""
    with _recording_rpc() as rpc:
        payload = _payload(rpc.url)
        monkeypatch.setenv("NIXON_LICENCE", str(_write_token(tmp_path, payload)))
        namespace = _loader_namespace(payload)
        assert namespace["_nx_licence_payload"]() == payload

    assert [record["json"]["method"] for record in rpc.records] == [
        "eth_chainId", "eth_call"]
    assert all(record["method"] == "POST" for record in rpc.records)
    assert all(record["content_type"] == "application/json" for record in rpc.records)

    chain_request = {"jsonrpc": "2.0", "id": 1, "method": "eth_chainId", "params": []}
    assert rpc.records[0]["raw"] == json.dumps(
        chain_request, separators=(",", ":")).encode("utf-8")

    calldata = "0x6352211e" + _TOKEN_ID.to_bytes(32, "big").hex()
    call_request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "eth_call",
        "params": [{"to": _CONTRACT, "data": calldata}, "latest"],
    }
    assert rpc.records[1]["json"] == call_request
    assert rpc.records[1]["raw"] == json.dumps(
        call_request, separators=(",", ":")).encode("utf-8")


def test_chain_id_is_enforced_before_the_owner_call_transits(tmp_path, monkeypatch, capsys):
    """A mismatched chain must stop at eth_chainId; no ownerOf call is sent."""
    with _recording_rpc(chain_id=_CHAIN_ID + 1) as rpc:
        payload = _payload(rpc.url)
        monkeypatch.setenv("NIXON_LICENCE", str(_write_token(tmp_path, payload)))
        namespace = _loader_namespace(payload)
        with pytest.raises(SystemExit):
            namespace["_nx_licence_payload"]()
    assert "licence chain mismatch" in capsys.readouterr().err
    assert [record["json"]["method"] for record in rpc.records] == ["eth_chainId"]


@pytest.mark.parametrize(("owner_result", "match"), [
    ("0x" + "00" * 20, "malformed ABI address word"),
    ("0x" + "11" * 12 + "00" * 20, "non-canonical ABI address word"),
    ("0x" + "0" * 24 + "zz" * 20, "malformed ABI address word"),
    (5, "malformed ABI address word"),
])
def test_malicious_owner_words_fail_closed(owner_result, match):
    with _recording_rpc(owner_result=owner_result) as rpc:
        with pytest.raises(RuntimeError, match=match):
            chain_owner_of(rpc.url, _CONTRACT, _TOKEN_ID, _CHAIN_ID)


@pytest.mark.parametrize(("mode", "match"), [
    ("wrong-id", "mismatched JSON-RPC envelope"),
    ("wrong-version", "mismatched JSON-RPC envelope"),
    ("malformed-json", "malformed JSON"),
    ("non-object", "non-object response"),
    ("oversized", "exceeds 1 MiB"),
])
def test_malicious_rpc_responses_fail_closed(mode, match):
    with _recording_rpc(mode=mode) as rpc:
        with pytest.raises(RuntimeError, match=match):
            chain_owner_of(rpc.url, _CONTRACT, _TOKEN_ID, _CHAIN_ID)


def test_dropped_http_connection_fails_the_loader_closed(tmp_path, monkeypatch, capsys):
    """Transport exceptions are chain failures, never a missing-token fallback."""
    with _recording_rpc(mode="drop") as rpc:
        payload = _payload(rpc.url)
        monkeypatch.setenv("NIXON_LICENCE", str(_write_token(tmp_path, payload)))
        namespace = _loader_namespace(payload)
        with pytest.raises(SystemExit):
            namespace["_nx_licence_payload"]()
    err = capsys.readouterr().err
    assert "licence chain verification failed" in err
    assert "licence token required" not in err


def test_latest_block_read_is_the_documented_nonfinality_boundary():
    """The implementation uses canonical-head state and does not claim finality.

    A finality tag is not portable across the chains this gate can target, and
    waiting for finality would delay revocation.  The honest contract is that
    the check is the signed RPC node's canonical ``latest`` owner at run time;
    short reorgs remain a documented platform residual rather than a hidden
    guarantee.  The exact ``latest`` parameter is pinned by the transport test
    above, so this documentation cannot drift silently.
    """
    import re
    doc = re.sub(r"\s+", " ", open("docs/LICENSING.md", encoding="utf-8").read())
    assert "canonical ``latest`` block" in doc
    assert "does not prove finality" in doc
    assert "short chain reorg" in doc
