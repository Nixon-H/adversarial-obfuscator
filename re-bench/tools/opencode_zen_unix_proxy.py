#!/usr/bin/env python3
"""Credential-holding OpenCode Zen free-tier proxy on a loopback-only Unix socket.

The proxy exists so benchmark sandboxes can use operator-authorised free-tier
models (capability-scaling pilot lanes) without inheriting or reading the real
API credential. It logs metadata only: no prompts, completions, headers, or
credential material.

Authorisation boundary (operator, 2026-12-27): deepseek v4.1 family plus free-tier
models only -- no paid tiers, no deepseek-v4-pro, no other subscription models.
hy4 lanes remain retired under the standing rule and are deliberately absent.
"""
import ast, base64, hashlib, json, os, socketserver, sys, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler
from pathlib import Path

UPSTREAM='https://opencode.ai/inference/openai/v1'
ORG_ID=os.environ.get('OPENCODE_ORG_ID','org_01M5AP7S9F8ETH1HZ6B6YYQSV1')
MODEL='big-pickle'
AUTHORIZED_MODELS=frozenset(('big-pickle','mimo-v2.6-flash-free','deepseek-v4.1-flash-free'))
MAX_BODY=32*1024*1024
SOCKET_PATH=Path(os.environ.get('OPENCODE_ZEN_PROXY_SOCKET','/home/nixon/absmax-tokenharbor-proxy/opencode-zen.sock'))
LOG_PATH=Path('/home/nixon/absmax-tokenharbor-proxy/opencode-zen-proxy.log')
KEY_PATH=Path('/home/nixon/absmax-tokenharbor-proxy/opencode-zen.key')
READY_PATH=Path(os.environ.get('OPENCODE_ZEN_PROXY_READY','/home/nixon/absmax-tokenharbor-proxy/opencode-zen-proxy.ready'))
KEY=os.environ.get('OPENCODE_API_KEY','')
if not KEY and KEY_PATH.exists():
    try: KEY=KEY_PATH.read_text().strip()
    except Exception: KEY=''

def current_key():
    """Resolve the upstream credential per request. The opencode session
    token refreshes when the TUI runs; the key file is kept in sync externally
    and re-read here so a rotation does not silently kill lanes (the Dec-21
    stale-credential failure mode)."""
    env=os.environ.get('OPENCODE_API_KEY','')
    if env: return env
    try: return KEY_PATH.read_text().strip()
    except Exception: return KEY


