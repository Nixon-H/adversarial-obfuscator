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
# LA-1141: setdefault let stale inherited roots silently override the
# isolated comparison paths -- runs could contaminate or reuse unrelated
# benchmark state while reporting the intended pre-fix comparison.  The
# isolation is the point of this shard: a mismatched pre-set root is a
# contamination hazard, so it fails closed with the remedy, and only an
# unset or already-correct value proceeds.
_ISOLATED_ROOTS = {
    'ABSMAX_LIVE_WORKSPACE_ROOT': '/home/nixon/absmax-ai-workspaces-prefix-xor-comparison',
    'ABSMAX_OPENCODE_STATE_ROOT': '/home/nixon/absmax-opencode-state-prefix-xor-comparison',
}
for _key, _want in _ISOLATED_ROOTS.items():
    _cur = os.environ.get(_key)
    if _cur and os.path.realpath(_cur) != os.path.realpath(_want):
        raise SystemExit(
            '%s is already set to %r; this comparison shard requires the '
            'isolated root %r. Unset it (or use the authoritative matrix '
            'runner) -- reusing unrelated benchmark state would invalidate '
            'the comparison.' % (_key, _cur, _want))
    os.environ[_key] = _want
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
            # completion must scan every serving-model filename for the
            # cell, not just the requested-model one: failover lanes write
            # records under the serving model's name, so the naive lookup
            # re-runs completed lanes every pass and burns provider quota.
            if ai_bench.find_valid_record_for_cell(*j) is None:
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
