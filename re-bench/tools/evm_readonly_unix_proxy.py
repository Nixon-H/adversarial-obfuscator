#!/usr/bin/env python3
"""Host-side read-only Unix-socket proxy for the benchmark py-evm endpoint.

The in-sandbox bridge already rejects state-changing RPC methods, but the raw
`evm.sock` relay was previously visible inside the same sandbox filesystem
namespace. This host-side proxy enforces the same read-only boundary at the
Unix socket itself, so even direct socket access cannot mutate shared chain
state. It logs no chain-sensitive payloads and forwards only single HTTP JSON-RPC
requests, matching the benchmark bridge transport contract.
"""
import os, socket, sys, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sandbox_tokenharbor_bridge as bridge

LISTEN = os.environ.get('ABSMAX_EVM_READONLY_SOCK', '/home/nixon/absmax-tokenharbor-proxy/evm.sock')
UPSTREAM_HOST = os.environ.get('ABSMAX_EVM_UPSTREAM_HOST', '127.0.0.1')
UPSTREAM_PORT = int(os.environ.get('ABSMAX_EVM_UPSTREAM_PORT', '8545'))
READY = os.environ.get('ABSMAX_EVM_READONLY_READY', '/home/nixon/absmax-tokenharbor-proxy/evm-readonly.ready')


# LA-1151: unbounded thread-per-connection let any local process exhaust
# threads and file descriptors despite the read-only policy.  Concurrency is
# now capped; clients get a read deadline; accounting is visible.
MAX_CONCURRENT = int(os.environ.get('ABSMAX_EVM_PROXY_MAX_CONN', '32'))
CLIENT_TIMEOUT_S = float(os.environ.get('ABSMAX_EVM_PROXY_CLIENT_TIMEOUT', '15'))
_sem = threading.BoundedSemaphore(MAX_CONCURRENT)
_stats = {'accepted': 0, 'rejected_overload': 0, 'completed': 0,
          'errors': 0, 'policy_rejections': 0}
_stats_lock = threading.Lock()

LOG = os.environ.get('ABSMAX_EVM_PROXY_LOG',
                     '/home/nixon/absmax-tokenharbor-proxy/evm-readonly-proxy.log')


def _audit(event, **fields):
    """LA-1152: suppressed errors meant attack attempts left no operational
    evidence and legitimate failures were invisible.  Metadata-only audit
    lines (never request/response payloads)."""
    import json as _json
    import time as _time
    rec = {'ts': _time.time(), 'event': event}
    rec.update(fields)
    try:
        with _stats_lock:
            line = _json.dumps(rec)
        with open(LOG, 'a') as fh:
            fh.write(line + chr(10))
    except Exception:
        pass


def handle(conn):
    try:
        conn.settimeout(CLIENT_TIMEOUT_S)
        raw, body = bridge._read_http_request(conn)
        methods, req = bridge._rpc_methods(body)
        if not methods or any(m not in bridge.EVM_READ_ONLY_METHODS for m in methods):
            rid = req.get('id') if isinstance(req, dict) else None
            with _stats_lock:
                _stats['policy_rejections'] += 1
            _audit('policy_rejection', methods_count=len(methods))
            conn.sendall(bridge._http_json_response(rid, '403 Forbidden', {
                'jsonrpc': '2.0', 'id': rid,
                'error': {'code': -32601, 'message': 'benchmark chain endpoint is read-only in agent sandboxes'}}))
            return
        upstream = socket.create_connection((UPSTREAM_HOST, UPSTREAM_PORT), timeout=10)
        try:
            upstream.sendall(raw)
            response = bridge._read_http_response(upstream)
            if response:
                conn.sendall(response)
            else:
                # LA-1152: an empty upstream response used to vanish silently
                _audit('upstream_empty_response')
                with _stats_lock:
                    _stats['errors'] += 1
        finally:
            try: upstream.close()
            except Exception: pass
    except Exception as exc:
        # LA-1152: errors are evidence, not noise -- record the type, never
        # the payload
        with _stats_lock:
            _stats['errors'] += 1
        _audit('connection_error', error_type=type(exc).__name__)
    finally:
        try: conn.close()
        except Exception: pass
        _sem.release()
        with _stats_lock:
            _stats['completed'] += 1


def main():
    path = Path(LISTEN)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(path))
    os.chmod(path, 0o600)
    srv.listen(128)
    if READY:
        Path(READY).write_text('ready\n')
    while True:
        conn, _ = srv.accept()
        # LA-1151: refuse work beyond the concurrency cap instead of
        # spawning unbounded threads -- the client sees a closed connection
        # rather than the host exhausting threads/fds
        if not _sem.acquire(blocking=False):
            with _stats_lock:
                _stats['rejected_overload'] += 1
            _audit('overload_rejection')
            try:
                conn.close()
            except Exception:
                pass
            continue
        with _stats_lock:
            _stats['accepted'] += 1
        threading.Thread(target=handle, args=(conn,), daemon=True).start()


if __name__ == '__main__':
    main()
