"""LA-211 regression pins: approval rows in terminal states must not
persist beyond a bounded retention window, while rows inside the window
must survive so legitimate polling still works."""
import asyncio
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from test_cloudflare_remote import _load_worker  # noqa: E402


def _registry(tmp_path, monkeypatch):
    module, _worker, sql, _target = _load_worker(tmp_path, monkeypatch)
    ctx = types.SimpleNamespace(storage=types.SimpleNamespace(sql=sql))
    return module.SecurityRegistry(ctx, None), sql


def test_stale_terminal_rows_purged(tmp_path, monkeypatch):
    registry, sql = _registry(tmp_path, monkeypatch)
    now = 200000.0
    # row expired long ago (beyond the one-day retention window)
    asyncio.run(registry.create_pending(
        "old", "acme", "{}", "h", "f", "p", now - 100000.0, now - 90000.0, 5))
    # simulate a decision having been reached but never polled
    sql.db.execute(
        "UPDATE pending_requests SET status = 'done', result_json = '{}' "
        "WHERE approval_id = 'old'")
    rows_before = sql.db.execute(
        "SELECT approval_id FROM pending_requests").fetchall()
    assert len(rows_before) == 1
    # any entry point triggers the opportunistic purge
    asyncio.run(registry.list_pending("acme", now))
    rows_after = sql.db.execute(
        "SELECT approval_id FROM pending_requests").fetchall()
    assert rows_after == []


def test_recent_terminal_rows_survive_for_polling(tmp_path, monkeypatch):
    registry, sql = _registry(tmp_path, monkeypatch)
    now = 200000.0
    # decided one hour ago, expiry just passed: inside the retention window
    asyncio.run(registry.create_pending(
        "fresh", "acme", "{}", "h", "f", "p", now - 7200.0, now - 3600.0, 5))
    sql.db.execute(
        "UPDATE pending_requests SET status = 'done', result_json = 'r' "
        "WHERE approval_id = 'fresh'")
    asyncio.run(registry.list_pending("acme", now))
    rows = sql.db.execute(
        "SELECT approval_id FROM pending_requests").fetchall()
    assert len(rows) == 1  # still deliverable to a late poll


def test_pending_rows_untouched_by_purge(tmp_path, monkeypatch):
    registry, sql = _registry(tmp_path, monkeypatch)
    now = 200000.0
    # legitimately pending row with expiry in the future
    asyncio.run(registry.create_pending(
        "live", "acme", "{}", "h", "f", "p", now, now + 600.0, 5))
    asyncio.run(registry.list_pending("acme", now + 100000.0))
    # after its own expiry + retention it may purge, but not before:
    rows = sql.db.execute(
        "SELECT approval_id, status FROM pending_requests "
        "WHERE approval_id = 'live'").fetchall()
    # 100000s later is beyond expiry+retention -- this row SHOULD be gone
    assert rows == []
    # recreate and check survival inside the window
    asyncio.run(registry.create_pending(
        "live2", "acme", "{}", "h", "f", "p", now, now + 600.0, 5))
    asyncio.run(registry.list_pending("acme", now + 300.0))
    rows = sql.db.execute(
        "SELECT approval_id FROM pending_requests "
        "WHERE approval_id = 'live2'").fetchall()
    assert len(rows) == 1
