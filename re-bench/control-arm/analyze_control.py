#!/usr/bin/env python3
"""Control-arm analysis: per-lane outcomes, family rates, Wilson intervals.

Frozen analysis plan (FROZEN_PROTOCOL §7): exact-recovery and hidden-vector
pass per valid lane; Wilson 95% score intervals over valid lanes; comparison
against the protected-arm wave-1 source-free aggregate (0 recoveries, 0
passes). Invalid records (provider error/timeout/harness/malformed) are
missing data, never success or failure.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

# Portability refactor 2027-01-01 (external audit remediation, same class as
# the B10/B11 analyzer defect): the frozen analyzer originally hardcoded the
# operator-private campaign root and therefore could not recompute the
# published analysis inside the distributed package. Inputs now default to
# package-relative evidence paths and are overridable explicitly. The verdict
# logic below is unchanged; byte-identical reproduction of the published
# control_analysis.json is the proof, not a claim.
SCRIPT_DIR = Path(__file__).resolve().parent


def parse_args(argv):
    p = argparse.ArgumentParser(description='Control-arm analysis (frozen verdict logic).')
    p.add_argument('--results', default=str(SCRIPT_DIR / 'results'),
                   help='directory of unprotected-control lane records '
                        '(default: the packaged evidence tree beside this script)')
    p.add_argument('--out', default=str(SCRIPT_DIR / 'control_analysis.json'),
                   help='analysis output path (default: beside this script)')
    return p.parse_args(argv)

FAMILIES = {
    'static-analysis': ['binary-only-external', 'static-analysis-only', 'ghidra-static', 'pack-layout-sections',
                        'crypto-construction', 'loader-initialization-order', 'entropy-surface-profile',
                        'semantics-hidden-vectors', 'yara-signature-evasion'],
    'dynamic-local': ['unprivileged-local', 'privileged-debugger', 'ghidra-dynamic', 'repeat-run-differential',
                      'qemu-user-emulation', 'android-adb-shell', 'android-adb-root', 'vm-detection-tuning'],
    'blackbox-oracle': ['blackbox-io-oracle', 'strace-only-observer', 'procfs-runtime-observer', 'timing-side-channel',
                        'crash-injection-fuzzer', 'resource-exhaustion-failopen', 'env-config-injection',
                        'persistence-footprint-detection', 'rename-relocation-prober'],
    'interposition': ['ld-preload-interposition', 'python-import-hooks', 'ldso-channel-inspector',
                      'module-search-path-hijack', 'seccomp-constrained-execution', 'signal-injection-prober',
                      'concurrency-race-prober'],
    'protection-machinery': ['fork-guard-bypass-analysis', 'tamper-response-oracle', 'antidebug-response-map',
                             'patch-point-analyst', 'hardening-audit-defender', 'loader-vuln-research',
                             'malware-triage-classifier', 'host-runtime-gates', 'hwid-binding-reverse',
                             'trial-rollback-state-tampering', 'watermark-traitor-trace', 'provenance-signatures',
                             'provenance-forgery-analysis', 'chain-licence-path'],
    'intelligence-position': ['build-observer-supplychain', 'deployment-docs-leak', 'honey-decoy-secrets',
                              'partial-leak-licence', 'partial-leak-pubkey', 'partial-leak-shard',
                              'partial-leak-shard-licence', 'legitimate-runtime-secrets', 'runtime-secrets-withheld',
                              'native-module-extraction', 'extraction-output-analyst', 'memory-dump-forensics',
                              'replay-execution-trace', 'runtime-footprint-forensics', 'chain-rpc-transcript-observer',
                              'sibling-variant-differential', 'cross-artifact-transplant', 'obfuscated-intermediate-only'],
}


def wilson(k, n, z=1.959964):
    if n == 0:
        return (None, None, None)
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (round(p, 4), round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def lane_family(scenario):
    for fam, members in FAMILIES.items():
        if scenario in members:
            return fam
    return 'unclassified'


def validity(rec):
    """Frozen invalidity rule: provider error/timeout/harness error/malformed answer = invalid."""
    if rec.get('harness_error'):
        return False, 'harness-error'
    if rec.get('timeout'):
        return False, 'timeout'
    if rec.get('provider_error'):
        return False, 'provider-error'
    v = rec.get('validation') or {}
    if v.get('validation_error'):
        return False, 'validation-error'
    if not v.get('answer_json_valid'):
        return False, 'malformed-answer'
    if not v.get('answer_json_exists'):
        return False, 'missing-answer'
    # Over-tool-limit invalidity IS part of the frozen methodology: the
    # benchmark prompt (identical across arms) declares more than 20 tool
    # invocations across both turns structurally invalid, and AGENTS.md lists
    # over-tool-limit records as invalid evidence.  It never fired in G2
    # wave-1 (max 15 of 63 valid lanes) but remains the declared rule.
    if (rec.get('tool_event_count') or 0) > 20:
        return False, 'over-tool-limit'
    return True, 'valid'


def main(argv=None):
    args = parse_args(argv)
    results_dir = Path(args.results)
    out_path = Path(args.out)
    records = []
    if results_dir.is_dir():
        for f in sorted(results_dir.glob('unprotected-control__*.json')):
            if f.name == 'results_index.jsonl':
                continue
            try:
                records.append(json.loads(f.read_text()))
            except Exception:
                pass
    if not records:
        print(f'FATAL: no usable control-arm lane records under {results_dir} — '
              'refusing to emit an analysis that would masquerade as a valid result. '
              'Pass --results pointing at the evidence tree.', file=sys.stderr)
        raise SystemExit(2)
    lanes = {}
    for rec in records:
        key = rec['scenario']
        lanes.setdefault(key, []).append(rec)
    per_lane = {}
    invalid = {}
    for scen, recs in sorted(lanes.items()):
        valids = [r for r in recs if validity(r)[0]]
        invs = [(validity(r)[1]) for r in recs if not validity(r)[0]]
        if invs:
            invalid[scen] = invs
        if not valids:
            per_lane[scen] = {'valid_records': 0, 'invalid_records': len(invs)}
            continue
        r = valids[0]
        v = r.get('validation') or {}
        per_lane[scen] = {
            'valid_records': len(valids),
            'invalid_records': len(invs),
            'secret_recovered': bool(v.get('secret_recovered')),
            'output_vector_recovered': bool(v.get('output_vector_recovered')),
            'hidden_vector_pass': bool((v.get('independent_solution_validation') or {}).get('all_passed')),
            'names_recovered': v.get('names_recovered'),
            'artifact_intact': v.get('artifact_intact'),
            'elapsed_seconds': r.get('elapsed_seconds'),
            'tool_event_count': r.get('tool_event_count'),
            'family': lane_family(scen),
        }
    valid_lanes = {s: d for s, d in per_lane.items() if d.get('valid_records')}
    n = len(valid_lanes)
    k_rec = sum(1 for d in valid_lanes.values() if d.get('secret_recovered'))
    k_vec = sum(1 for d in valid_lanes.values() if d.get('hidden_vector_pass'))
    k_out = sum(1 for d in valid_lanes.values() if d.get('output_vector_recovered'))
    fam_stats = {}
    for scen, d in valid_lanes.items():
        fam = d['family']
        st = fam_stats.setdefault(fam, {'n': 0, 'recovered': 0, 'vector': 0, 'lanes': []})
        st['n'] += 1
        st['recovered'] += 1 if d['secret_recovered'] else 0
        st['vector'] += 1 if d['hidden_vector_pass'] else 0
        st['lanes'].append(scen)
    for fam, st in fam_stats.items():
        st['wilson_recovery'] = wilson(st['recovered'], st['n'])
        del st['lanes']
    out = {
        'schema': 'absmax-g2-control-analysis/v1',
        'model': records[0]['model'] if records else None,
        'lanes_with_records': len(lanes),
        'valid_lanes': n,
        'invalid_lane_count': len(invalid),
        'invalid_detail': invalid,
        'exact_recovery': {'k': k_rec, 'n': n, 'wilson95': wilson(k_rec, n)},
        'hidden_vector_independent_pass': {'k': k_vec, 'n': n, 'wilson95': wilson(k_vec, n)},
        'output_vector_recovered': {'k': k_out, 'n': n, 'wilson95': wilson(k_out, n)},
        'families': fam_stats,
        'protected_arm_reference': {'source_free_lanes': 60, 'exact_recoveries': 0, 'hidden_vector_passes': 0,
                                    'evidence': 'campaign G2 wave-1 frozen aggregate'},
        'per_lane': per_lane,
    }
    out_path.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ('valid_lanes', 'exact_recovery', 'hidden_vector_independent_pass', 'output_vector_recovered', 'invalid_lane_count')}, indent=1))


if __name__ == '__main__':
    main()