def load_redactions(root=None):
    """Exact benchmark-runtime secret redaction for provider-bound traffic.

    The legitimate-runtime-secrets attacker is intentionally given test secrets,
    but the remote model provider is not an authorized recipient of those values.
    Redact them from both requests and responses while preserving shape labels.

    ``root`` is injectable for tests; production uses the hardcoded secrets tree.
    """
    if root is None:
        root=os.environ.get('NX_PROXY_SECRETS_ROOT') or str(Path(__file__).resolve().parents[2]/'re-bench/public-fixtures-legacy-secrets')  # LA-1238: portable root
    root=Path(root)
    out=[]
    failures=[]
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
        # Licence-derived masks/effective native keys are sensitive even though
        # the raw artifact shares are attacker-visible. Compute them locally so
        # a legitimate-secrets agent cannot exfiltrate them merely by deriving
        # and printing the result. Never log the values themselves.
        # Derivation inputs: the licence parse above and the artifact blob. If both
        # exist, derivation failure means licence-derived values are exfiltratable
        # but unredacted — fatal. If the artifact does not exist, the derived values
        # do not exist either, so there is nothing to leak and skipping is correct.
        artifact=Path(os.environ.get('NX_PROXY_BUILDS_ROOT') or str(Path(__file__).resolve().parents[2]/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds'))/variant/'cipher/artifact.py'  # LA-1238: portable root
        derivation_inputs_exist=lic_path.exists() and artifact.exists()
        # Audit R1: prefer the pre-generated derivation manifest when present.
        # Packed variants bury the blob constants under ~25 encode/exec layers
        # that inline AST lookup cannot reach; nx_redaction_manifest.py peels
        # them offline and writes cipher/redaction-manifest.json. A malformed
        # manifest is fatal, same as a derivation failure.
        manifest_used=False
        manifest_path=sec/'redaction-manifest.json'
        if manifest_path.exists():
            try:
                entries=json.loads(manifest_path.read_text()).get('entries') or []
                if entries:
                    for ent in entries:
                        out.append((str(ent['value']).encode(),('<redacted-%s>'%ent['label']).encode()))
                    manifest_used=True
                else:
                    failures.append('%s redaction-manifest: empty entries'%variant)
            except Exception as e:
                failures.append('%s redaction-manifest: %s'%(variant,type(e).__name__))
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
    # The collector module is part of this repository: if it is missing or its
    # collectors raise, redaction coverage is unknowable — that is fatal, not
    # skippable. Empty collector results are fine (no such secrets exist).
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
        # Fail closed: a proxy that cannot account for every present secret must
        # never serve provider traffic. Raising here aborts module import, so the
        # proxy cannot start, and any test/import consumer sees the failure loudly.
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
        # LA-1243: load_redactions signals incomplete coverage with
        # SystemExit, which is a BaseException -- it escaped the
        # ``except Exception`` below, killed the worker thread before any
        # response or log line (threads swallow SystemExit silently), and
        # because the refresh timestamp never advanced EVERY subsequent
        # request died the same way: a total transport outage presented
        # client-side as immediate ECONNRESET.  Honour the documented
        # design instead: keep the last good inventory and never widen
        # exposure.  Startup remains fail-closed; only refresh degrades.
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
    oc_tokens=(usage.get('opencode') or {}).get('tokens') if isinstance(usage,dict) else {}
    if not isinstance(oc_tokens,dict): oc_tokens={}
    hit=(usage.get('prompt_cache_hit_tokens') if isinstance(usage,dict) else None)
    if hit is None: hit=usage.get('cache_hit_tokens') if isinstance(usage,dict) else None
    if hit is None: hit=details.get('cached_tokens')
    if not hit: hit=oc_tokens.get('cache_read')
    miss=(usage.get('prompt_cache_miss_tokens') if isinstance(usage,dict) else None)
    if miss is None: miss=usage.get('cache_miss_tokens') if isinstance(usage,dict) else None
    prompt=(usage.get('prompt_tokens') if isinstance(usage,dict) else None)
    try: hit=int(hit or 0)
    except Exception: hit=0
    try: miss=int(miss or 0)
    except Exception: miss=0
    try: prompt=int(prompt or 0)
    except Exception: prompt=0
    cache={'prompt_cache_hit_tokens':hit,'prompt_cache_miss_tokens':miss,'cache_write_5m_tokens':int(oc_tokens.get('cache_write_5m') or 0),'cache_write_1h_tokens':int(oc_tokens.get('cache_write_1h') or 0),'cache_hit_present':bool(hit),'cache_accounting_present':bool(hit or miss or details.get('cached_tokens') is not None or oc_tokens)}
    if prompt:
        cache['cache_hit_rate']=round(hit/float(prompt),6)
    return clean,cache


_SENSITIVE_FIELDS=('authorization','api_key','apikey','secret','password','credential','x-api-key','cookie')
def _redact(k,v):
    lk=str(k).lower()
    if any(s in lk for s in _SENSITIVE_FIELDS):
        return True
    # token-named fields are redacted only when the value is credential-
    # shaped; numeric usage counters (prompt_tokens etc.) must survive
    # because the cache summarizer does arithmetic on them.
    return 'token' in lk and isinstance(v,str) and len(v)>=16
def _scrub(o):
    if isinstance(o,dict):
        return {k:('[redacted]' if _redact(k,v) else _scrub(v)) for k,v in o.items()}
    if isinstance(o,list):
        return [_scrub(v) for v in o]
    return o
def log(obj):
    obj=_scrub(dict(obj)); obj['ts']=time.time()
    LOG_PATH.parent.mkdir(parents=True,exist_ok=True)
    with open(LOG_PATH,'a') as f: f.write(json.dumps(obj)+'\n')

class Handler(BaseHTTPRequestHandler):
    server_version='absmax-opencode-zen-proxy/1.0'
    protocol_version='HTTP/1.1'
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
            self._json(200,{'object':'list','data':[{'id':m,'object':'model','created':0,'owned_by':'opencode-zen'} for m in sorted(AUTHORIZED_MODELS)]})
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
        # Pin optional cache/routing metadata to stable values. These fields do
        # not change the analysis prompt; they prevent avoidable cache-domain
        # churn when the client omits them or varies incidental retry metadata.
        # DeepSeek/OpenCode cache use remains best-effort and is measured from
        # provider usage accounting rather than assumed.
        # LA-1241 adjudication: the shared cache domain is deliberate for the
        # operator-authorised cache-aware continuation lane.  Consequently a
        # hit measures a warm shared-cache adversary, not independent
        # cold-cache resistance; attempts are cache-contaminating by design.
        # What must not be attacker-influenced is the routing identity itself,
        # so the server pins this key instead of accepting sandbox input.
        # Assignment is deliberate rather than setdefault: request-body cache
        # routing is attacker-controlled and must never survive the proxy.
        obj['prompt_cache_key']='absmax-benchmark-zenfree-v1'
        if isinstance(obj.get('stream_options'),dict):
            obj['stream_options'].setdefault('include_usage',True)
        elif obj.get('stream'):
            obj['stream_options']={'include_usage':True}
        body=json.dumps(obj,separators=(',',':')).encode()
        key=current_key()
        if not key:
            self._json(500,{'error':'proxy upstream credential unavailable'}); return
        req=urllib.request.Request(UPSTREAM+'/chat/completions',data=body,method='POST')
        req.add_header('Authorization','Bearer '+key)
        req.add_header('x-opencode-org-id',ORG_ID)
        # OpenCode Go uses these headers for client identification and cache-aware
        # routing. LA-1241: a sandbox agent could supply x-opencode-session and
        # thereby reshape cache routing/session identity -- the client value is
        # untrusted and dropped.  The session is pinned server-side; the shared
        # benchmark cache domain is a deliberate operator-authorised design
        # (cache-aware continuation) and measured, not hidden.
        if self.headers.get('x-opencode-session'):
            sys.stderr.write('proxy note: client-supplied x-opencode-session dropped (untrusted)\n')
        session=(os.environ.get('OPENCODE_ZEN_SESSION') or 'absmax-benchmark-zenfree-v1')
        req.add_header('x-opencode-session',session)
        req.add_header('x-opencode-client','absmax-benchmark/1.0')
        req.add_header('Content-Type',self.headers.get('Content-Type','application/json'))
        req.add_header('Accept',self.headers.get('Accept','application/json'))
        req.add_header('User-Agent','absmax-benchmark/1.0')
        t0=time.time(); sent=0; status=None; response_redactions=0; usage={}; cache_metrics={}
        try:
            resp=urllib.request.urlopen(req,timeout=345)
            status=resp.status
            # Stream the upstream response while retaining enough trailing bytes
            # to catch exact secrets that span chunk boundaries. Chunked transfer
            # gives the client a well-formed end-of-stream marker while preserving
            # first-byte progress during long model generations; buffering the
            # whole response caused OpenCode fetch timeouts/ECONNRESET retries.
            self.send_response(status)
            for k,v in resp.headers.items():
                if k.lower() in {'connection','transfer-encoding','content-length','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','upgrade'}:
                    continue
                self.send_header(k,v)
            self.send_header('Transfer-Encoding','chunked')
            self.end_headers()
            max_secret=max((len(x) for x,_ in REDACTIONS),default=1)
            carry=max(1,max_secret-1)
            pending=b''; raw_response=b''; sent=0
            def emit(data,final=False):
                nonlocal pending,raw_response,sent,response_redactions
                # LA-1239: raw_response accumulated the entire upstream stream
                # unboundedly for end-of-stream usage extraction.  The usage
                # object arrives in the final SSE chunks, so a bounded tail
                # window preserves metrics while capping memory.
                raw_response=(raw_response+data)[-2*1024*1024:]
                pending+=data
                if final:
                    out=pending;pending=b''
                elif len(pending)>carry:
                    cut=len(pending)-carry
                    # A secret beginning before the cut but ending after it would
                    # otherwise be emitted as an unmatched partial prefix and could
                    # never be reassembled for later redaction. Scan the full
                    # pending buffer first: any match spanning the cut clamps
                    # emission back to the match start, so the whole secret stays
                    # buffered until it can be redacted complete.
                    earliest=cut
                    for secret,_label in REDACTIONS:
                        if not secret:
                            continue
                        pos=pending.find(secret)
                        while pos!=-1:
                            end=pos+len(secret)
                            if pos<cut<end:
                                earliest=min(earliest,pos)
                                break
                            pos=pending.find(secret,pos+1)
                    out=pending[:earliest];pending=pending[earliest:]
                    if not out:
                        return
                else:
                    return
                redacted,n=redact_bytes(out)
                response_redactions+=n
                if redacted:
                    frame=(hex(len(redacted))[2:]+'\r\n').encode()+redacted+b'\r\n'
                    self.wfile.write(frame);self.wfile.flush();sent+=len(redacted)
            while True:
                chunk=(resp.read1(16384) if hasattr(resp,"read1") else resp.read(16384))
                if not chunk:break
                emit(chunk)
            emit(b'',final=True)
            self.wfile.write(b'0\r\n\r\n');self.wfile.flush()
            usage,cache_metrics=usage_metrics(raw_response)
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
        log({'endpoint':path,'model':model,'session':session,'status':status,'response_bytes':sent,'elapsed':round(time.time()-t0,3),'request_redactions':request_redactions,'response_redactions':response_redactions,'usage':usage,'cache':cache_metrics})

def main():
    if not KEY:
        print('OPENCODE_API_KEY missing',file=sys.stderr); return 2
    SOCKET_PATH.parent.mkdir(parents=True,exist_ok=True)
    try: SOCKET_PATH.unlink()
    except FileNotFoundError: pass
    srv=ThreadingUnixServer(str(SOCKET_PATH),Handler)
    os.chmod(SOCKET_PATH,0o600)
    READY_PATH.write_text(json.dumps({'ready':True,'pid':os.getpid(),'socket':str(SOCKET_PATH),'model':MODEL,'redaction_count':len(REDACTIONS)}))
    print(json.dumps({'listening':str(SOCKET_PATH),'model':MODEL,'redaction_count':len(REDACTIONS)}),flush=True)
    try: srv.serve_forever()
    finally:
        srv.server_close()
        try: SOCKET_PATH.unlink()
        except FileNotFoundError: pass
        try: READY_PATH.unlink()
        except FileNotFoundError: pass

if __name__=='__main__': sys.exit(main())
