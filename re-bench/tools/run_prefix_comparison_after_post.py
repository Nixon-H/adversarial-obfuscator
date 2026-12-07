#!/usr/bin/env python3
"""Wait for the authoritative post-fix matrix, then run the targeted pre-fix comparison.

The comparison is intentionally deferred so it cannot compete with or contaminate the
authoritative lane. It uses separate result, workspace, and OpenCode-state roots.
"""
import json, os, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
AI=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark'
PRE=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark_prefix_xor_comparison'
LOG=AI/'orchestrator/prefix_comparison.log'
STATE=AI/'orchestrator/prefix_comparison_state.json'


def log(obj):
    LOG.parent.mkdir(parents=True,exist_ok=True)
    with LOG.open('a') as f:f.write(json.dumps(obj)+'\n')


def run(cmd,env=None):
    p=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True,env=env)
    return {'cmd':cmd,'returncode':p.returncode,'stdout':p.stdout[-2000:],'stderr':p.stderr[-2000:]}


def failed_comparison_steps(steps):
    """Return machine-readable child failures for the comparison pipeline."""
    failed=[]
    for st in steps:
        rc=st.get('runner_returncode',st.get('returncode',0))
        if rc:
            failed.append({'step':st.get('variant',st.get('cmd','?')[:60]),
                           'returncode':rc})
    return failed


def main():
    while not (AI/'final_completion_report.json').exists():
        time.sleep(30)
    log({'postfix_complete':True,'ts':time.time()})
    env=dict(os.environ)
    env['ABSMAX_BENCHMARK_SUFFIX']='_prefix_xor_comparison'
    env['ABSMAX_ARTIFACT_SUBDIR']='pre_fix'
    env['ABSMAX_LIVE_WORKSPACE_ROOT']='/home/nixon/absmax-ai-workspaces-prefix-xor-comparison'
    env['ABSMAX_OPENCODE_STATE_ROOT']='/home/nixon/absmax-opencode-state-prefix-xor-comparison'
    PRE.mkdir(parents=True,exist_ok=True)
    # Record artifact identity and scope before launching. This is a targeted
    # affected-scenario comparison, not a second full matrix.
    import hashlib
    artifacts={}
    for v in ('absolute-native-only','absolute'):
        ap=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds'/v/'cipher/pre_fix/artifact.py'
        artifacts[v]={'path':str(ap.relative_to(ROOT)),'sha256':hashlib.sha256(ap.read_bytes()).hexdigest(),'size':ap.stat().st_size}
    (PRE/'run_manifest.json').write_text(json.dumps({'purpose':'targeted pre-fix versus post-fix comparison for confirmed repeating-XOR native-blob weakness','scenarios':['native-module-extraction','crypto-construction'],'attempts_per_variant_scenario':5,'model':'tokenharbor/deepseek-v4.1-flash-1017','artifacts':artifacts,'starts_after':str((AI/'final_completion_report.json').relative_to(ROOT))},indent=2))
    steps=[]
    procs=[]
    for variant in ('absolute-native-only','absolute'):
        lf=open(PRE/f'runner_{variant}.log','w')
        p=subprocess.Popen([sys.executable,'re-bench/tools/run_prefix_targeted_shard.py',variant],cwd=ROOT,stdout=lf,stderr=subprocess.STDOUT,env=env)
        procs.append((variant,p,lf))
    for variant,p,lf in procs:
        rc=p.wait();lf.close();steps.append({'variant':variant,'runner_returncode':rc})
    steps.append(run([sys.executable,'re-bench/tools/score_ai_benchmark.py'],env=env))
    steps.append(run([sys.executable,'re-bench/tools/analyze_benchmark_precision.py'],env=env))
    steps.append(run([sys.executable,'re-bench/tools/compare_prefix_postfix_crypto.py']))
    # LA-1149: completion used to be unconditional -- runner, scorer and
    # comparison return codes were recorded but never checked, so a failed
    # comparison read as valid finished evidence.
    failed = failed_comparison_steps(steps)
    complete = not failed
    state={'finished':time.time(),'steps':steps,'complete':complete,
           'failed_steps':failed}
    STATE.write_text(json.dumps(state,indent=2))
    log({'prefix_comparison_complete':complete,'ts':time.time(),'steps':steps,
         'failed_steps':failed})
    # LA-1149: stdout and exit status are part of orchestration evidence too.
    # A failed runner/scorer/comparison is not a completed comparison merely
    # because the state JSON happens to carry nested return codes.
    print(json.dumps({'prefix_comparison_complete':complete,'steps':len(steps),
                      'failed_steps':failed}),flush=True)
    return 0 if complete else 2
if __name__=='__main__':
    raise SystemExit(main())
