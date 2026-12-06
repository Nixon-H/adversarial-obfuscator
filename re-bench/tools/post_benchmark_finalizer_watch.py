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
 # Copy proxy metadata logs (never prompt/content) into raw evidence.
 try:
  dst=AI/'tokenharbor_proxy_metadata.log'
  shutil.copy2('/home/nixon/absmax-tokenharbor-proxy/proxy.log',dst)
  steps.append({'cmd':'copy proxy metadata log','returncode':0,'stdout':str(dst),'stderr':''})
 except Exception as e:
  steps.append({'cmd':'copy proxy metadata log','returncode':1,'stdout':'','stderr':repr(e)})
 # Repeat exact licence-secret scan inline without exposing values.
 steps.append(run([sys.executable,'re-bench/tools/scan_secret_redaction.py']))
 out={'steps':steps,'finished':time.time()}
 (AI/'post_completion_processing.json').write_text(json.dumps(out,indent=2))
 print(json.dumps({'post_completion':'complete','steps':len(steps)}),flush=True)
if __name__=='__main__':sys.exit(main() or 0)
