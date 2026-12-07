#!/usr/bin/env python3
"""mitmproxy addon for the operator-authorised OpenCode Hy4 benchmark lane.

The benchmark sandbox is network-namespace isolated. This host-side proxy is the
only HTTPS egress path for opencode.ai/models.opencode.ai. It terminates TLS
outside the sandbox so exact runtime licence/key/shard material can be redacted
before provider transmission. It never logs secret values.
"""
import base64, json, os, sys, threading, time
from pathlib import Path

from mitmproxy import http

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'re-bench/tools'))
try:
    import redact_benchmark_credentials as rbc
except Exception as e:
    # Fail closed: without the collector module there is no redaction
    # coverage at all, so relaying traffic would leak runtime secrets.
    raise SystemExit(
        'redaction collector module unavailable; refusing to serve traffic: '
        + type(e).__name__)

ALLOWED_HOSTS={'opencode.ai','models.opencode.ai'}
STATS=Path(os.environ.get('ABSMAX_MITM_STATS','/home/nixon/absmax-tokenharbor-proxy/opencode-mitm-stats.jsonl'))
REDACTION=b'<redacted-absmax-runtime-secret>'
LOCK=threading.Lock()


def _hex_variants(value):
    out=[]
    v=value.strip()
    if len(v)>=16 and len(v)%2==0 and all(c in '0123456789abcdefABCDEF' for c in v):
        out.append(v.upper())
        try:
            raw=bytes.fromhex(v)
            out.append(base64.b64encode(raw).decode())
        except Exception:
            pass
    return out


def collect_exact_secrets():
    pairs=[]
    if rbc is not None:
        try:
            for val,label in rbc.collect_license_derived_secrets():
                if val and len(val)>=8:
                    pairs.append((label,val))
        except Exception as e:
            raise SystemExit(
                'licence-derived secret collection failed; refusing to serve traffic: '
                + type(e).__name__)
        try:
            for name,val in rbc.collect_env_secrets():
                if val and len(val)>=8:
                    pairs.append(('env-'+name,val))
        except Exception as e:
            raise SystemExit(
                'env secret collection failed; refusing to serve traffic: '
                + type(e).__name__)
    # Optional non-sensitive test canary used only for local validation.
    canary=os.environ.get('ABSMAX_MITM_TEST_CANARY')
    if canary:
        pairs.append(('test-canary',canary))
    expanded=[]
    for label,val in pairs:
        if rbc is not None:
            expanded.extend((rep_label,rep_val) for rep_val,rep_label in rbc.expand_secret_representations(val,label))
        else:
            expanded.append((label,val))
            for variant in _hex_variants(val):
                expanded.append((label+'-encoded-variant',variant))
    # Longest first avoids partial replacement when one value contains another.
    uniq=[];seen=set()
    for label,val in sorted(expanded,key=lambda x:len(x[1]),reverse=True):
        b=val.encode()
        if b and b not in seen:
            seen.add(b);uniq.append((label,b))
    return uniq


def redact_bytes(data,secrets):
    if not data:
        return data,{}
    out=data;counts={}
    for label,secret in secrets:
        if isinstance(secret,str):
            secret=secret.encode()
        count=out.count(secret)
        if count:
            out=out.replace(secret,REDACTION)
            counts[label]=counts.get(label,0)+count
    return out,counts


