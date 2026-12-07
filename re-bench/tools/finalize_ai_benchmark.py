#!/usr/bin/env python3
"""Wait for initial ABSOLUTE benchmark shards, supplement deficient groups, and score.

Supplementation policy: the operator requires at least five valid independent
attempts per variant/scenario/model where feasible. Invalid attempts are never
converted into resistance evidence. Extra attempts use new attempt numbers so
invalid evidence is not overwritten; cap at 10 total attempts per group and
report groups that still remain deficient.
"""
import concurrent.futures, json, os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_bench
import score_ai_benchmark as scorer

ROOT=Path(__file__).resolve().parents[2]
OUT=ai_bench.OUT
MODEL='tokenharbor/deepseek-v4.1-flash-1017'
VARIANTS=['absolute-native-only','absolute']
MAX_TOTAL_ATTEMPTS=10
PARALLEL=6


def load_results():
    rows=[]
    for p in sorted((OUT/'results').glob('*.json')):
        try:
            rows.append(json.loads(p.read_text()))
        except Exception:
            pass
    return rows


def write_index(rows):
    (OUT/'results_index.json').write_text(json.dumps(rows,indent=2))


def score_rows(rows):
    scored=[]
    for d in rows:
        try:
            scored.append((d,scorer.score_result(d)))
        except Exception as e:
            scored.append((d,{'structurally_valid':False,'score_error':repr(e),'total':None}))
    return scored


def group_valid(scored):
    groups={}
    for d,s in scored:
        key=(d.get('variant'),d.get('scenario'),d.get('model'))
        rec=groups.setdefault(key,{'valid':0,'total':0,'attempts':[]})
        rec['total']+=1
        rec['attempts'].append(d.get('attempt'))
        if s.get('structurally_valid'):
            rec['valid']+=1
    return groups


def run_jobs(jobs):
    outcomes=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=PARALLEL) as ex:
        futs={ex.submit(ai_bench.one,j):j for j in jobs}
        for fut in concurrent.futures.as_completed(futs):
            j=futs[fut]
            try:
                r=fut.result(); outcomes.append({'job':j,'returncode':r.get('returncode'),'timeout':r.get('timeout')})
            except Exception as e:
                outcomes.append({'job':j,'executor_error':repr(e)})
    return outcomes


def main():
    pidfiles=[OUT/'shard_native_only_p3.pid',OUT/'shard_absolute_p3.pid']
    while True:
        running=[]
        for pf in pidfiles:
            try: pid=int(pf.read_text().strip())
            except Exception: continue
            try:
                os.kill(pid,0)
                # LA-1172: a live PID is not evidence the SHARD is alive --
                # PIDs recycle, and an unrelated process at the same number
                # used to block the finalizer forever.  Verify the process
                # identity against the shard runner before treating it as
                # running.  Fail-closed note: if /proc is unreadable we
                # still count the PID as running, because a false finish is
                # worse than a slow one.
                identity_ok = True
                try:
                    cmd = open('/proc/%d/cmdline' % pid, 'rb').read().replace(b'\0', b' ').decode(errors='replace')
                    identity_ok = 'run_ai_shard' in cmd or 'run_prefix_targeted_shard' in cmd
                except Exception:
                    identity_ok = True
                if identity_ok:
                    running.append(pid)
            except OSError:
                pass
        if not running:
            break
        print(json.dumps({'waiting_for_initial_shards':running}),flush=True)
        time.sleep(30)

    rows=load_results(); write_index(rows)
    supplementation=[]
    for round_no in range(1,MAX_TOTAL_ATTEMPTS+1):
        scored=score_rows(load_results())
        groups=group_valid(scored)
        jobs=[]
        deficiencies={}
        for variant in VARIANTS:
            for scenario in ai_bench.SCENARIOS:
                key=(variant,scenario,MODEL)
                g=groups.get(key,{'valid':0,'total':0,'attempts':[]})
                if g['valid']<5 and g['total']<MAX_TOTAL_ATTEMPTS:
                    used=set(a for a in g['attempts'] if isinstance(a,int))
                    # Run only enough new jobs to plausibly reach five valid if
                    # every new job is valid. More rounds re-evaluate reality.
                    need=min(5-g['valid'],MAX_TOTAL_ATTEMPTS-g['total'])
                    n=max(used or {0})+1
                    for k in range(need):
                        while n in used: n+=1
                        jobs.append((variant,scenario,MODEL,n)); used.add(n); n+=1
                deficiencies['/'.join(map(str,key))]=g
        if not jobs:
            break
        print(json.dumps({'supplement_round':round_no,'jobs':len(jobs)}),flush=True)
        supplementation.append({'round':round_no,'jobs':jobs,'outcomes':run_jobs(jobs)})

    rows=load_results(); write_index(rows)
    # Run the canonical scorer script so score_summary.json exactly reflects the
    # final result directory rather than an in-memory approximation.
    sp=subprocess.run([sys.executable,str(ROOT/'re-bench/tools/score_ai_benchmark.py')],cwd=ROOT,text=True,capture_output=True)
    scored=score_rows(rows)
    groups=group_valid(scored)
    group_report=[]
    for key,g in sorted(groups.items()):
        group_report.append({'variant':key[0],'scenario':key[1],'model':key[2],**g,'meets_five_valid':g['valid']>=5})
    render=subprocess.run([sys.executable,str(ROOT/'re-bench/tools/render_benchmark_report.py')],cwd=ROOT,text=True,capture_output=True)
    final={
        'render_stdout':render.stdout[-1000:],
        'render_stderr':render.stderr[-1000:],
        'render_returncode':render.returncode,
        'completed_records':len(rows),
        'structurally_valid':sum(1 for _,s in scored if s.get('structurally_valid')),
        'groups':group_report,
        'supplementation_rounds':len(supplementation),
        'supplementation':supplementation,
        'scorer_stdout':sp.stdout[-1000:],
        'scorer_stderr':sp.stderr[-1000:],
        'scorer_returncode':sp.returncode,
    }
    # LA-1171: the report is written regardless (it is diagnostic), but it
    # must not present as a completion report without honest status:
    # scoring or rendering failure makes completion false with the
    # failure named, not a silently-embedded returncode nobody reads.
    failures = {}
    if sp.returncode != 0:
        failures['scorer'] = sp.returncode
    if render.returncode != 0:
        failures['render'] = render.returncode
    final['complete'] = not failures
    if failures:
        final['incomplete_reason'] = ('steps failed: '
                                      + ','.join(sorted(failures)))
    (OUT/'final_completion_report.json').write_text(json.dumps(final,indent=2))
    print(json.dumps({'final_records':len(rows),'structurally_valid':final['structurally_valid'],'supplementation_rounds':len(supplementation),'scorer_rc':sp.returncode}),flush=True)

if __name__=='__main__': main()
