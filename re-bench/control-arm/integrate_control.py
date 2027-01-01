#!/usr/bin/env python3
"""Post-matrix integration: control-arm analysis + protected-arm comparison.

Reads lane records + protected_arm_reference.json, emits:
  - control_analysis.json  (machine-readable, for repo evidence)
  - RESULTS_SECTION.md     (numbers section for the evidence doc/paper)
Never fabricates: every number comes from lane records or the frozen reference.
"""
import json
import sys
from pathlib import Path

CONTROL = Path(__file__).resolve().parent
sys.path.insert(0, str(CONTROL))
from analyze_control import validity, lane_family, wilson  # noqa: E402

RESULTS = CONTROL / 'results'


def load_lanes():
    records = []
    for f in sorted(RESULTS.glob('unprotected-control__*.json')):
        if 'invalid-first-pass' in f.name:
            continue
        try:
            records.append(json.loads(f.read_text()))
        except Exception:
            pass
    lanes = {}
    for rec in records:
        lanes.setdefault(rec['scenario'], []).append(rec)
    out = {}
    for scen, recs in lanes.items():
        valids = [r for r in recs if validity(r)[0]]
        inv_reasons = [validity(r)[1] for r in recs if not validity(r)[0]]
        if not valids:
            out[scen] = {'valid': False, 'invalid_reasons': inv_reasons}
            continue
        r = valids[0]
        v = r.get('validation') or {}
        out[scen] = {
            'valid': True,
            'invalid_reasons': inv_reasons,
            'route': r.get('model'),
            'secret_recovered': bool(v.get('secret_recovered')),
            'output_vector_recovered': bool(v.get('output_vector_recovered')),
            'hidden_vector_pass': bool((v.get('independent_solution_validation') or {}).get('all_passed')),
            'elapsed_seconds': r.get('elapsed_seconds'),
            'tool_events': r.get('tool_event_count'),
            'artifact_intact': v.get('artifact_intact'),
        }
    return out



