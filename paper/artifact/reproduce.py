#!/usr/bin/env python3
"""Verify the committed G2 artifact bundle integrity and aggregate consistency.

This is an integrity/consistency verifier, NOT an experiment reproducer: raw
provider workspaces/logs remain operator-local and no model is invoked here.
Separately implemented internal validity/scoring recomputation lives in scoring_verifier.py (not third-party validation), and
the synthetic hidden-vector evaluator demo lives in hidden_vector_evaluator.py.
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE / name).read_text())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(cond, msg):
    if not cond:
        print('FAIL:', msg)
        return False
    print('PASS:', msg)
    return True


def main():
    ok = True
    fa = load('final_aggregate.json')
    df = load('depth_final.json')
    ba = load('before_after.json')
    vm = load('validity_matrix.json')
    wr = load('wave_resource_summary.json')
    s3 = load('stage3_benchmark_summary.json')
    scenarios = load('scenarios.json')
    prompts = load('prompt_manifest.json')
    tindex = load('transcript_index.json')

    s = fa['summary']
    ok &= check(len(fa['lanes']) == 102 and s['total_lane_executions'] == 102,
                '102 primary aggregate lane records')
    ok &= check(s['valid_records'] == 102 and s['harness_valid_records'] == 99
                and s['endpoint_invalid_records'] == 76
                and s['distinct_valid_scenarios'] == 82,
                'aggregate summary counts match validity disclosure')
    ok &= check(len(vm['lanes']) == 102 and vm['summary']['scorable'] == 65
                and vm['summary']['excluded'] == 37,
                'validity matrix: 102 lanes, 65 scorable, 37 excluded (dynamic_required policy)')
    ok &= check(vm['summary']['scorable_source_free_attack_lanes'] == 45
                and vm['summary']['scorable_source_free_attack_exact_secret'] == 0
                and vm['summary']['scorable_source_free_attack_hidden_vector_passes'] == 0,
                'scorable source-free attacks: 45 lanes, 0 exact secrets, 0 vector passes')
    ok &= check(sum(vm['summary']['scorable_depth_distribution'].values()) == 65
                and vm['summary']['scorable_depth_distribution'] == {'3': 50, '4': 2, '5': 13},
                'scorable depth distribution L3=50 L4=2 L5=13')
    ok &= check(sum(df['distribution'].values()) == 102
                and df['distribution'] == {'3': 84, '4': 4, '5': 13, '6': 1},
                'all-record depth distribution L3=84 L4=4 L5=13 L6=1')
    ok &= check(sum(ba['counts'].values()) == 76 and len(ba['rows']) == 76,
                'before/after dispositions cover 76 baseline scenarios')
    ok &= check(wr['primary_lane_count'] == 102
                and sum(r['lanes'] for r in wr['table_rows']) == 102,
                'wave resource summary covers 102 lanes')
    ok &= check(len(s3['lanes']) == 5 and all(l['valid'] for l in s3['lanes']),
                'stage-3 wave: 5/5 valid')
    ok &= check(vm['summary'].get('stage3_wave_scorable') == 5
                and len(vm.get('stage3_wave', [])) == 5,
                'validity matrix stage-3 block: 5 scorable lanes')
    ok &= check(scenarios['scenario_count'] == 82 and len(scenarios['scenarios']) == 82,
                'scenario catalog: 82 descriptions')
    ok &= check(len(prompts['lanes']) == 102 and len(tindex['lanes']) == 102,
                'prompt manifest and transcript index cover 102 lanes')
    ok &= check(len(list((HERE / 'redacted_transcripts').glob('*.json'))) >= 10,
                'redacted transcripts present')
    for extra in ('scenarios.json', 'prompt_manifest.json', 'prompt_templates.json',
                  'answer_schema.json', 'transcript_index.json', 'scoring_rules.md',
                  'build_seed_disclosure.json', 'wave_resource_summary.json',
                  'scenario_metadata.json', 'scenario_adjudication.json',
                  'position_matrix.json', 'endpoint_sensitivity.json',
                  'build_seed_relationship_audit.json',
                  'claim_evidence_matrix.json', 'model_runtime_provenance.json',
                  'scoring_verifier.py', 'hidden_vector_evaluator.py',
                  'synthetic_payload.py', 'synthetic_vectors.json', 'f1_public_poc.py',
                  'capture_residue_summary.json', 'stage3_capture_residue_summary.json',
                  'worker_prototype_summary.json',
                  'tamper_validation_summary.json', 'validator_revalidation_summary.json',
                  'erosion_analysis.json', 'make_erosion_analysis.py',
                  'failuremode_report.md', 'failuremode_results.json',
                  'budget_utilization.json', 'make_budget_utilization.py'):
        ok &= check((HERE / extra).exists(), f'{extra} present')
    sm = load('scenario_metadata.json')
    canonical = json.dumps(sm['scenarios'], sort_keys=True, separators=(',', ':'))
    ok &= check(sm['scenario_count'] == 82
                and hashlib.sha256(canonical.encode()).hexdigest() == sm['metadata_sha256']
                and vm.get('scenario_catalog', {}).get('metadata_sha256') == sm['metadata_sha256'],
                'scenario metadata snapshot and validity-matrix digest match')
    adj = load('scenario_adjudication.json')
    ok &= check(adj['exceptions'] == [] and adj['counts']['scenarios_total'] == 82
                and adj['counts']['static_sufficient_dynamic'] == 17
                and set(adj.get('static_sufficient_reasons', {})) == set(adj['static_sufficient_dynamic_scenarios'])
                and (adj.get('adjudication_protocol') or {}).get('protocol')
                and (adj.get('adjudication_protocol') or {}).get('adjudicator_count') == 1
                and (adj.get('adjudication_protocol') or {}).get('independent_adjudicators') == 0,
                'scenario adjudication record present with no exceptions, 17 reasons and independence protocol')
    sens = load('endpoint_sensitivity.json')
    ok &= check(sens['policies']['A_dynamic_allowed_conservative']['scorable'] == 48
                and sens['policies']['A_dynamic_allowed_conservative']['scorable_source_free_attack_lanes'] == 33
                and sens['policies']['B_dynamic_required_primary']['scorable'] == 65
                and sens['policies']['B_dynamic_required_primary']['scorable_source_free_attack_lanes'] == 45
                and sens['policies']['C_observed_execution_attempt']['scorable'] == 77
                and sens['policies']['C_observed_execution_attempt']['scorable_source_free_attack_lanes'] == 58,
                'endpoint sensitivity policies A/B/C present (48/33, 65/45, 77/58)')
    pm = load('position_matrix.json')
    listed_groups = set(pm['groups'])
    covered = set()
    for group in pm['groups'].values():
        covered.update(group['scenario_ids'])
    ok &= check(pm['scenario_metadata_sha256'] == sm['metadata_sha256']
                and pm['uncovered_scenario_ids'] == []
                and covered == set(sm['scenarios'])
                and len(listed_groups) >= 10,
                'position matrix maps all 82 scenarios to canonical groups')
    ea = load('erosion_analysis.json')
    zf = ea['zero_knowledge_funnel']
    ok &= check(zf['cohort_size'] == 64 and zf['format_identification'] == 64
                and zf['layers_at_least_10'] == 62 and zf['layers_at_least_14'] == 47
                and zf['algorithm_reconstructed_any'] == 0 and zf['payload_key_recovered'] == 0
                and zf['hidden_vector_pass_any'] == 0,
                'erosion funnel: 64 zk lanes, 64 format, 62/47 layer thresholds, deep zeros')
    ok &= check(zf['scorable_cohort_size'] == 34
                and zf['scorable_algorithm_reconstructed_any'] == 0
                and zf['scorable_payload_key_recovered'] == 0
                and zf['scorable_hidden_vector_pass_any'] == 0,
                'erosion funnel scorable subset: 34 lanes, same three zeros')
    ok &= check(zf['final_level_distribution'] == {'3': 62, '4': 2},
                'erosion cohort final levels L3=62 L4=2')
    lex = ea['recovered_names_zero_knowledge']
    prompts_text = (HERE / 'prompt_templates.json').read_text()
    ok &= check(lex['seal'] == 63 and lex['keystream'] == 63 and lex['main'] == 18
                and 'seal' in prompts_text and 'keystream' in prompts_text
                and 'recovered_names_validity_note' in ea,
                'recovered names: seal/keystream 63/64 but prompt-disclosed (not erosion evidence), main 18/64')
    nl = ea['nonlinear_erosion_all_records']
    ok &= check(nl['algorithm_positive_lanes'] == 13
                and nl['algorithm_positive_with_vector_pass'] == 13
                and nl['full_vector_pass_without_key_recovery'] == 6
                and nl['key_recovered_lanes'] == 8
                and nl['key_recovered_with_vector_pass'] == 7,
                'nonlinear erosion: 13/13 algorithm-positive pass vectors, 6 vector-pass without key, 7/8 key-positive pass vectors')
    rep = ea['replication_zero_knowledge']
    ok &= check(rep['zk_repeated_scenarios'] == 5 and rep['zk_all_waves_equal'] == 5,
                'zero-knowledge replication: 5/5 repeated scenarios wave-stable')
    ok &= check(len(ea['output_vector_observed_without_key_zk']) == 3,
                'three zk lanes observe output vector without key recovery')
    bu = load('budget_utilization.json')
    ok &= check(bu['depth_lanes_matched'] == 102
                and bu['all_lanes']['step_distribution'] == {'10': 102}
                and bu['zero_knowledge_cohort']['lanes'] == 64
                and bu['zero_knowledge_cohort']['lanes_at_timebox'] == 0
                and bu['zero_knowledge_cohort']['timeout_flagged'] == 0
                and bu['zero_knowledge_cohort']['max_elapsed_s'] < 600,
                'budget utilisation: 102/102 lanes at the 10-step cap, no zk lane at the 600 s timebox')
    bsa = load('build_seed_relationship_audit.json')
    missing_hash_ids = sorted(bsa.get('missing_artifact_hash_ids', []))
    ok &= check(bsa['records'] == 12 and bsa['distinct_effective_key_fingerprints'] == 12
                and bsa['seed_value_published'] is False
                and bsa['final_key_reuse_detected'] is False
                and bsa.get('records_with_artifact_sha256') == 10
                and bsa.get('records_without_artifact_sha256') == 2
                and missing_hash_ids == ['baseline/absolute', 'baseline/maximum-packed']
                and bsa.get('all_records_binary_artifact_verified') is False
                and all(r.get('key_derivation_recomputed') is True for r in bsa['builds'])
                and all(r.get('binary_artifact_verified') == bool(r.get('artifact_sha256'))
                        for r in bsa['builds'])
                and bsa.get('artifact_verification_note'),
                'build-seed relationship audit: 12 distinct effective keys; 10 artifact hashes, 2 recomputation-only ids disclosed; no secret/seed published')
    tamper_summary = load('tamper_validation_summary.json')
    t_loc = tamper_summary.get('tested_single_bit_modifications', [{}])[0]
    ok &= check(
        tamper_summary.get('schema') == 'absmax-g2-tamper-validation-summary/v1'
        and tamper_summary.get('artifact_bytes') == 5996537
        and t_loc.get('location_count') == 1
        and t_loc.get('locations', [{}])[0].get('offset') == 2998268
        and t_loc.get('observed') == 'sealed=False rc=137'
        and t_loc.get('verdict') == 'PASS'
        and 'not an exhaustive bit-level sweep' in t_loc.get('scope_note', '')
        and 'outer whole-artifact integrity gate' in tamper_summary.get('nxs1_scope_note', ''),
        'tamper validation summary matches single-location baseline artifact test scope')
    reval = load('validator_revalidation_summary.json')
    ok &= check(
        reval.get('schema') == 'absmax-g2-validator-revalidation-summary/v1'
        and reval.get('canonical_solution_files') == 22
        and reval.get('all_passed') == 15
        and reval.get('failed') == 6
        and reval.get('unparseable_or_crash') == 1
        and reval.get('non_source_granted_non_control_passes') == 0
        and reval.get('all_passing_records_are_source_granted_or_control') is True
        and 'trusted parent process' in reval.get('validator', ''),
        'validator revalidation summary records isolated parent-only oracle rerun counts')
    ce = load('claim_evidence_matrix.json')
    ok &= check(len(ce['claims']) >= 10
                and all(c.get('evidence_paths') and c.get('evidence_class') for c in ce['claims']),
                'claim-evidence JSON matrix covers core claims with evidence classes')
    mp = load('model_runtime_provenance.json')
    ok &= check(mp['immutable_model_snapshot'] is False
                and mp['model_lane'] == 'opencode-go/deepseek-v4.1-flash',
                'model/runtime provenance records non-immutable remote model snapshot')
    sv = load('synthetic_vectors.json')
    ok &= check(sv['vector_count'] >= 10 and len(sv['vectors']) == sv['vector_count']
                and all('expected_hex' in v for v in sv['vectors'])
                and sum(1 for v in sv['vectors'] if v.get('expected_hex')) >= 9,
                'synthetic hidden-vector demo contains >=10 deterministic vectors (incl. empty-length boundary)')
    bs = load('build_seed_disclosure.json')
    ok &= check(bs['seed_value_published'] is False
                and bs['records_with_seed_configured'] == 13
                and bs['distinct_seed_values'] == 1
                and bs['seed_length_chars'] == 8,
                'build seed disclosure: 13 records, one 8-digit value, value withheld')
    cap = load('capture_residue_summary.json')
    cre = cap['operator_reanalysis_2026_12_21']
    ok &= check(cap['frozen_processes'] == 3 and cap['memory_regions_total'] == 300
                and cap['dumped_bytes_total'] == 165670912
                and 'superseded_payload_key_definition_note' in cap['operator_prevalidation_scan']
                and cre['target_application_secret_plaintext_found'] is False
                and cre['output_vector_plaintext_found'] is False
                and cre['native_blob_effective_key_plaintext_found'] is True
                and cre['native_blob_effective_key_member_hits'] == 1
                and cap['kernel_tracing']['ebpf_perf_available'] is False,
                'capture residue summary: three processes/300 regions, effective-key residue recorded, target secret/output absent')
    s3 = load('stage3_capture_residue_summary.json')
    s3r = s3['operator_reanalysis_2026_12_21']
    ok &= check(s3['capture_artifact']['sha256'].startswith('e725d81b')
                and s3['frozen_processes'] == 3 and s3['memory_regions_total'] == 306
                and s3['dumped_bytes_total'] == 168386560
                and s3r['target_application_secret_plaintext_found'] is False
                and s3r['output_vector_plaintext_found'] is False
                and s3r['native_blob_effective_key_plaintext_found'] is True
                and s3r['native_blob_effective_key_member_hits'] == 1,
                'stage3 capture residue summary: three processes/306 regions, effective-key residue recorded, target secret/output absent')
    wp = load('worker_prototype_summary.json')
    ok &= check(wp['operator_impl_has_key'] is True
                and wp['split_client_run']['produced_sealed_vector'] is True
                and wp['client_scan_markers_absent'] is True,
                'worker prototype summary: local-only split validation recorded')
    if (HERE / 'stage3_rebuild_validation.json').exists():
        rv = load('stage3_rebuild_validation.json')
        e2e = rv.get('end_to_end_execution') or {}
        ok &= check(rv['fresh_rebuild']['build_seed_configured'] is False
                    and rv['fresh_rebuild']['pin_bytes_present_in_artifact'] is False
                    and rv['fresh_rebuild']['commitment_present_in_artifact'] is True
                    and e2e.get('returncode') == 0
                    and e2e.get('output_match') is True
                    and e2e.get('artifact_sha256') == rv['fresh_rebuild']['sha256'],
                    'fresh stage-3 rebuild: unseeded, pin absent, commitment present, end-to-end rc=0')

    # No operator paths or obvious unredacted home paths in textual artifacts.
    for p in HERE.rglob('*'):
        if p.is_file() and p.suffix in ('.json', '.md', '.py', '.txt'):
            txt = p.read_text(errors='replace')
            if ('/' + 'home/') in txt or ('/' + 'Users/') in txt:
                ok &= check(False, f'no operator home path in {p.relative_to(HERE)}')
    ok &= check(True, 'no operator home paths in bundle text')

    sums = HERE / 'SHA256SUMS'
    if sums.exists():
        listed = 0
        for line in sums.read_text().splitlines():
            if not line.strip():
                continue
            digest, rel = line.split(None, 1)
            p = HERE / rel.strip()
            if not p.exists() or sha256(p) != digest:
                ok &= check(False, f'SHA256SUMS mismatch for {rel}')
                break
            listed += 1
        else:
            ok &= check(listed > 0, f'SHA256SUMS verified ({listed} files)')
    else:
        ok &= check(False, 'SHA256SUMS exists')

    print('RESULT:', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
