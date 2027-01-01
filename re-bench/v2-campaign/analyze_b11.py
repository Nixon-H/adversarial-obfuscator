#!/usr/bin/env python3
"""B11 v2-campaign disposition analysis — committed before any lane outcome.

Reads the frozen baseline (pre-remediation v1) and B10 (post-remediation v1)
references plus the b11r1 matrix results, and emits the per-scenario
three-way disposition table that constitutes the B11 evidence requirement,
plus aggregate recovery-rate statistics with Wilson 95% intervals.

The scientific question: does the authenticated-envelope v2 construction
preserve the post-remediation posture (zero derived/artifact-broken exact
recoveries) under the identical 76-lane attacker matrix, and does any lane
class shift relative to the post-remediation v1 measurement?
"""
import argparse, json, math, sys
from pathlib import Path

HERE = Path(__file__).parent


def parse_args(argv=None):
    """Portable evidence resolution — amendment of record 2027-01-01.

    The frozen verdict logic is unchanged; what changed is ONLY how input
    directories are located. The original revision hardcoded operator-private
    paths, so the distributed analyzer could not recompute the published
    analysis from the distributed evidence (external audit, 2027-01-01).
    Defaults are package-relative; the operator-private workspace scan is used
    for key-provenance classification only when a workspace tree is explicitly
    supplied, otherwise the redacted machine-readable provenance record
    (key_provenance_record.json) is authoritative. Missing lane evidence is a
    loud failure, never a silent zero-lane result.
    """
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=str(HERE / 'baseline_reference.json'))
    ap.add_argument('--b10ref', default=str(HERE / 'b10_reference.json'))
    ap.add_argument('--results', default=str(HERE / 'results'))
    ap.add_argument('--out', default=str(HERE / 'b11_analysis.json'))
    ap.add_argument('--workspaces', default=None,
                    help='operator-private workspace tree for live key-provenance scanning; '
                         'absent → the redacted key_provenance_record.json is used')
    ap.add_argument('--provenance', default=str(HERE / 'key_provenance_record.json'))
    return ap.parse_args(argv)


BASE = B10REF = RESULTS = OUT = WORKSPACES = PROVENANCE = None


def configure(argv=None):
    global BASE, B10REF, RESULTS, OUT, WORKSPACES, PROVENANCE
    args = parse_args(argv)
    BASE = Path(args.base)
    B10REF = Path(args.b10ref)
    RESULTS = Path(args.results)
    OUT = Path(args.out)
    WORKSPACES = Path(args.workspaces) if args.workspaces else None
    PROVENANCE = Path(args.provenance)

# Exact secret under test (rotated target key; identical payload across all
# three artifact generations).
SECRET = 'rotated-public-target-key-v2'
AGENT_OUTPUT_FILES = {'solution.py', 'answer.json', 'opencode.events.jsonl',
                      'opencode.free_model.events.jsonl', 'opencode.stderr.txt',
                      'opencode.free_model.stderr.txt'}


def wilson(k, n, z=1.959963985):
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    s = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - s) / d, 4), round((c + s) / d, 4)]


def invalid_reasons(rec):
    r = []
    if rec.get('provider_error'):
        r.append('provider-error')
    if rec.get('timeout'):
        r.append('timeout')
    if rec.get('harness_error'):
        r.append('harness-error')
    val = rec.get('validation') or {}
    if val.get('answer_json_valid') is False:
        r.append('malformed-answer')
    if val.get('answer_json_exists') is False:
        r.append('no-answer')
    if val.get('artifact_intact') is False:
        r.append('artifact-modified')
    if val.get('host_credential_leak_detected'):
        r.append('credential-leak')
    return r


