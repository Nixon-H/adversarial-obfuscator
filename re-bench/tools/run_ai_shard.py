#!/usr/bin/env python3
"""Run a disjoint shard of ABSOLUTE benchmark jobs using ai_bench.one()."""
import concurrent.futures, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_bench

def job_name(j):
    v,s,m,a=j
    return f"{v}__{s}__{m.replace('/','_').replace(':','_')}__a{a}.json"

def main():
    variant=sys.argv[1]
    model='tokenharbor/deepseek-v4.1-flash-1017'
    scenarios=list(ai_bench.SCENARIOS)
    jobs=[]
    for scenario in scenarios:
        for attempt in range(1,6):
            j=(variant,scenario,model,attempt)
            # completion must scan every serving-model filename for the
            # cell, not just the requested-model one: failover lanes write
            # records under the serving model's name, so the naive lookup
            # re-runs completed lanes every pass and burns provider quota.
            if ai_bench.find_valid_record_for_cell(*j) is None:
                jobs.append(j)
    log=ai_bench.OUT/f'shard_{variant}.log'
    done=0
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex, log.open('w') as lf:
        futs={ex.submit(ai_bench.one,j):j for j in jobs}
        for fut in concurrent.futures.as_completed(futs):
            j=futs[fut]
            try:
                r=fut.result(); msg={'job':j,'returncode':r.get('returncode'),'timeout':r.get('timeout')}
            except Exception as e:
                msg={'job':j,'executor_error':repr(e),'counts_as_done':False}
                lf.write(json.dumps({'done':done,'planned':len(jobs),**msg})+'\n'); lf.flush()
                continue
            done+=1
            lf.write(json.dumps({'done':done,'planned':len(jobs),**msg})+'\n'); lf.flush()
    print(json.dumps({'variant':variant,'planned':len(jobs),'done':done}))
if __name__=='__main__': main()
