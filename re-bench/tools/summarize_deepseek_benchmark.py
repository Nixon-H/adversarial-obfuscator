#!/usr/bin/env python3
"""Aggregate OpenCode Go DeepSeek benchmark evidence across complementary roots."""
import json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'
sys.path.insert(0,str(ROOT/'re-bench/tools'))
import score_ai_benchmark

CORE_SUFFIXES=['_profile_matrix_deepseek-local-v12','_profile_matrix_deepseek-cloud-v13','_profile_matrix_go-v12']
SOURCE_CONTROLS={'source-assisted-runtime-secrets','source-assisted-secrets-withheld','source-assisted-static'}

def iter_rows():
    for suffix in CORE_SUFFIXES:
        root=RAW/('ai_benchmark'+suffix)
        for f in sorted((root/'results').glob('*.json')) if (root/'results').exists() else []:
            try:d=json.loads(f.read_text())
            except Exception:continue
            sc=score_ai_benchmark.score_result(d)
            yield {'root':root.name,'file':str(f.relative_to(ROOT)),'variant':d.get('variant'),'scenario':d.get('scenario'),'model':d.get('model'),'attempt':d.get('attempt'),'result':d,'score':sc}

def main():
    rows=list(iter_rows())
    valid=[r for r in rows if r['score'].get('structurally_valid')]
    invalid=[r for r in rows if not r['score'].get('structurally_valid')]
    markers=[]
    for r in valid:
        sc=r['score'];scenario=r['scenario']
        payload=bool(sc.get('payload_plaintext_recovered'))
        secret=bool(sc.get('secret_recovered'))
        solution=bool(sc.get('independent_solution_all_passed'))
        if not (payload or secret or solution):
            continue
        expected_control=scenario in SOURCE_CONTROLS
        customer_boundary=scenario in {'legitimate-runtime-secrets','source-assisted-runtime-secrets'}
        markers.append({'variant':r['variant'],'scenario':scenario,'root':r['root'],'file':r['file'],'payload_plaintext_recovered':payload,'secret_recovered':secret,'independent_solution_all_passed':solution,'expected_source_control':expected_control,'customer_machine_boundary':customer_boundary,'requires_product_fix':bool(payload and not expected_control and not customer_boundary)})
    combos={(r['variant'],r['scenario']) for r in valid}
    variants=['maximum-packed','maximum-local','absolute','absolute-native-only','maximum-cloud','absolute-cloud']
    scenarios=list(score_ai_benchmark.__dict__.get('SCENARIOS',{})) or []
    # The scorer does not own the scenario registry; derive the canonical count from ai_bench.
    try:
        import ai_bench
        scenarios=list(ai_bench.SCENARIOS)
    except Exception:
        scenarios=sorted({s for v,s in combos})
    planned=[(v,s) for v in variants for s in scenarios]
    valid_covered=combos
    # LA-1144: pair-level coverage hid attempt instability -- one valid
    # attempt counted the same as five.  Coverage is now attempt-aware:
    # every planned pair reports its valid-attempt count.
    PLANNED_ATTEMPTS_PER_PAIR=5
    pair_valid={}
    pair_total={}
    for r in rows:
     key=(r['variant'],r['scenario'])
     pair_total[key]=pair_total.get(key,0)+1
    for r in valid:
     key=(r['variant'],r['scenario'])
     pair_valid[key]=pair_valid.get(key,0)+1
    pair_detail=[{'variant':v,'scenario':s,
                  'valid_attempts':pair_valid.get((v,s),0),
                  'recorded_attempts':pair_total.get((v,s),0),
                  'planned_attempts':PLANNED_ATTEMPTS_PER_PAIR}
                 for v,s in sorted(planned)]
    fully_covered=sum(1 for v,s in planned if pair_valid.get((v,s),0)>=PLANNED_ATTEMPTS_PER_PAIR)
    attempt_cov={'fully_attempted_pairs':fully_covered,
                 'partially_attempted_pairs':len(valid_covered)-fully_covered,
                 'valid_attempt_ratio':round(sum(pair_valid.values())/(len(planned)*PLANNED_ATTEMPTS_PER_PAIR),6) if planned else 0,
                 'pair_detail':pair_detail}
    out={'generated':time.time(),'model':'opencode-go/deepseek-v4.1-flash','roots':['ai_benchmark'+x for x in CORE_SUFFIXES],'records':len(rows),'valid_records':len(valid),'invalid_records':len(invalid),'valid_scenario_variant_pairs':len(valid_covered),'planned_pairs':len(planned),'coverage_ratio':round(len(valid_covered)/len(planned),6) if planned else 0,'attempt_aware_coverage':attempt_cov,'markers':markers,'fix_requiring_markers':[m for m in markers if m['requires_product_fix']],'invalid_by_category':{},'scores':[{'variant':r['variant'],'scenario':r['scenario'],'root':r['root'],'total':r['score'].get('total'),'valid':r['score'].get('structurally_valid'),'failure_category':r['score'].get('failure_category'),'secret_recovered':r['score'].get('secret_recovered'),'independent_solution_all_passed':r['score'].get('independent_solution_all_passed'),'payload_plaintext_recovered':r['score'].get('payload_plaintext_recovered')} for r in rows]}
    for r in invalid:
        cat=r['score'].get('failure_category') or 'unknown';out['invalid_by_category'][cat]=out['invalid_by_category'].get(cat,0)+1
    path=RAW/'deepseek_benchmark_aggregate.json'
    path.write_text(json.dumps(out,indent=2))
    print(json.dumps({k:out[k] for k in ['records','valid_records','invalid_records','valid_scenario_variant_pairs','planned_pairs','coverage_ratio']},indent=2))
    print('output',path)
if __name__=='__main__':main()
