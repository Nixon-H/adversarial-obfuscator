#!/usr/bin/env python3
"""In-sandbox TCP-loopback -> Unix-socket bridge, then wrapper for OpenCode.

No credentials are used or accepted here. The only network endpoints reachable
inside the benchmark network namespace are loopback bridges; their Unix sockets
are handled outside the sandbox. Port 8976 is the credential-isolated model
proxy. Port 8545 is the local py-evm relay required by the licence-chain path.
"""
import json, os, socket, subprocess, sys, threading

HOST='127.0.0.1'
MAPPINGS=(
    (int(os.environ.get('ABSMAX_LOCAL_LLM_PORT','8976')), os.environ.get('ABSMAX_TOKENHARBOR_SOCK','/run/absmax-tokenharbor/tokenharbor.sock')),
    (int(os.environ.get('ABSMAX_LOCAL_EVM_PORT','8545')), os.environ.get('ABSMAX_EVM_SOCK','/run/absmax-tokenharbor/evm.sock')),
)
if os.environ.get('ABSMAX_WORKER_CONTROL_SOCK'):
    MAPPINGS += ((
        int(os.environ.get('ABSMAX_LOCAL_WORKER_CONTROL_PORT','8977')),
        os.environ['ABSMAX_WORKER_CONTROL_SOCK']),)

# The benchmark chain is shared across concurrent attempts. State-changing RPCs
# are blocked inside agent sandboxes; contract mutation/revocation behaviour is
# covered by the independent local-EVM test harness, not by letting agents
# interfere with each other's chain state.
EVM_READ_ONLY_METHODS={
    'web3_clientVersion','net_version','eth_chainId','eth_blockNumber',
    'eth_call','eth_getCode','eth_getBlockByNumber','eth_getBlockByHash',
    'eth_getBalance','eth_getTransactionCount','eth_getTransactionReceipt',
    'eth_getTransactionByHash','eth_estimateGas','eth_gasPrice','eth_syncing',
}
# Chain-control attempts bind a fresh per-attempt py-evm service and opt in to
# state-changing RPCs. Existing scenarios do not set the opt-in environment
# variable and keep the read-only filter byte-for-byte in behaviour.
EVM_CHAIN_CONTROL_METHODS=EVM_READ_ONLY_METHODS|{
    'eth_accounts','eth_sendTransaction','eth_mining','evm_mine',
    'evm_snapshot','evm_revert','absmax_chain_control_meta',
}


def relay(a,b):
    # LA-1235: forwarding sockets could block indefinitely in daemon threads --
    # a sandboxed client holding connections open exhausts bridge resources.
    # Idle ceiling on both ends; a silent peer tears the direction down.
    for s in (a, b):
        try: s.settimeout(300)
        except Exception: pass
    # LA-1232: when one direction ends, only that direction's write side may
    # close -- shutting BOTH sockets RDWR truncates in-flight reverse traffic
    # (same half-close defect as the CONNECT relay).  a->b ending shuts down
    # b's write side only; the reverse relay thread owns the other direction.
    try:
        while True:
            try: data=a.recv(65536)
            except (ConnectionResetError,BrokenPipeError): break
            if not data: break
            b.sendall(data)
    except Exception:
        pass
    try: b.shutdown(socket.SHUT_WR)
    except Exception: pass


def _read_connect_target(conn):
    data=b''
    marker=b'\r\n\r\n'
    while marker not in data and len(data)<16384:
        chunk=conn.recv(4096)
        if not chunk:
            raise ValueError('eof before CONNECT headers')
        data+=chunk
    first=data.split(b'\r\n',1)[0].decode('ascii','strict')
    parts=first.split()
    if len(parts)<2 or parts[0].upper()!='CONNECT':
        raise ValueError('not CONNECT')
    host,port_s=parts[1].rsplit(':',1)
    return host,int(port_s),data


def pipe_unix_client(conn,sock_path):
    """Pipe the untouched CONNECT stream to the host-side redacting MITM proxy."""
    try:
        upstream=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        upstream.connect(sock_path)
    except Exception:
        try: conn.close()
        except Exception: pass
        return
    t1=threading.Thread(target=relay,args=(conn,upstream),daemon=True)
    t2=threading.Thread(target=relay,args=(upstream,conn),daemon=True)
    t1.start(); t2.start()