class OpenCodeHy4Redactor:
    REFRESH_INTERVAL_S=60

    def __init__(self):
        self.secrets=collect_exact_secrets()
        if not self.secrets:
            # LA-1173: import/collection failures already fail closed, but
            # a successful collection that finds ZERO secrets is the same
            # hazard in a quieter form -- the proxy would relay traffic
            # with no redaction coverage at all.
            raise SystemExit(
                'secret inventory is empty; refusing to serve traffic '
                'with zero redaction coverage')
        self._last_refresh=time.time()
        self.started=time.time()

    def _maybe_refresh(self):
        # LA-1174: keys generated or rotated after startup must enter the
        # redaction inventory; a startup-only snapshot silently stops
        # protecting them.
        if time.time()-self._last_refresh>self.REFRESH_INTERVAL_S:
            try:
                fresh=collect_exact_secrets()
                if fresh:
                    # union, never narrowing: a transiently unreadable
                    # secrets dir must not strip existing coverage
                    seen={bytes(s) for _,s in self.secrets}
                    merged=list(self.secrets)
                    for label,sec in fresh:
                        if bytes(sec) not in seen:
                            merged.append((label,sec));seen.add(bytes(sec))
                    self.secrets=merged
            except Exception:
                pass  # keep the last good inventory; never widen exposure
            self._last_refresh=time.time()

    _stats_failures = 0

    def _stats(self,obj):
        obj=dict(obj)
        obj['ts']=time.time()
        try:
            STATS.parent.mkdir(parents=True,exist_ok=True)
            with LOCK:
                with STATS.open('a') as f:
                    f.write(json.dumps(obj,sort_keys=True)+'\n')
        except Exception as exc:
            # LA-1176: telemetry failure used to vanish silently --
            # redaction events and blocked-host evidence disappearing
            # without a trace.  Failures are counted and signalled on
            # stderr, the proxy's operational channel.
            type(self)._stats_failures += 1
            if type(self)._stats_failures in (1, 10, 100) or type(self)._stats_failures % 1000 == 0:
                try:
                    sys.stderr.write(('mitm stats write failing (%d): %s' + chr(10))
                                     % (type(self)._stats_failures, type(exc).__name__))
                except Exception:
                    pass

    # LA-1175: headers that are NEVER legitimate for the upstream inference
    # API.  Cookies and session tokens serve no purpose upstream and are a
    # pure leak vector, so their values are generically redacted regardless
    # of inventory coverage.  authorization/x-api-key are NOT in this set:
    # the proxy relays client auth upstream, so generically redacting them
    # would break every legitimate request -- they keep exact-inventory
    # redaction, which covers licence-derived secrets appearing where they
    # never should.
    NON_UPSTREAM_CREDENTIAL_HEADERS={'cookie','cookie2','x-session-token','x-session','set-cookie'}

    def _redact_headers(self,headers):
        counts={}
        try:
            for key,value in list(headers.items()):
                new,c=redact_bytes(value.encode('utf-8','surrogateescape'),self.secrets)
                if c:
                    headers[key]=new.decode('utf-8','surrogateescape')
                    for label,n in c.items():counts[label]=counts.get(label,0)+n
                if key.lower() in self.NON_UPSTREAM_CREDENTIAL_HEADERS and value:
                    # Generic protection for credentials that serve no
                    # upstream purpose: session material passes through
                    # exact-only redaction whenever the inventory lacks it.
                    if REDACTION.decode() not in headers.get(key,''):
                        headers[key]=REDACTION.decode('utf-8')
                        counts['non-upstream-credential-generic']=counts.get('non-upstream-credential-generic',0)+1
        except Exception:
            pass
        return counts

    def request(self,flow:http.HTTPFlow):
        host=(flow.request.pretty_host or '').lower().rstrip('.')
        if host not in ALLOWED_HOSTS:
            flow.response=http.Response.make(403,b'absmax benchmark proxy: host not allowed\n',{'content-type':'text/plain'})
            self._stats({'event':'blocked-host','host':host,'scheme':flow.request.scheme})
            return
        self._maybe_refresh()
        counts={}
        for label,n in self._redact_headers(flow.request.headers).items():
            counts[label]=counts.get(label,0)+n
        body=flow.request.content or b''
        new,c=redact_bytes(body,self.secrets)
        if c:
            flow.request.content=new
            for label,n in c.items():counts[label]=counts.get(label,0)+n
        self._stats({'event':'request','host':host,'path':(flow.request.path or '').split('?',1)[0],'body_bytes':len(body),'redactions':counts,'secret_count':len(self.secrets)})

    def response(self,flow:http.HTTPFlow):
        host=(flow.request.pretty_host or '').lower().rstrip('.')
        if host not in ALLOWED_HOSTS:
            return
        counts=self._redact_headers(flow.response.headers) if flow.response else {}
        body=(flow.response.content or b'') if flow.response else b''
        new,c=redact_bytes(body,self.secrets)
        if c and flow.response:
            flow.response.content=new
            for label,n in c.items():counts[label]=counts.get(label,0)+n
        self._stats({'event':'response','host':host,'status':getattr(flow.response,'status_code',None),'body_bytes':len(body),'redactions':counts})


addons=[OpenCodeHy4Redactor()]
