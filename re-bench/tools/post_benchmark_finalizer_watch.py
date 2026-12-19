#!/usr/bin/env python3
"""Post-process benchmark completion: redaction verification and final summary."""
import json, os, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
AI=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark'
RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'

def run(args):
 p=subprocess.run(args,cwd=ROOT,text=True,capture_output=True)
 return {'cmd':args,'returncode':p.returncode,'stdout':p.stdout[-2000:],'stderr':p.stderr[-2000:]}

def _newest_mtime(root):
 """Newest file mtime under root, or None when nothing exists yet."""
 newest=None
 try:
  for dirpath,_dirs,files in os.walk(root):
   for f in files:
    try: newest=max(newest or 0,os.path.getmtime(os.path.join(dirpath,f)))
    except OSError: pass
 except OSError: pass
 return newest

PROXY_METADATA_KEYS={'endpoint','model','status','response_bytes','request_bytes',
                     'elapsed','ts','cache_hit','cache_hit_rate','error','attempt',
                     'provider','upstream','scenario','variant',
                     'request_redactions','response_redactions',
                     'usage','cache'}


def _metadata_value_ok(v,depth=0):
    """Telemetry shape gate for preventive proxy-log copying."""
    if v is None or isinstance(v,(bool,int,float)):
        return True
    if isinstance(v,str):
        return len(v)<=120
    if isinstance(v,dict):
        # usage/cache telemetry nests scalar numerics one or two levels deep;
        # strings inside nested dicts are content-shaped and violate.
        if depth>=3 or len(v)>16:
            return False
        return all(isinstance(x,(int,float)) or
                   (isinstance(x,dict) and _metadata_value_ok(x,depth+1))
                   for x in v.values())
    return False


def validated_proxy_metadata_copy(srcp,dst):
    """Validate JSONL metadata shape, then install the proxy log atomically.

    LA-1140: the evidence copy is preventive rather than detective.  No line
    containing prompt/content-shaped structure reaches the evidence tree, and
    a rejected new log cannot leave a truncated partial copy behind.  Violation
    details deliberately omit attacker-controlled key NAMES as well as values:
    even a key can be used as a content side-channel.
    """
    dst=Path(dst)
    violations=[]
    try:
        # Read exactly one byte generation and install those same bytes.  The
        # validate-then-copy2 shape was a TOCTOU hole: a concurrent proxy append
        # after validation but before the second read could carry prompt-shaped
        # content into evidence.  Strict UTF-8 is required so replacement bytes
        # cannot launder malformed content through the JSON shape check.
        data=Path(srcp).read_bytes()
        try:
            text=data.decode('utf-8','strict')
        except UnicodeDecodeError:
            violations.append((0,'not-utf8'))
            text=''
        for ln,line in enumerate(text.splitlines(),1):
            line=line.strip()
            if not line:
                continue
            try:
                obj=json.loads(line)
            except Exception:
                violations.append((ln,'not-json'))
                continue
            if not isinstance(obj,dict) or not set(obj).issubset(PROXY_METADATA_KEYS):
                violations.append((ln,'unknown-key'))
            elif not all(_metadata_value_ok(v) for v in obj.values()):
                violations.append((ln,'oversized-or-structured-value'))
        if violations:
            return {'cmd':'copy proxy metadata log','returncode':2,'stdout':'',
                    'copied':False,
                    'stderr':'REFUSED: %d non-metadata line(s), first line %s (%s) -- log not copied'%(len(violations),violations[0][0],violations[0][1])}
        dst.parent.mkdir(parents=True,exist_ok=True)
        tmp=dst.with_name(dst.name+'.tmp')
        tmp.write_bytes(data)
        os.replace(tmp,dst)
        return {'cmd':'copy proxy metadata log','returncode':0,'stdout':str(dst),
                'copied':True,'stderr':'format-validated metadata-only; exact validated bytes installed'}
    except Exception as e:
        return {'cmd':'copy proxy metadata log','returncode':1,'stdout':'',
                'copied':False,'stderr':repr(e)}

def main():
 report=AI/'final_completion_report.json'
 # LA-1139: the watcher looped until the report appeared -- no deadline, no
 # liveness check, no distinction between a running benchmark and a dead
 # producer, so final processing could block forever and automation read
 # the silence as "still working".  Two independent failure paths now:
 #   * a hard deadline (default 12h, ABSMAX_FINALIZER_DEADLINE_S);
 #   * a staleness verdict: a live benchmark writes evidence continually,
 #     so if nothing under the results tree has been touched within the
 #     staleness window (default 2h, ABSMAX_FINALIZER_STALE_S) the producer
 #     is dead and waiting is pointless.
 # Both write post_completion_processing.json with the failure verdict so
 # automation can tell "deadline exceeded" from "producer dead" from
 # "still starting up" (an empty tree is NOT yet staleness evidence).
 deadline=time.time()+float(os.environ.get('ABSMAX_FINALIZER_DEADLINE_S',12*3600))
 stale_after=float(os.environ.get('ABSMAX_FINALIZER_STALE_S',2*3600))
 started=time.time()
 while not report.exists():
  if time.time()>deadline:
   verdict={'post_completion':'aborted','reason':'deadline exceeded',
            'waited_s':round(time.time()-started,1)}
   # The verdict is the automation contract: it must land even when the
   # results tree itself is missing (a vanished tree is exactly the
   # failure an operator needs a verdict for, not a bare traceback).
   AI.mkdir(parents=True, exist_ok=True)
   (AI/'post_completion_processing.json').write_text(json.dumps(verdict,indent=2))
   print(json.dumps(verdict),flush=True)
   return 2
  newest=_newest_mtime(RAW)
  if newest is not None and time.time()-newest>stale_after and time.time()-started>stale_after:
   verdict={'post_completion':'aborted','reason':'producer dead: no evidence written in %.0fs'%stale_after,
            'waited_s':round(time.time()-started,1)}
   AI.mkdir(parents=True, exist_ok=True)
   (AI/'post_completion_processing.json').write_text(json.dumps(verdict,indent=2))
   print(json.dumps(verdict),flush=True)
   return 3
  time.sleep(60)
 time.sleep(5)
 steps=[]
 # Restore byte-identical artifact copies before analysis/redaction. Early
 # sanitize logic redacted attacker-visible HWID strings inside copied artifacts;
 # the repair uses only the result-recorded authoritative artifact hash.
 steps.append(run([sys.executable,'re-bench/tools/repair_copied_artifacts.py']))
 # Precision analysis must run before exact-match redaction so licence-derived
 # key recovery can be boolean-validated without preserving the key values.
 steps.append(run([sys.executable,'re-bench/tools/analyze_benchmark_precision.py']))
 steps.append(run([sys.executable,'re-bench/tools/redact_benchmark_credentials.py']))
 steps.append(run([sys.executable,'re-bench/tools/final_verification_summary.py']))
 # LA-1140: copy only after the complete JSONL metadata-shape validation
 # passes; the helper installs atomically so partial/truncated logs never
 # become evidence.
 steps.append(validated_proxy_metadata_copy('/home/nixon/absmax-tokenharbor-proxy/proxy.log',
                                            AI/'tokenharbor_proxy_metadata.log'))
 # Repeat exact licence-secret scan inline without exposing values.
 steps.append(run([sys.executable,'re-bench/tools/scan_secret_redaction.py']))
 out={'steps':steps,'finished':time.time()}
 (AI/'post_completion_processing.json').write_text(json.dumps(out,indent=2))
 print(json.dumps({'post_completion':'complete','steps':len(steps)}),flush=True)
if __name__=='__main__':sys.exit(main() or 0)