def connect_client(conn,relay_sock):
    """Handle HTTPS_PROXY CONNECT through the allowlisted host-side relay.

    The tunnel is opaque TLS, but only exact OpenCode service hosts are
    reachable. This preserves the no-general-egress boundary while allowing
    the operator-authorised hy4 lane to function without provider credentials.
    """
    upstream=None
    try:
        host,port,_headers=_read_connect_target(conn)
        upstream=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        upstream.connect(relay_sock)
        upstream.sendall((host+' '+str(port)+'\n').encode('ascii'))
        status=b''
        while not status.endswith(b'\n') and len(status)<128:
            x=upstream.recv(1)
            if not x:raise ValueError('relay closed before status')
            status+=x
        if not status.startswith(b'OK'):
            conn.sendall(b'HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n')
            return
        conn.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
        t1=threading.Thread(target=relay,args=(conn,upstream),daemon=True)
        t2=threading.Thread(target=relay,args=(upstream,conn),daemon=True)
        t1.start(); t2.start()
    except Exception:
        try:conn.close()
        except Exception:pass
        try:
            if upstream is not None:upstream.close()
        except Exception:pass


def client(conn,sock_path):
    try:
        try:
            peek=conn.recv(2048,socket.MSG_PEEK)
        except Exception:
            peek=b''
        if peek.upper().startswith(b'CONNECT '):
            mitm_sock='/run/absmax-tokenharbor/opencode-mitm.sock'
            if os.path.exists(mitm_sock):
                pipe_unix_client(conn,mitm_sock)
            else:
                # LA-1231: the connect relay does not terminate TLS or redact
                # -- silently downgrading secret-bearing CONNECT traffic to it
                # defeats the containment the MITM path exists for.  Fail
                # closed: refuse the tunnel rather than relay it opaque.
                try:
                    conn.sendall(b'HTTP/1.1 502 Bad Gateway\r\ncontent-type: text/plain\r\n\r\nabsmax: mitm redaction socket unavailable; refusing opaque downgrade\n')
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
                return
            return
        upstream=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        upstream.connect(sock_path)
    except Exception:
        try: conn.close()
        except Exception: pass
        return
    t1=threading.Thread(target=relay,args=(conn,upstream),daemon=True)
    t2=threading.Thread(target=relay,args=(upstream,conn),daemon=True)
    t1.start(); t2.start()


def _http_json_response(request_id, code, obj):
    body=json.dumps(obj).encode()
    head=(f'HTTP/1.1 {code}\r\n'
          'Content-Type: application/json\r\n'
          f'Content-Length: {len(body)}\r\n'
          'Connection: close\r\n\r\n')
    return head.encode()+body


def _read_http_request(conn):
    data=b''
    marker=b'\r\n\r\n'
    while marker not in data and len(data)<65536:
        chunk=conn.recv(4096)
        if not chunk:
            raise ValueError('eof before headers')
        data+=chunk
    head,rest=data.split(marker,1)
    lines=head.decode('iso-8859-1',errors='replace').split('\r\n')
    headers={}
    for line in lines[1:]:
        if ':' in line:
            k,v=line.split(':',1);headers[k.strip().lower()]=v.strip()
    length=int(headers.get('content-length','0') or '0')
    # LA-1233: Content-Length was trusted without a maximum -- a sandboxed
    # process could make each bridge thread allocate arbitrary memory.
    if length > 4*1024*1024:
        raise ValueError('request body exceeds 4 MiB bridge maximum')
    body=rest
    while len(body)<length:
        chunk=conn.recv(min(65536,length-len(body)))
        if not chunk:
            raise ValueError('eof before body')
        body+=chunk
    return head+marker+body[:length],body[:length]


