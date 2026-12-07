#!/usr/bin/env python3
"""Post-process benchmark completion: redaction verification and final summary."""
import json, os, shutil, subprocess, sys, time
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
   (AI/'post_completion_processing.json').write_text(json.dumps(verdict,indent=2))
   print(json.dumps(verdict),flush=True)
   return 2
  newest=_newest_mtime(RAW)
  if newest is not None and time.time()-newest>stale_after and time.time()-started>stale_after:
   verdict={'post_completion':'aborted','reason':'producer dead: no evidence written in %.0fs'%stale_after,
            'waited_s':round(time.time()-started,1)}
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
 # LA-1140: the proxy log used to be copied verbatim on the ASSUMPTION it
 # is metadata-only, with the post-hoc scanner as the only control.  The
 # copy is now preventive: every line must parse as a JSON object whose
 # keys stay within the observed metadata vocabulary.  One violation
 # refuses the whole copy with a loud verdict -- a log that carries
 # prompt/content keys never reaches the evidence tree.
 _metadata_keys={'endpoint','model','status','response_bytes','request_bytes',
                 'elapsed','ts','cache_hit','cache_hit_rate','error','attempt',
                 'provider','upstream','scenario','variant',
                 'request_redactions','response_redactions',
                 'usage','cache'}
 # values must stay scalar-and-short, or (for usage/cache telemetry) flat
 # numeric dicts -- a long string value is content-shaped even under a
 # whitelisted key, so it violates too
 def _metadata_value_ok(v,depth=0):
  if v is None or isinstance(v,(bool,int,float)):
   return True
  if isinstance(v,str):
   return len(v)<=120
  if isinstance(v,dict):
   # telemetry nests numerics one or two levels deep (usage/cache details);
   # strings inside nested dicts are content-shaped and violate
   if depth>=3 or len(v)>16:
    return False
   return all(isinstance(x,(int,float)) or
              (isinstance(x,dict) and _metadata_value_ok(x,depth+1))
              for x in v.values())
  return False
 try:
  dst=AI/'tokenharbor_proxy_metadata.log'
  srcp='/home/nixon/absmax-tokenharbor-proxy/proxy.log'
  violations=[]
  with open(srcp) as _pf:
   for _ln,_line in enumerate(_pf,1):
    _line=_line.strip()
    if not _line:
     continue
    try:
     _obj=json.loads(_line)
    except Exception:
     violations.append((  _ln,'not json'))
     continue
    if not isinstance(_obj,dict) or not set(_obj).issubset(_metadata_keys):
     violations.append((_ln,'keys: '+','.join(sorted(set(_obj)-_metadata_keys))[:80]))
    elif not all(_metadata_value_ok(v) for v in _obj.values()):
     violations.append((_ln,'oversized or structured value'))
  if violations:
   steps.append({'cmd':'copy proxy metadata log','returncode':2,'stdout':'',
                 'stderr':'REFUSED: %d non-metadata line(s), first: %s -- log not copied'%(len(violations),violations[0])})
  else:
   shutil.copy2(srcp,dst)
   steps.append({'cmd':'copy proxy metadata log','returncode':0,'stdout':str(dst),'stderr':'format-validated metadata-only'})
 except Exception as e:
  steps.append({'cmd':'copy proxy metadata log','returncode':1,'stdout':'','stderr':repr(e)})
 # Repeat exact licence-secret scan inline without exposing values.
 steps.append(run([sys.executable,'re-bench/tools/scan_secret_redaction.py']))
 out={'steps':steps,'finished':time.time()}
 (AI/'post_completion_processing.json').write_text(json.dumps(out,indent=2))
 print(json.dumps({'post_completion':'complete','steps':len(steps)}),flush=True)
if __name__=='__main__':sys.exit(main() or 0)
