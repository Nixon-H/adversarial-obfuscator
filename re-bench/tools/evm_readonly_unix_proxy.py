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


def handle(conn):
    try:
        raw, body = bridge._read_http_request(conn)
        methods, req = bridge._rpc_methods(body)
        if not methods or any(m not in bridge.EVM_READ_ONLY_METHODS for m in methods):
            rid = req.get('id') if isinstance(req, dict) else None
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
        finally:
            try: upstream.close()
            except Exception: pass
    except Exception:
        pass
    finally:
        try: conn.close()
        except Exception: pass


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
        threading.Thread(target=handle, args=(conn,), daemon=True).start()


if __name__ == '__main__':
    main()
