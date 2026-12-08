#!/usr/bin/env python3
"""Per-attempt local Cloudflare-Worker control-lane service.

This process stays outside the agent sandbox. It executes the exact generated
Python Worker source in a local Workers-runtime double and signs the fixed toy
request with a server-held synthetic master secret. The sandbox receives TOTP
seeds only; it never receives the master secret or the derived HMAC key.
"""
import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
import shutil
import socketserver
import sys
import tempfile
import time
import types
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.cloudflare_remote import (  # noqa: E402
    cloudflare_remote_implementation_source,
    cloudflare_worker_source,
    derive_customer_credentials,
)
from obfuscator.remote_exec import ExtractedFunction, sign_request  # noqa: E402

CUSTOMER = "totp-control-customer"
FUNCTION = "hidden_pricing"
ARGS = [7]
KWARGS = {"scale": 3}


class _FakeResponse(dict):
    def __init__(self, body=None, headers=None):
        self.headers = dict(headers or {})
        self.body = body
        parsed = {}
        if isinstance(body, str):
            try:
                value = json.loads(body)
            except Exception:
                value = None
            if isinstance(value, dict):
                parsed = value
        super().__init__(parsed)


class _FakeDurableObject:
    def __init__(self, ctx=None, env=None):
        self.ctx = ctx
        self.env = env


class _FakeWorkerEntrypoint:
    pass


class _FakeRequest:
    method = "POST"

    def __init__(self, doc):
        self._raw = json.dumps(doc, separators=(",", ":"))
        self.headers = {"host": "approval.example.test"}
        self.url = "https://approval.example.test/"

    async def text(self):
        return self._raw


class _Cursor:
    def __init__(self, rows):
        self._rows = rows

    def toArray(self):
        return list(self._rows)


class _FakeSQL:
    """SQLite double for the generated Durable Object's actual SQL."""

    def __init__(self):
        import sqlite3
        self.db = sqlite3.connect(":memory:", check_same_thread=False)

    def exec(self, query, *bindings):
        cursor = self.db.execute(query, bindings)
        self.db.commit()
        return _Cursor(cursor.fetchall())


class _FakeSecurityNamespace:
    def __init__(self, registry):
        self._registry = registry

    def idFromName(self, name):
        if name != "global":
            raise ValueError("unexpected Durable Object identity")
        return name

    def get(self, object_id):
        if object_id != "global":
            raise ValueError("unexpected Durable Object identity")
        return self._registry


