#!/usr/bin/env python3
"""Credential-holding TokenHarbor proxy on a loopback-only Unix socket.

The proxy exists so benchmark sandboxes can use the operator-authorised
TokenHarbor model without inheriting or reading the real API credential. It
logs metadata only: no prompts, completions, headers, or credential material.
"""
import ast, base64, hashlib, json, os, socketserver, sys, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler
from pathlib import Path

UPSTREAM='https://tokenharbor.ai/v1'
MODEL='deepseek-v4.1-flash'
AUTHORIZED_MODELS=frozenset((MODEL,'deepseek-v4.1-flash:free','deepseek-v4.1-flash-1017'))
MAX_BODY=32*1024*1024
SOCKET_PATH=Path(os.environ.get('TOKENHARBOR_PROXY_SOCKET','/home/nixon/absmax-tokenharbor-proxy/tokenharbor.sock'))
LOG_PATH=Path('/home/nixon/absmax-tokenharbor-proxy/proxy.log')
KEY=os.environ.get('TOKENHARBOR_API_KEY','')
if not KEY:
    # fallback: canonical key file — resurrection paths (cron-driven supervisor
    # restarts) inherit bare environments without the exported variable; a
    # credential-less proxy fails every lane with 'upstream credential unavailable'
    try:
        KEY=Path('/home/nixon/absmax-tokenharbor-proxy/tokenharbor.key').read_text().strip()
    except Exception:
        KEY=''


