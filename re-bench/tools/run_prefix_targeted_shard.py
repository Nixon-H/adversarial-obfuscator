#!/usr/bin/env python3
"""Run the targeted pre-fix comparison shard for the crypto/extraction weakness.

This script is intentionally separate from the authoritative post-fix matrix. It
requires these environment variables to be set before startup:
  ABSMAX_BENCHMARK_SUFFIX=_prefix_xor_comparison
  ABSMAX_ARTIFACT_SUBDIR=pre_fix
"""
import concurrent.futures, json, os, sys
from pathlib import Path
if os.environ.get('ABSMAX_BENCHMARK_SUFFIX') != '_prefix_xor_comparison':
    raise SystemExit('set ABSMAX_BENCHMARK_SUFFIX=_prefix_xor_comparison')
if os.environ.get('ABSMAX_ARTIFACT_SUBDIR') != 'pre_fix':
    raise SystemExit('set ABSMAX_ARTIFACT_SUBDIR=pre_fix')
os.environ.setdefault('ABSMAX_LIVE_WORKSPACE_ROOT','/home/nixon/absmax-ai-workspaces-prefix-xor-comparison')
os.environ.setdefault('ABSMAX_OPENCODE_STATE_ROOT','/home/nixon/absmax-opencode-state-prefix-xor-comparison')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_bench

SCENARIOS=['native-module-extraction','crypto-construction']
MODEL='tokenharbor/deepseek-v4.1-flash-1017'

def job_name(j):
    v,s,m,a=j
    return f"{v}__{s}__{m.replace('/','_').replace(':','_')}__a{a}.json"

def main():
    variant=sys.argv[1]
    if variant not in {'absolute-native-only','absolute'}:
        raise SystemExit('unknown variant')
    jobs=[]
    for scenario in SCENARIOS:
        for attempt in range(1,6):
            j=(variant,scenario,MODEL,attempt)
            if not (ai_bench.OUT/'results'/job_name(j)).exists():
                jobs.append(j)
    log=ai_bench.OUT/f'shard_{variant}.log'
    done=0
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex, log.open('w') as lf:
        futs={ex.submit(ai_bench.one,j):j for j in jobs}
        for fut in concurrent.futures.as_completed(futs):
            j=futs[fut]
            try:
                r=fut.result(); msg={'job':j,'returncode':r.get('returncode'),'timeout':r.get('timeout')}
            except Exception as e:
                msg={'job':j,'executor_error':repr(e)}
            done+=1
            lf.write(json.dumps({'done':done,'planned':len(jobs),**msg})+'\n'); lf.flush()
    print(json.dumps({'variant':variant,'planned':len(jobs),'done':done,'scenarios':SCENARIOS,'artifact_subdir':'pre_fix'}))
if __name__=='__main__': main()