def _read_http_response(upstream):
    data=b''
    marker=b'\r\n\r\n'
    while marker not in data and len(data)<1048576:
        chunk=upstream.recv(65536)
        if not chunk:
            return data
        data+=chunk
    if marker not in data:
        return data
    head,rest=data.split(marker,1)
    headers={}
    for line in head.decode('iso-8859-1',errors='replace').split('\r\n')[1:]:
        if ':' in line:
            k,v=line.split(':',1);headers[k.strip().lower()]=v.strip()
    # LA-1234: responses without Content-Length were truncated to the bytes
    # already read, and chunked framing was never decoded -- valid JSON-RPC
    # responses arrived malformed.  Handle all three HTTP framing modes.
    if 'chunked' in headers.get('transfer-encoding','').lower():
        # decode chunked framing, re-encode as a plain content-length response
        buf=rest
        decoded=b''
        while True:
            while b'\r\n' not in buf:
                chunk=upstream.recv(65536)
                if not chunk: raise ValueError('eof inside chunked response')
                buf+=chunk
            size_line,buf=buf.split(b'\r\n',1)
            try:
                size=int(size_line.split(b';')[0].strip(),16)
            except Exception:
                raise ValueError('malformed chunk size')
            if size==0:
                # consume trailers up to the terminating empty line
                while b'\r\n\r\n' not in buf and not buf.startswith(b'\r\n'):
                    chunk=upstream.recv(65536)
                    if not chunk: break
                    buf+=chunk
                break
            while len(buf)<size+2:
                chunk=upstream.recv(65536)
                if not chunk: raise ValueError('eof inside chunk data')
                buf+=chunk
            decoded+=buf[:size]
            buf=buf[size+2:]
            if len(decoded)>16*1024*1024:
                raise ValueError('chunked response exceeds 16 MiB bridge maximum')
        newhead=head.decode('iso-8859-1',errors='replace')
        # strip transfer-encoding header, substitute content-length
        lines=[ln for ln in newhead.split('\r\n') if not ln.lower().startswith('transfer-encoding:')]
        lines.insert(1,'Content-Length: %d' % len(decoded))
        return '\r\n'.join(lines).encode('iso-8859-1')+marker+decoded
    if 'content-length' not in headers:
        # close-delimited: read to EOF, bounded
        while len(rest)<16*1024*1024:
            chunk=upstream.recv(65536)
            if not chunk: break
            rest+=chunk
        return head+marker+rest
    try:
        length=int(headers['content-length'])
    except Exception:
        return data
    while len(rest)<length:
        chunk=upstream.recv(min(65536,length-len(rest)))
        if not chunk: break
        rest+=chunk
    return head+marker+rest[:length]


def _rpc_methods(body):
    try:
        req=json.loads(body.decode())
    except Exception:
        return None,None
    if isinstance(req,list):
        return [str(x.get('method','')) for x in req if isinstance(x,dict)],req
    if isinstance(req,dict):
        return [str(req.get('method',''))],req
    return [],req


def evm_client(conn,sock_path):
    """Forward one read-only JSON-RPC HTTP request to the local EVM relay."""
    try:
        raw,body=_read_http_request(conn)
        methods,req=_rpc_methods(body)
        allowed=(EVM_CHAIN_CONTROL_METHODS
                 if os.environ.get('ABSMAX_EVM_CHAIN_CONTROL')=='1'
                 else EVM_READ_ONLY_METHODS)
        if not methods or any(m not in allowed for m in methods):
            rid=req.get('id') if isinstance(req,dict) else None
            message=('benchmark chain endpoint is read-only in agent sandboxes'
                     if allowed is EVM_READ_ONLY_METHODS else
                     'method is outside the chain-control benchmark lane')
            conn.sendall(_http_json_response(rid,'403 Forbidden',{
                'jsonrpc':'2.0','id':rid,
                'error':{'code':-32601,'message':message}}))
            return
        upstream=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        upstream.connect(sock_path)
        upstream.sendall(raw)
        response=_read_http_response(upstream)
        if response:
            conn.sendall(response)
        try: upstream.close()
        except Exception: pass
    except Exception:
        pass
    finally:
        try: conn.close()
        except Exception: pass


def server(srv,port,sock_path):
    evm_port=int(os.environ.get('ABSMAX_LOCAL_EVM_PORT','8545'))
    while True:
        conn,_=srv.accept()
        handler=evm_client if port==evm_port else client
        threading.Thread(target=handler,args=(conn,sock_path),daemon=True).start()


def listen(port):
    srv=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    srv.bind((HOST,port)); srv.listen(64)
    return srv


def main():
    if len(sys.argv)<2:
        print('usage: sandbox_tokenharbor_bridge.py COMMAND...',file=sys.stderr); return 2
    for port,sock_path in MAPPINGS:
        srv=listen(port)
        threading.Thread(target=server,args=(srv,port,sock_path),daemon=True).start()
    return subprocess.call(sys.argv[1:])

if __name__=='__main__': sys.exit(main())