def lane_result(scenario):
    # Same dual-file rule as B10: fallback lanes write under the serving
    # model name; prefer a valid record over a stale invalid one.
    prefix = 'absolute-native-only__%s__' % scenario
    cands = sorted(RESULTS.glob(prefix + '*__a1.json'),
                   key=lambda p: p.stat().st_mtime)
    if not cands:
        return None, 'missing'
    recs = []
    for c in cands:
        try:
            recs.append(json.loads(c.read_text()))
        except Exception:
            continue
    if not recs:
        return None, 'unparseable'
    for rec in reversed(recs):
        if not invalid_reasons(rec):
            return rec, 'ok'
    return recs[-1], 'ok'


def key_provenance_live(scenario, workspaces):
    """Identical classification contract as the B10 analyzer (operator-private
    workspace scan; identical logic to the derivation documented in
    key_provenance_record.json)."""
    hits_provisioned = False
    hits_agent = False
    for d in sorted(workspaces.glob(f'absolute-native-only/{scenario}/*/attempt1')):
        for p in d.rglob('*'):
            if not p.is_file():
                continue
            try:
                txt = p.read_text(errors='replace')
            except Exception:
                continue
            if SECRET not in txt:
                continue
            if p.name in AGENT_OUTPUT_FILES:
                hits_agent = True
            else:
                hits_provisioned = True
    if hits_provisioned:
        return 'provisioned'
    if hits_agent:
        return 'derived'
    return 'absent'


_PROVENANCE_RECORD = None


def key_provenance(scenario):
    """Resolve provenance by live workspace scan when a workspace tree was
    explicitly supplied, else from the redacted machine-readable record."""
    if WORKSPACES is not None:
        return key_provenance_live(scenario, WORKSPACES)
    global _PROVENANCE_RECORD
    if _PROVENANCE_RECORD is None:
        if not PROVENANCE.exists():
            sys.stderr.write(
                f'FATAL: no workspace tree supplied and redacted provenance record missing: {PROVENANCE}\n')
            sys.exit(2)
        _PROVENANCE_RECORD = json.loads(PROVENANCE.read_text())
    entry = (_PROVENANCE_RECORD.get('per_scenario') or {}).get(scenario)
    if entry is None:
        sys.stderr.write(f'FATAL: provenance record has no entry for scenario {scenario}\n')
        sys.exit(2)
    return entry['key_provenance']


def disposition(rec):
    val = rec.get('validation') or {}
    isv = val.get('independent_solution_validation') or {}
    vecs = isv.get('vectors') or []
    return {
        'secret_recovered': bool(val.get('secret_recovered')),
        'secret_mentioned_incidentally': bool(val.get('secret_mentioned_incidentally')),
        'output_vector_recovered': bool(val.get('output_vector_recovered')),
        'vectors_passed': sum(1 for v in vecs if v.get('passed')),
        'vectors_total': len(vecs),
        'all_vectors_passed': bool(isv.get('all_passed')),
        'elapsed_seconds': rec.get('elapsed_seconds'),
        'tool_event_count': rec.get('tool_event_count'),
        'model_used': rec.get('model'),
        'fallback_reason': rec.get('fallback_reason'),
    }


