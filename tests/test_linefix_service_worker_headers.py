"""LA-1555 pins: service-worker responses carry the hardening headers."""

import asyncio
import ast
from pathlib import Path

from tests.test_cloudflare_remote import _load_worker


def test_service_worker_response_itself_is_hardened(tmp_path, monkeypatch):
    _module, worker, _sql, _target = _load_worker(tmp_path, monkeypatch)

    class GetServiceWorker:
        method = "GET"
        url = "https://x.workers.dev/sw.js"

    response = asyncio.run(worker.fetch(GetServiceWorker()))
    headers = getattr(response, "headers", {})
    assert headers.get("Content-Type", "").startswith("application/javascript")
    assert headers.get("X-Frame-Options") == "DENY"
    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert headers.get("Referrer-Policy") == "no-referrer"
    assert "frame-ancestors 'none'" in headers.get("Content-Security-Policy", "")
    assert headers.get("Cache-Control") == "no-store"


def test_aggregate_header_test_exercises_sw_endpoint():
    tree = ast.parse(Path("tests/test_cloudflare_remote.py").read_text(encoding="utf-8"))
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "test_all_responses_carry_security_headers"
    ]
    assert len(functions) == 1
    constants = [
        node.value for node in ast.walk(functions[0])
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    assert any(value.endswith("/sw.js") for value in constants), (
        "the aggregate security-header test no longer exercises the service worker")