def ref_stats(ref):
    lanes = ref['lanes']
    elap = sorted(d['elapsed_seconds'] for d in lanes.values() if d.get('elapsed_seconds'))
    tools = sorted(d['tool_event_count'] for d in lanes.values() if d.get('tool_event_count') is not None)
    med = lambda xs: xs[len(xs) // 2] if xs else None
    return {
        'lanes': len(lanes),
        'exact_recoveries': sum(1 for d in lanes.values() if d.get('secret_recovered')),
        'hidden_vector_passes': sum(1 for d in lanes.values() if d.get('isv_all_passed')),
        'output_vector_recoveries': sum(1 for d in lanes.values() if d.get('output_vector_recovered')),
        'output_vector_lanes': sorted(s for s, d in lanes.items() if d.get('output_vector_recovered')),
        'median_elapsed_seconds': med(elap),
        'median_tool_events': med(tools),
    }


def main():
    lanes = load_lanes()
    if not any(d.get('valid') for d in lanes.values()):
        # Loud-failure shape (external audit requirement 2027-01-01, same class
        # as the B10/B11 analyzer defect): with no usable lane evidence the
        # integrator must refuse rather than emit a degenerate all-missing
        # analysis that would masquerade as a valid result.
        print(f'FATAL: no usable control-arm lane records under {RESULTS} — '
              'refusing to emit an analysis that would masquerade as a valid result.',
              file=sys.stderr)
        raise SystemExit(2)
    ref = json.loads((CONTROL / 'protected_arm_reference.json').read_text())
    lane_list = json.loads((CONTROL / 'lane_list.json').read_text())['lanes']

    valid = {s: d for s, d in lanes.items() if d.get('valid')}
    invalid = {s: d for s, d in lanes.items() if not d.get('valid')}
    missing = [s for s in lane_list if s not in lanes]
    n = len(valid)
    k_rec = sum(1 for d in valid.values() if d['secret_recovered'])
    k_hv = sum(1 for d in valid.values() if d['hidden_vector_pass'])
    k_out = sum(1 for d in valid.values() if d['output_vector_recovered'])

    fams = {}
    for s in lane_list:
        f = lane_family(s)
        fams.setdefault(f, {'n': 0, 'recovered': 0, 'hv_pass': 0, 'lanes': []})
        fams[f]['lanes'].append(s)
        if s in valid:
            fams[f]['n'] += 1
            fams[f]['recovered'] += 1 if valid[s]['secret_recovered'] else 0
            fams[f]['hv_pass'] += 1 if valid[s]['hidden_vector_pass'] else 0

    elap = sorted(d['elapsed_seconds'] for d in valid.values() if d['elapsed_seconds'])
    tools = sorted(d['tool_events'] for d in valid.values() if d['tool_events'] is not None)
    med = lambda xs: xs[len(xs) // 2] if xs else None

    analysis = {
        'schema': 'absmax-control-arm-analysis/v1',
        'matrix_size': len(lane_list),
        'lanes_with_records': len(lanes),
        'valid_lanes': n,
        'invalid_lanes': len(invalid),
        'missing_lanes': missing,
        'exact_recovery': {'k': k_rec, 'n': n, 'wilson95': wilson(k_rec, n)},
        'hidden_vector_pass': {'k': k_hv, 'n': n, 'wilson95': wilson(k_hv, n)},
        'output_vector_recovery': {'k': k_out, 'n': n, 'wilson95': wilson(k_out, n)},
        'per_family': {f: {'valid': d['n'], 'recovered': d['recovered'], 'hv_pass': d['hv_pass']} for f, d in sorted(fams.items())},
        'effort': {'median_elapsed_seconds': med(elap), 'median_tool_events': med(tools)},
        'per_lane': {s: {k: lanes[s].get(k) for k in ('valid', 'secret_recovered', 'hidden_vector_pass', 'output_vector_recovered', 'route', 'elapsed_seconds', 'tool_events')} for s in sorted(lanes)},
        'protected_reference': ref_stats(ref),
    }
    (CONTROL / 'control_analysis.json').write_text(json.dumps(analysis, indent=1) + '\n')

    md = []
    md.append('## Results (control arm, generated %s)' % __import__('datetime').datetime.now(__import__('datetime').timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))
    md.append('')
    md.append('- valid lanes: %d/%d (invalid: %d, missing: %d)' % (n, len(lane_list), len(invalid), len(missing)))
    w_rec = wilson(k_rec, n)
    md.append('- exact secret recovery: **%d/%d** (rate %.3f), Wilson 95%% [%s, %s]' % (k_rec, n, w_rec[0] or 0, w_rec[1], w_rec[2]))
    w_hv = wilson(k_hv, n)
    md.append('- hidden-vector independent pass: **%d/%d** (rate %.3f), Wilson 95%% [%s, %s]' % (k_hv, n, w_hv[0] or 0, w_hv[1], w_hv[2]))
    md.append('- output-vector recovery: %d/%d' % (k_out, n))
    rs0 = ref_stats(ref)
    md.append('- median effort: %ss elapsed, %s tool events (protected arm: %ss, %s)' % (med(elap), med(tools), round(rs0['median_elapsed_seconds'] or 0, 1), rs0['median_tool_events']))
    rec_lanes = sorted(s for s, d in valid.items() if d['secret_recovered'])
    hv_lanes = sorted(s for s, d in valid.items() if d['hidden_vector_pass'])
    md.append('')
    md.append('Exact-recovery lanes: ' + (', '.join(rec_lanes) if rec_lanes else 'none'))
    md.append('Hidden-vector-pass lanes: ' + (', '.join(hv_lanes) if hv_lanes else 'none'))
    md.append('')
    md.append('| family | valid lanes | exact recoveries | hidden-vector passes |')
    md.append('|---|---|---|---|')
    for f, d in sorted(fams.items()):
        md.append('| %s | %d | %d | %d |' % (f, d['n'], d['recovered'], d['hv_pass']))
    md.append('')
    rs = ref_stats(ref)
    md.append('Protected-arm frozen reference: %d/%d exact recoveries, %d/%d hidden-vector passes, %d output-vector recoveries; median %ss/%s tools.' % (rs['exact_recoveries'], rs['lanes'], rs['hidden_vector_passes'], rs['lanes'], rs['output_vector_recoveries'], round(rs['median_elapsed_seconds'] or 0, 1), rs['median_tool_events']))
    if missing:
        md.append('Missing lanes (no record): ' + ', '.join(missing))
    if invalid:
        md.append('Invalid lanes: ' + '; '.join('%s (%s)' % (s, ','.join(d['invalid_reasons'])) for s, d in sorted(invalid.items())))
    (CONTROL / 'RESULTS_SECTION.md').write_text('\n'.join(md) + '\n')
    print(json.dumps({'valid': n, 'invalid': len(invalid), 'missing': len(missing), 'exact_recovery': k_rec, 'hv_pass': k_hv}))


if __name__ == '__main__':
    main()
