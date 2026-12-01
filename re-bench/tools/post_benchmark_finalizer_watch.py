#!/usr/bin/env python3
"""Post-process benchmark completion: redaction verification and final summary."""
import json, shutil, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
AI=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark'
RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'

def run(args):
 p=subprocess.run(args,cwd=ROOT,text=True,capture_output=True)
 return {'cmd':args,'returncode':p.returncode,'stdout':p.stdout[-2000:],'stderr':p.stderr[-2000:]}

def main():
 report=AI/'final_completion_report.json'
 while not report.exists():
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
if __name__=='__main__':main()
