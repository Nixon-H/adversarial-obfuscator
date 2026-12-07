#!/usr/bin/env python3
"""Allowlisted outbound CONNECT relay for the OpenCode free-model benchmark lane.

The relay accepts only a tiny local protocol on a loopback-only Unix socket:
one line "host port\n", then raw TCP bytes. It never logs payloads. Only the
OpenCode service hosts needed by the authorised hy4 lane are permitted.
"""
import json, os, socket, socketserver, threading, time
from pathlib import Path
SOCK=Path('/home/nixon/absmax-tokenharbor-proxy/opencode-connect.sock')
LOG=Path('/home/nixon/absmax-tokenharbor-proxy/opencode-connect-relay.log')
ALLOW={('opencode.ai',443),('models.opencode.ai',443)}

def pipe(a,b):
    """Forward a->b until a closes.  LA-1186: the original loop shut down
    BOTH sockets fully when either direction ended, so a client half-close
    or transient upstream close killed pending reverse-direction bytes.
    Correct tunnel semantics are half-close: when a->b ends, signal EOF to
    b's write side only -- the reverse direction keeps delivering until its
    own peer closes."""
    try:
        while True:
            d=a.recv(65536)
            if not d:break
            b.sendall(d)
    except Exception:pass
    try:
        b.shutdown(socket.SHUT_WR)
    except Exception:
        pass

def log(obj):
    obj=dict(obj);obj['ts']=time.time()
    LOG.parent.mkdir(parents=True,exist_ok=True)
    with open(LOG,'a') as f:f.write(json.dumps(obj)+'\n')

class Server(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
    daemon_threads=True


# LA-1187: after the 20-second setup timeout, forwarding sockets could idle
# forever and every connection consumed a thread -- a local client could
# exhaust relay resources.  Forwarding sockets get an idle ceiling and
# concurrent connections are capped.
import threading as _threading
IDLE_TIMEOUT_S = float(os.environ.get('ABSMAX_RELAY_IDLE_TIMEOUT', '300'))
MAX_CONNECTIONS = int(os.environ.get('ABSMAX_RELAY_MAX_CONN', '64'))
_conn_sem = _threading.BoundedSemaphore(MAX_CONNECTIONS)

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        # LA-1187: refuse connections beyond the cap instead of spawning
        # unbounded threads
        if not _conn_sem.acquire(blocking=False):
            try:
                self.request.close()
            except Exception:
                pass
            return
        try:
            self._handle_capped()
        finally:
            _conn_sem.release()

    def _handle_capped(self):
        target=None
        try:
            self.request.settimeout(20)
            line=b''
            while not line.endswith(b'\n') and len(line)<256:
                x=self.request.recv(1)
                if not x:return
                line+=x
            host,port_s=line.decode('ascii','strict').strip().split()
            port=int(port_s);target=(host,port)
            if (host,port) not in ALLOW:
                self.request.sendall(b'ERR forbidden\n');log({'host':host,'port':port,'status':'forbidden'});return
            # Connect through the host-side redacting MITM proxy. The in-sandbox
            # compatibility bridge consumed the original CONNECT line, so emit an
            # equivalent proxy CONNECT here. This upgrades old already-running
            # sandbox snapshots from opaque TLS to redacted TLS without trusting
            # them with credentials or network access.
            out=socket.create_connection(('127.0.0.1',9898),timeout=20)
            connect=(f'CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\nUser-Agent: absmax-compatibility-bridge\r\n\r\n').encode('ascii')
            out.sendall(connect)
            resp=b''
            while b'\r\n\r\n' not in resp and len(resp)<8192:
                chunk=out.recv(1024)
                if not chunk:
                    raise ConnectionError('mitmproxy closed before CONNECT response')
                resp+=chunk
            status_line=resp.split(b'\r\n',1)[0]
            if b' 200' not in status_line:
                raise ConnectionError('mitmproxy CONNECT rejected: '+status_line.decode('ascii','replace'))
            self.request.sendall(b'OK\n')
            log({'host':host,'port':port,'status':'connected-via-redacting-mitm'})
            # LA-1187: forwarding phase gets the idle ceiling -- a connection
            # silent for the ceiling tears down instead of idling forever.
            self.request.settimeout(IDLE_TIMEOUT_S)
            out.settimeout(IDLE_TIMEOUT_S)
            t=threading.Thread(target=pipe,args=(self.request,out),daemon=True);t.start()
            pipe(out,self.request);t.join(timeout=5)
        except Exception as e:
            try:self.request.sendall(b'ERR relay-error\n')
            except Exception:pass
            log({'target':target,'status':'error','error':type(e).__name__})

def main():
    SOCK.parent.mkdir(parents=True,exist_ok=True)
    try:SOCK.unlink()
    except FileNotFoundError:pass
    srv=Server(str(SOCK),Handler);os.chmod(SOCK,0o600)
    print(json.dumps({'listening':str(SOCK),'allow':sorted(list(x[0] for x in ALLOW))}),flush=True)
    try:srv.serve_forever()
    finally:
        srv.server_close()
        try:SOCK.unlink()
        except FileNotFoundError:pass
if __name__=='__main__':main()