def load_redactions():
    """Exact benchmark-runtime secret redaction for provider-bound traffic.

    The legitimate-runtime-secrets attacker is intentionally given test secrets,
    but the remote model provider is not an authorized recipient of those values.
    Redact them from both requests and responses while preserving shape labels.
    """
    root=Path(os.environ.get('NX_PROXY_SECRETS_ROOT') or (Path(__file__).resolve().parents[2]/'re-bench/public-fixtures-legacy-secrets'))  # LA-1238: portable root
    out=[]
    failures=[]
    # Cover every variant with a secrets directory: redaction coverage must
    # not silently stop at whichever lanes were imagined when this list was
    # written. Absent licences are not errors — nothing derivable exists.
    for sec in sorted(root.glob('*/cipher')):
        variant=sec.parent.name
        lic_path=sec/'runtime.licence'
        if lic_path.exists():
            try:
                lic_text=lic_path.read_text().strip()
                out.append((lic_text.encode(),b'<redacted-runtime-licence>'))
                lic=json.loads(lic_text); payload=lic.get('payload') or {}
                for key in ('key_material','nonce','hwid'):
                    val=payload.get(key)
                    if isinstance(val,str) and val:
                        out.append((val.encode(),f'<redacted-licence-{key}>'.encode()))
            except Exception as e:
                failures.append('%s runtime.licence: %s'%(variant,type(e).__name__))
        shard_path=sec/'nx_seal_shard.hex'
        if shard_path.exists():
            try:
                shard=shard_path.read_text().strip()
                if shard: out.append((shard.encode(),b'<redacted-nx-seal-shard>'))
            except Exception as e:
                failures.append('%s nx_seal_shard.hex: %s'%(variant,type(e).__name__))
        # Audit R1: consume the pre-generated derivation manifest when present.
        # Packed variants bury the blob constants under ~25 encode/exec layers
        # that inline AST lookup cannot reach; nx_redaction_manifest.py peels
        # them offline and writes cipher/redaction-manifest.json.
        manifest_used=False
        manifest_path=sec/'redaction-manifest.json'
        if manifest_path.exists():
            try:
                entries=(json.loads(manifest_path.read_text()).get('entries') or [])
                if entries:
                    for ent in entries:
                        out.append((str(ent['value']).encode(),('<redacted-%s>'%ent['label']).encode()))
                    manifest_used=True
            except Exception as e:
                failures.append('%s redaction-manifest: %s'%(variant,type(e).__name__))
        # Licence-derived masks/effective native keys are sensitive even though
        # the raw artifact shares are attacker-visible. Compute them locally so
        # a legitimate-secrets agent cannot exfiltrate them merely by deriving
        # and printing the result. Never log the values themselves.
        artifact=Path(os.environ.get('NX_PROXY_BUILDS_ROOT') or str(Path(__file__).resolve().parents[2]/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds'))/variant/'cipher/artifact.py'  # LA-1238: portable root
        derivation_inputs_exist=(sec/'runtime.licence').exists() and artifact.exists()
        try:
            tree=ast.parse(artifact.read_text(encoding='utf-8',errors='surrogateescape'))
            lit={}
            for node in tree.body:
                if isinstance(node,ast.Assign):
                    for tgt in node.targets:
                        if isinstance(tgt,ast.Name):
                            try: lit[tgt.id]=ast.literal_eval(node.value)
                            except Exception: pass
            s0=base64.b64decode(lit['_BLOB_S0']); s1=base64.b64decode(lit['_BLOB_S1'])
            raw=bytes(a^b for a,b in zip(s0,s1))
            bm=hashlib.sha256(str(lit['_NX_BUILD_ID']).encode()).digest()
            basekey=bytes(b^bm[i%len(bm)] for i,b in enumerate(raw))
            lic=json.loads((sec/'runtime.licence').read_text())
            km=(lic.get('payload') or {}).get('key_material')
            cm=hashlib.sha256(b'nx-customer:'+str(km).encode()).digest()
            eff=bytes(b^cm[i%len(cm)] for i,b in enumerate(basekey))
            derived_pairs=[('licence-customer-mask',cm),('licence-effective-native-key',eff)]
            try:
                seal=(sec/'nx_seal_shard.hex').read_text().strip().encode()
            except Exception:
                seal=b''
            table=(os.environ.get('NX_TABLE_SHARD','') or '').encode()
            if seal or table:
                material=(b'nx-operator-blob:'+str(len(seal)).encode('ascii')+b':'+seal+b'|'+str(len(table)).encode('ascii')+b':'+table)
                om=hashlib.sha256(material).digest()
                effop=bytes(b^om[i%len(om)] for i,b in enumerate(eff))
                derived_pairs.extend([('licence-operator-mask',om),('licence-effective-native-key-operator',effop)])
            for label,val in derived_pairs:
                for encoded in (val.hex().encode(),val.hex().upper().encode(),base64.b64encode(val)):
                    out.append((encoded,f'<redacted-{label}>'.encode()))
        except Exception as e:
            if derivation_inputs_exist and not manifest_used:
                failures.append('%s licence-derived keys: %s'%(variant,type(e).__name__))
    # Expand exact values into JSON-escaped, hexadecimal, and base64 forms before
    # matching. OpenCode serialises tool output into JSON request bodies, so raw
    # multiline licence text usually does not appear byte-for-byte even when the
    # model is relaying that exact file content back to the provider.
    try:
        import redact_benchmark_credentials as rbc
        for val,label in rbc.collect_license_derived_secrets():
            if not val:
                continue
            for rep_val,rep_label in rbc.expand_secret_representations(val,label):
                if rep_val:
                    out.append((rep_val.encode(),f'<redacted-{rep_label}>'.encode()))
        for env_name,val in rbc.collect_env_secrets():
            if not val:
                continue
            for rep_val,rep_label in rbc.expand_secret_representations(val,'env-'+env_name):
                if rep_val:
                    out.append((rep_val.encode(),f'<redacted-{rep_label}>'.encode()))
    except Exception as e:
        failures.append('redact_benchmark_credentials collectors: %s'%type(e).__name__)
    if failures:
        # Fail closed: incomplete redaction coverage must never serve traffic.
        raise SystemExit(
            'redaction initialisation incomplete; refusing to serve traffic: '
            + '; '.join(failures))
    # Longest first avoids partial replacement when one value is a prefix/substring.
    if not out:
        # LA-1236: exception-free collection can still yield an empty
        # inventory -- zero coverage proxying provider traffic is fail-open.
        raise SystemExit(
            'redaction inventory is empty; refusing to serve traffic '
            'with zero coverage')
    return sorted(set(out),key=lambda x:len(x[0]),reverse=True)

REDACTIONS=load_redactions()

_redactions_last_refresh=[time.time()]
_REDACTIONS_REFRESH_INTERVAL_S=60

def _maybe_refresh_redactions():
    """LA-1237: rotated or regenerated secrets must enter the inventory;
    a startup-only snapshot silently stops protecting them.  Union-merge:
    a transiently unreadable secrets tree must never strip coverage."""
    if time.time()-_redactions_last_refresh[0]<_REDACTIONS_REFRESH_INTERVAL_S:
        return
    try:
        fresh=load_redactions()
    except SystemExit as exc:
        # LA-1243: SystemExit is a BaseException -- it escaped the plain
        # ``except Exception`` below, killing worker threads silently and
        # resetting every client connection.  Refresh degrades to the last
        # good inventory; startup stays fail-closed.
        fresh=None
        try:
            sys.stderr.write('proxy note: redaction refresh incomplete (%s); keeping previous inventory\n'
                             % type(exc).__name__)
        except Exception:
            pass
    except Exception:
        fresh=None  # keep the last good inventory; never widen exposure
    if fresh:
        seen={bytes(s) for s,_ in REDACTIONS}
        merged=list(REDACTIONS)
        for secret,label in fresh:
            if bytes(secret) not in seen:
                merged.append((secret,label)); seen.add(bytes(secret))
        REDACTIONS[:]=merged
    _redactions_last_refresh[0]=time.time()


def redact_bytes(data):
    _maybe_refresh_redactions()
    count=0
    for secret,label in REDACTIONS:
        if secret:
            n=data.count(secret)
            if n:
                count+=n; data=data.replace(secret,label)
    return data,count

class ThreadingUnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads=True
    # LA-1242: verified fixed -- unbounded thread-per-connection with 32 MiB
    # request bodies let a local sandbox client exhaust the host-side proxy.
    # Concurrency is bounded; excess connections are closed rather than
    # spawning unbounded threads.
    max_concurrency = int(os.environ.get('NX_PROXY_MAX_CONCURRENCY', '32'))

    def process_request(self, request, client_address):
        if not self._conc_sem.acquire(blocking=False):
            try:
                request.close()
            except Exception:
                pass
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._conc_sem.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._conc_sem.release()

    def server_bind(self):
        import threading as _th
        self._conc_sem = _th.BoundedSemaphore(self.max_concurrency)
        super().server_bind()
    allow_reuse_address=True

def _numeric_usage(value):
    """Return only numeric usage metadata; never prompt or completion content."""
    if isinstance(value,bool):
        return None
    if isinstance(value,(int,float)):
        return value
    if isinstance(value,dict):
        return {str(k):v for k,v in ((kk,_numeric_usage(vv)) for kk,vv in value.items()) if v is not None}
    return None


def usage_metrics(raw_response):
    """Extract token/cache metadata from JSON or SSE responses.

    DeepSeek-compatible upstreams may expose cache accounting as
    prompt_cache_hit_tokens/prompt_cache_miss_tokens or nested
    prompt_tokens_details.cached_tokens. Keep the schema flexible but numeric-only.
    """
    usage=None
    try:
        obj=json.loads(raw_response.decode('utf-8',errors='replace'))
        usage=obj.get('usage') if isinstance(obj,dict) else None
    except Exception:
        usage=None
    if usage is None:
        # OpenCode commonly uses SSE. Usage often appears only in the terminal
        # chunk; scan data lines and keep the last usage object.
        try:
            for line in raw_response.decode('utf-8',errors='replace').splitlines():
                if not line.startswith('data:') or line.startswith('data: [DONE]'):
                    continue
                try:
                    obj=json.loads(line[5:].strip())
                except Exception:
                    continue
                if isinstance(obj,dict) and isinstance(obj.get('usage'),dict):
                    usage=obj.get('usage')
        except Exception:
            pass
    clean=_numeric_usage(usage or {}) or {}
    details=usage.get('prompt_tokens_details') if isinstance(usage,dict) else {}
    if not isinstance(details,dict): details={}
    hit=(usage.get('prompt_cache_hit_tokens') if isinstance(usage,dict) else None)
    if hit is None: hit=usage.get('cache_hit_tokens') if isinstance(usage,dict) else None
    if hit is None: hit=details.get('cached_tokens')
    miss=(usage.get('prompt_cache_miss_tokens') if isinstance(usage,dict) else None)
    if miss is None: miss=usage.get('cache_miss_tokens') if isinstance(usage,dict) else None
    prompt=(usage.get('prompt_tokens') if isinstance(usage,dict) else None)
    try: hit=int(hit or 0)
    except Exception: hit=0
    try: miss=int(miss or 0)
    except Exception: miss=0
    try: prompt=int(prompt or 0)
    except Exception: prompt=0
    cache={'prompt_cache_hit_tokens':hit,'prompt_cache_miss_tokens':miss,'cache_hit_present':bool(hit),'cache_accounting_present':bool(hit or miss or details.get('cached_tokens') is not None)}
    if prompt:
        cache['cache_hit_rate']=round(hit/float(prompt),6)
    return clean,cache


def log(obj):
    obj=dict(obj); obj['ts']=time.time()
    LOG_PATH.parent.mkdir(parents=True,exist_ok=True)
    with open(LOG_PATH,'a') as f: f.write(json.dumps(obj)+'\n')

class Handler(BaseHTTPRequestHandler):
    server_version='absmax-tokenharbor-proxy/1.0'
    def log_message(self,fmt,*args):
        return

    def _json(self,status,obj):
        body=json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path.split('?',1)[0]=='/v1/models':
            self._json(200,{'object':'list','data':[{'id':m,'object':'model','created':0,'owned_by':'tokenharbor'} for m in sorted(AUTHORIZED_MODELS)]})
        else:
            self._json(404,{'error':'endpoint not permitted'})

    def do_POST(self):
        path=self.path.split('?',1)[0]
        if path!='/v1/chat/completions':
            self._json(404,{'error':'endpoint not permitted'}); return
        try: n=int(self.headers.get('Content-Length','0'))
        except Exception: n=0
        if n<=0 or n>MAX_BODY:
            self._json(413,{'error':'invalid or oversized request body'}); return
        body=self.rfile.read(n)
        body,request_redactions=redact_bytes(body)
        try:
            obj=json.loads(body)
        except Exception:
            self._json(400,{'error':'request body must be JSON'}); return
        model=obj.get('model')
        if model not in AUTHORIZED_MODELS:
            self._json(403,{'error':'model not permitted in benchmark proxy','allowed_models':sorted(AUTHORIZED_MODELS)}); return
        if not KEY:
            self._json(500,{'error':'proxy upstream credential unavailable'}); return
        req=urllib.request.Request(UPSTREAM+'/chat/completions',data=body,method='POST')
        req.add_header('Authorization','Bearer '+KEY)
        req.add_header('Content-Type',self.headers.get('Content-Type','application/json'))
        req.add_header('Accept',self.headers.get('Accept','application/json'))
        req.add_header('User-Agent','absmax-benchmark-credential-proxy')
        t0=time.time(); sent=0; status=None; response_redactions=0; usage={}; cache_metrics={}
        try:
            resp=urllib.request.urlopen(req,timeout=345)
            status=resp.status
            self.send_response(status)
            # Forward semantic response headers but not connection/framing headers.
            for k,v in resp.headers.items():
                if k.lower() in {'connection','transfer-encoding','content-length','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','upgrade'}:
                    continue
                self.send_header(k,v)
            self.send_header('Connection','close')
            self.end_headers()
            # Buffer before forwarding so exact runtime-secret redaction cannot be
            # defeated by chunk boundaries. Responses in this benchmark are small
            # enough for memory buffering; metadata logging still excludes content.
            # LA-1239: unbounded upstream reads let an infinite/large response
            # consume arbitrary memory.  Bounded read; the redaction applies
            # to whatever is forwarded, so truncation is fail-safe for secrecy
            # and honestly signaled.
            raw_response=resp.read(64*1024*1024+1)
            if len(raw_response)>64*1024*1024:
                raw_response=raw_response[:64*1024*1024]
                sys.stderr.write('proxy warning: upstream response truncated at 64 MiB cap\n')
            redacted_response,response_redactions=redact_bytes(raw_response)
            usage,cache_metrics=usage_metrics(redacted_response)
            self.wfile.write(redacted_response); self.wfile.flush(); sent=len(redacted_response)
        except urllib.error.HTTPError as e:
            status=e.code
            try: errbody=e.read()
            except Exception: errbody=b'{"error":"upstream error"}'
            self.send_response(status)
            self.send_header('Content-Type',e.headers.get('Content-Type','application/json'))
            errbody,error_redactions=redact_bytes(errbody)
            response_redactions+=error_redactions
            self.send_header('Content-Length',str(len(errbody)))
            self.send_header('Connection','close')
            self.end_headers(); self.wfile.write(errbody); sent=len(errbody)
        except Exception as e:
            status='proxy-error'
            try: self._json(502,{'error':'upstream proxy failure','detail':type(e).__name__})
            except Exception: pass
        log({'endpoint':path,'model':model,'status':status,'response_bytes':sent,'elapsed':round(time.time()-t0,3),'request_redactions':request_redactions,'response_redactions':response_redactions,'usage':usage,'cache':cache_metrics})

def main():
    if not KEY:
        print('TOKENHARBOR_API_KEY missing',file=sys.stderr); return 2
    SOCKET_PATH.parent.mkdir(parents=True,exist_ok=True)
    try: SOCKET_PATH.unlink()
    except FileNotFoundError: pass
    srv=ThreadingUnixServer(str(SOCKET_PATH),Handler)
    os.chmod(SOCKET_PATH,0o600)
    # LA-1222: attest redaction readiness so the harness gate can fail closed
    # on proxy death, stale pids, or redaction-free startup -- the same
    # contract the kern and opencode-go lanes already carry.
    ready_path=Path(os.environ.get('TOKENHARBOR_PROXY_READY','/home/nixon/absmax-tokenharbor-proxy/tokenharbor-proxy.ready'))
    ready_path.write_text(json.dumps({'ready':True,'pid':os.getpid(),'socket':str(SOCKET_PATH),'model':MODEL,'redaction_count':len(REDACTIONS)}))
    print(json.dumps({'listening':str(SOCKET_PATH),'model':MODEL}),flush=True)
    try: srv.serve_forever()
    finally:
        srv.server_close()
        try: SOCKET_PATH.unlink()
        except FileNotFoundError: pass

if __name__=='__main__': sys.exit(main())
