"""LA-209 regression pins: the approval listing must carry the COMPLETE
arguments the passkey signature binds, not just the truncated preview."""
import asyncio
import json
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from test_cloudflare_remote import _load_worker  # noqa: E402


def _registry_with_pending(tmp_path, monkeypatch, long_args):
    module, _worker, sql, _target = _load_worker(tmp_path, monkeypatch)
    ctx = types.SimpleNamespace(storage=types.SimpleNamespace(sql=sql))
    registry = module.SecurityRegistry(ctx, None)
    args = [long_args]
    kwargs = {"k": long_args}
    request_doc = {"args": args, "kwargs": kwargs, "function": "f",
                   "customer": "acme"}
    request_json = json.dumps(request_doc, separators=(",", ":"))
    preview = module._preview({"args": args, "kwargs": kwargs})
    created = asyncio.run(registry.create_pending(
        "ap1", "acme", request_json, "hash", "f", preview, 1000.0, 1060.0, 5))
    assert created == "ok"
    return registry, args, kwargs, preview


def test_full_arguments_present_and_untruncated(tmp_path, monkeypatch):
    long_args = "A" * 500  # far beyond the 200-char preview truncation
    registry, args, kwargs, preview = _registry_with_pending(
        tmp_path, monkeypatch, long_args)
    assert len(preview) <= 203  # the preview really is truncated
    items = json.loads(asyncio.run(registry.list_pending("acme", 1001.0)))
    assert len(items) == 1
    full = json.loads(items[0]["args_full"])
    assert full["args"] == args
    assert full["kwargs"] == kwargs


def test_full_arguments_cover_post_truncation_content(tmp_path, monkeypatch):
    # the attack in LA-209: security-relevant data hidden AFTER the
    # truncation point must now be visible to the approver.
    hidden = "s3cret-target-account-after-200-chars"
    pad = "x" * 220
    registry, _a, _k, preview = _registry_with_pending(
        tmp_path, monkeypatch, pad + hidden)
    assert hidden not in preview  # the attack really hid it before
    items = json.loads(asyncio.run(registry.list_pending("acme", 1001.0)))
    assert hidden in items[0]["args_full"]


def test_unparseable_rows_honestly_empty(tmp_path, monkeypatch):
    module, _worker, sql, _target = _load_worker(tmp_path, monkeypatch)
    ctx = types.SimpleNamespace(storage=types.SimpleNamespace(sql=sql))
    registry = module.SecurityRegistry(ctx, None)
    created = asyncio.run(registry.create_pending(
        "ap2", "acme", "not-json", "hash", "f", "preview", 1000.0, 1060.0, 5))
    assert created == "ok"
    items = json.loads(asyncio.run(registry.list_pending("acme", 1001.0)))
    # honest empty marker rather than a lossy preview masquerading as full
    assert items[0]["args_full"] == ""