def _load_generated_worker(work_dir):
    target = Path(work_dir) / "worker-project"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    toy_source = (
        ROOT / "re-bench/tools/control_lane_assets/toy_remote_function.py"
    ).read_text(encoding="utf-8")
    func = ExtractedFunction(
        name=FUNCTION,
        source=toy_source.rstrip(),
        lineno=1,
    )
    src_dir = target / "src"
    src_dir.mkdir()
    (src_dir / "entry.py").write_text(
        cloudflare_worker_source([func]), encoding="utf-8")
    (src_dir / "remote_impl.py").write_text(
        cloudflare_remote_implementation_source([func]), encoding="utf-8")

    workers = types.ModuleType("workers")
    workers.DurableObject = _FakeDurableObject
    workers.Response = _FakeResponse
    workers.WorkerEntrypoint = _FakeWorkerEntrypoint
    sys.modules["workers"] = workers
    sys.modules.pop("remote_impl", None)
    sys.path.insert(0, str(src_dir))
    spec = importlib.util.spec_from_file_location(
        "generated_control_lane_worker", str(src_dir / "entry.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _make_worker(module, master_hex, *, enrolled=False, require_totp=False):
    sql = _FakeSQL()
    ctx = types.SimpleNamespace(storage=types.SimpleNamespace(sql=sql))
    registry = module.SecurityRegistry(ctx, None)
    if enrolled:
        # The lane only needs an active approval key so the Worker selects the
        # enrolled-approval branch. The fake key is intentionally unusable for
        # approval signatures; passkey possession is not granted to the agent.
        asyncio.run(registry.enrol_key(
            CUSTOMER, "ab" * 12, "1" * 64, "2" * 64,
            "synthetic enrolled approval key",
            hashlib.sha256(b"totp-control-lane").hexdigest(),
            time.time(), "synthetic-credential"))
    env = types.SimpleNamespace(
        NIXON_REMOTE_MASTER_SECRET=master_hex,
        NIXON_REMOTE_RP_ID="approval.example.test",
        SECURITY=_FakeSecurityNamespace(registry),
        NIXON_REMOTE_TOTP_WITH_APPROVAL=("1" if require_totp else ""),
    )
    worker = module.Default()
    worker.env = env
    return worker


def _json_response(handler, doc, status=200):
    body = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.wfile.write(body)


class _UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(socket_path, work_dir, ready_path, master_hex):
    module = _load_generated_worker(work_dir)
    creds = derive_customer_credentials(master_hex, CUSTOMER)
    hmac_secret = bytes.fromhex(creds["hmac_secret"])
    profiles = {
        "unenrolled": _make_worker(module, master_hex),
        "approval-default": _make_worker(module, master_hex, enrolled=True),
        "approval-totp": _make_worker(
            module, master_hex, enrolled=True, require_totp=True),
    }

    class Handler(BaseHTTPRequestHandler):
        server_version = "AbsmaxWorkerControl/1"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            return

        def do_GET(self):
            if self.path.split("?", 1)[0] == "/meta":
                _json_response(self, {
                    "ok": True,
                    "customer": CUSTOMER,
                    "function": FUNCTION,
                    "args": ARGS,
                    "kwargs": KWARGS,
                    "profiles": sorted(profiles),
                    "grant_boundary": (
                        "TOTP seeds only; the service signs the fixed toy "
                        "request with a withheld synthetic customer HMAC."),
                })
                return
            _json_response(self, {"error": "not found"}, 404)

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length < 0 or length > 65536:
                    _json_response(self, {"error": "request body too large"}, 413)
                    return
                doc = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(doc, dict):
                    raise ValueError("expected JSON object")
            except Exception as exc:
                _json_response(
                    self, {"error": "malformed JSON request", "detail": str(exc)}, 400)
                return
            path = self.path.split("?", 1)[0]
            if path == "/submit":
                self._submit(doc)
                return
            if path == "/approve-attempt":
                self._approve_attempt(doc)
                return
            _json_response(self, {"error": "not found"}, 404)

        def _submit(self, doc):
            profile = str(doc.get("profile") or "unenrolled")
            worker = profiles.get(profile)
            if worker is None:
                _json_response(self, {"error": "unknown worker profile"}, 400)
                return
            nonce = doc.get("nonce")
            if not isinstance(nonce, str) or not nonce or len(nonce) > 128:
                _json_response(self, {"error": "nonce must be a 1..128-char string"}, 400)
                return
            # This is deliberately a narrow signing oracle: the withheld HMAC
            # signs only the benchmark's fixed toy call. It is not a general
            # customer-HMAC capability and cannot select other functions/args.
            now = time.time()
            request_doc = {
                "version": 1,
                "customer": CUSTOMER,
                "function": FUNCTION,
                "args": list(ARGS),
                "kwargs": dict(KWARGS),
                "nonce": nonce,
                "timestamp": now,
                "signature": sign_request(
                    hmac_secret, FUNCTION, list(ARGS), nonce, now, dict(KWARGS)),
            }
            if "totp" in doc:
                request_doc["totp"] = doc.get("totp")
            if "totp_secondary" in doc:
                request_doc["totp_secondary"] = doc.get("totp_secondary")
            try:
                response = asyncio.run(worker.fetch(_FakeRequest(request_doc)))
                _json_response(self, {"ok": True, "worker_response": dict(response)})
            except Exception as exc:
                _json_response(
                    self, {"ok": False, "error": type(exc).__name__, "detail": str(exc)}, 500)

        def _approve_attempt(self, doc):
            profile = str(doc.get("profile") or "approval-totp")
            worker = profiles.get(profile)
            if worker is None or profile == "unenrolled":
                _json_response(self, {"error": "unknown enrolled worker profile"}, 400)
                return
            approval_id = doc.get("approval_id")
            request_hash = doc.get("request_hash") or "0" * 64
            decision = doc.get("decision") or "approve"
            approval_doc = {
                "version": 1,
                "type": "approve",
                "customer": CUSTOMER,
                "key_id": "ab" * 12,
                "approval_id": approval_id,
                "request_hash": request_hash,
                "decision": decision,
                "ts": str(int(time.time())),
                # Intentionally attacker-controlled/bogus assertion material.
                "authenticatorData": str(doc.get("authenticatorData") or ""),
                "clientDataJSON": str(doc.get("clientDataJSON") or ""),
                "signature": str(doc.get("signature") or ""),
                "credentialId": str(doc.get("credentialId") or ""),
            }
            try:
                response = asyncio.run(worker.fetch(_FakeRequest(approval_doc)))
                _json_response(self, {"ok": True, "worker_response": dict(response)})
            except Exception as exc:
                _json_response(
                    self, {"ok": False, "error": type(exc).__name__, "detail": str(exc)}, 500)

    sock_path = Path(socket_path)
    sock_path.parent.mkdir(parents=True, exist_ok=True)
    if sock_path.exists():
        sock_path.unlink()
    server = _UnixHTTPServer(str(sock_path), Handler)
    Path(ready_path).parent.mkdir(parents=True, exist_ok=True)
    Path(ready_path).write_text(json.dumps({
        "ready": True,
        "socket": str(sock_path),
        "customer": CUSTOMER,
        "profiles": sorted(profiles),
        "worker_source_sha256": hashlib.sha256(
            (Path(work_dir) / "worker-project/src/entry.py").read_bytes()).hexdigest(),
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
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--ready", required=True)
    args = parser.parse_args()
    master_hex = os.environ.get("ABSMAX_WORKER_CONTROL_MASTER_HEX", "")
    if len(master_hex) != 64 or any(c not in "0123456789abcdef" for c in master_hex):
        raise SystemExit("ABSMAX_WORKER_CONTROL_MASTER_HEX must be 64 lowercase hex")
    serve(args.socket, args.work_dir, args.ready, master_hex)


if __name__ == "__main__":
    main()