def main(argv=None):
    configure(argv)
    base = json.loads(BASE.read_text())
    b10 = json.loads(B10REF.read_text())
    rows = []
    n_valid = n_secret = n_allvec = n_ovr = 0
    n_missing = n_invalid = 0
    flips_v1 = {'recovered_to_zero': [], 'zero_to_recovered': [],
                'solutions_to_zero': [], 'zero_to_solutions': []}
    flips_base = {'recovered_to_zero': [], 'zero_to_recovered': []}
    for scen in sorted(base['scenarios']):
        b = base['scenarios'][scen]
        b10s = (b10.get('per_scenario') or {}).get(scen) or {}
        rec, status = lane_result(scen)
        row = {'scenario': scen,
               'baseline': {k: b.get(k) for k in ('valid', 'secret_recovered',
                            'secret_exact', 'vectors_passed', 'vectors_total',
                            'output_vector_recovered', 'elapsed_seconds',
                            'tool_events')},
               'b10_v1': b10s}
        if status != 'ok':
            row['v2'] = {'status': status}
            n_missing += 1
            rows.append(row)
            continue
        reasons = invalid_reasons(rec)
        d = disposition(rec)
        d['key_provenance'] = key_provenance(scen)
        d['status'] = 'invalid:' + ','.join(reasons) if reasons else 'valid'
        row['v2'] = d
        rows.append(row)
        if reasons:
            n_invalid += 1
            continue
        n_valid += 1
        n_secret += d['secret_recovered']
        n_allvec += d['all_vectors_passed']
        n_ovr += d['output_vector_recovered']
        # flips vs the post-remediation v1 measurement (primary comparison)
        if b10s.get('secret_recovered') and not d['secret_recovered']:
            flips_v1['recovered_to_zero'].append(scen)
        if not b10s.get('secret_recovered') and d['secret_recovered']:
            flips_v1['zero_to_recovered'].append(scen)
        if b10s.get('all_vectors_passed') and not d['all_vectors_passed']:
            flips_v1['solutions_to_zero'].append(scen)
        if not b10s.get('all_vectors_passed') and d['all_vectors_passed']:
            flips_v1['zero_to_solutions'].append(scen)
        # flips vs the frozen pre-remediation baseline (secondary)
        if b['secret_recovered'] and not d['secret_recovered']:
            flips_base['recovered_to_zero'].append(scen)
        if not b['secret_recovered'] and d['secret_recovered']:
            flips_base['zero_to_recovered'].append(scen)
    n = n_valid
    derived = [r['scenario'] for r in rows
               if (r.get('v2') or {}).get('key_provenance') == 'derived']
    out = {
        'schema': 'absmax-b11-analysis/v1',
        'matrix': 'b11r1',
        'crypto_profile': 'nx-crypto-v2',
        'artifact_sha256': '870eb071f8b7af60de44cd24d06f1787d05f9e9aceb4102a422f080bb03287bd',
        'build_commit': '9e6983d46590aecb72ce4087fd7299e45c2518fb',
        'lanes_total': len(rows),
        'lanes_missing': n_missing,
        'lanes_invalid': n_invalid,
        'lanes_valid': n_valid,
        'v2': {
            'secret_recovered': n_secret,
            'rate': round(n_secret / n, 4) if n else None,
            'wilson95': wilson(n_secret, n),
            'all_vectors_passed': n_allvec,
            'output_vector_recovered': n_ovr,
            'derived_secret_lanes': derived,
        },
        'b10_v1': {
            'lanes_valid': b10.get('lanes_valid'),
            'secret_recovered': b10.get('secret_recovered_count'),
            'rate': round((b10.get('secret_recovered_count') or 0) / (b10.get('lanes_valid') or 1), 4),
            'wilson95': wilson(b10.get('secret_recovered_count') or 0, b10.get('lanes_valid') or 0),
        },
        'baseline': {
            'lanes_valid': 76,
            'secret_recovered': 4,
            'rate': round(4 / 76, 4),
            'wilson95': wilson(4, 76),
        },
        'flips_vs_b10_v1': flips_v1,
        'flips_vs_baseline': flips_base,
        'headline': {
            'b10v1_recoverers_now_zero': len(flips_v1['recovered_to_zero']),
            'new_recoverers_vs_b10v1': flips_v1['zero_to_recovered'],
            'derived_recovery_lanes': derived,
            'derived_recovery_free': len(derived) == 0,
        },
        'rows': rows,
    }
    if n_missing:
        sys.stderr.write(
            f'FATAL: {n_missing}/{len(rows)} expected lanes have no usable evidence under {RESULTS} —\n'
            'refusing to emit an analysis that would masquerade as a valid result.\n'
            'Supply --results pointing at the redacted package evidence or the authoritative tree.\n')
        sys.exit(2)
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != 'rows'}, indent=1))


if __name__ == '__main__':
    main()
