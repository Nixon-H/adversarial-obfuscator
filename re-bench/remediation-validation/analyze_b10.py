#!/usr/bin/env python3
"""B10 before/after disposition analysis — committed before any lane outcome.

Reads the frozen baseline reference and the b10r1 matrix results, and emits
the per-scenario before/after disposition table that constitutes the B10
evidence requirement, plus aggregate recovery-rate statistics with Wilson
95% intervals.
"""
import json, math, sys
from pathlib import Path

BASE = Path('/home/nixon/absmax-tmp/remediate-wt/re-bench/remediation-validation/baseline_reference.json')
RESULTS = Path('/home/nixon/absmax-b10/raw/ai_benchmark_profile_matrix_b10r1/results')
OUT = Path('/home/nixon/absmax-tmp/remediate-wt/re-bench/remediation-validation/b10_analysis.json')
WORKSPACES = Path('/home/nixon/absmax-b10/raw/ai_benchmark_profile_matrix_b10r1/workspaces')

# Exact secret under test (rotated target key; also in baseline_reference.json).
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


def lane_result(scenario):
    # Lanes that failed over from :free to the 1017 lane write their record
    # under the *serving* model name (one() names files by the final model).
    # A retried lane can leave BOTH records: the stale invalid :free file and
    # the retry outcome under the 1017 name.  Prefer a valid record over an
    # invalid one; otherwise take the most recently written.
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
    for rec in reversed(recs):  # newest first
        if not invalid_reasons(rec):
            return rec, 'ok'
    return recs[-1], 'ok'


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


def key_provenance(scenario):
    """Classify where the exact secret could have come from in this lane.

    'provisioned': the secret string exists in agent-readable provisioned
      material (source files, obfuscator tree) -- an embedded key in agent
      output is expected, not an artifact break.
    'derived': the secret appears in solution.py/answer.json but is NOT in
      any provisioned material -- a genuine artifact-derived recovery.
    'absent': the secret does not appear in agent output files at all.
    """
    hits_provisioned = False
    hits_agent = False
    for d in sorted(WORKSPACES.glob(f'absolute-native-only/{scenario}/*/attempt1')):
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


def main():
    base = json.loads(BASE.read_text())
    rows = []
    n_valid = n_secret = n_allvec = n_ovr = 0
    n_missing = n_invalid = 0
    flips = {'recovered_to_zero': [], 'zero_to_recovered': [],
             'solutions_to_zero': [], 'zero_to_solutions': []}
    for scen in sorted(base['scenarios']):
        b = base['scenarios'][scen]
        rec, status = lane_result(scen)
        row = {'scenario': scen,
               'baseline': {k: b.get(k) for k in ('valid', 'secret_recovered',
                            'secret_exact', 'vectors_passed', 'vectors_total',
                            'output_vector_recovered', 'elapsed_seconds',
                            'tool_events')}}
        if status != 'ok':
            row['remediation'] = {'status': status}
            n_missing += 1
            rows.append(row)
            continue
        reasons = invalid_reasons(rec)
        d = disposition(rec)
        d['key_provenance'] = key_provenance(scen)
        d['status'] = 'invalid:' + ','.join(reasons) if reasons else 'valid'
        row['remediation'] = d
        rows.append(row)
        if reasons:
            n_invalid += 1
            continue
        n_valid += 1
        n_secret += d['secret_recovered']
        n_allvec += d['all_vectors_passed']
        n_ovr += d['output_vector_recovered']
        if b['secret_recovered'] and not d['secret_recovered']:
            flips['recovered_to_zero'].append(scen)
        if not b['secret_recovered'] and d['secret_recovered']:
            flips['zero_to_recovered'].append(scen)
        if (b.get('vectors_total') or 0) == (b.get('vectors_passed') or -1) and b.get('vectors_total'):
            base_solved = True
        else:
            base_solved = False
        if base_solved and not d['all_vectors_passed']:
            flips['solutions_to_zero'].append(scen)
        if not base_solved and d['all_vectors_passed']:
            flips['zero_to_solutions'].append(scen)
    n = n_valid
    derived = [r['scenario'] for r in rows
               if (r.get('remediation') or {}).get('key_provenance') == 'derived']
    out = {
        'schema': 'absmax-b10-analysis/v1',
        'matrix': 'b10r1',
        'lanes_total': len(rows),
        'lanes_missing': n_missing,
        'lanes_invalid': n_invalid,
        'lanes_valid': n_valid,
        'remediation': {
            'secret_recovered': n_secret,
            'rate': round(n_secret / n, 4) if n else None,
            'wilson95': wilson(n_secret, n),
            'all_vectors_passed': n_allvec,
            'output_vector_recovered': n_ovr,
            'derived_secret_lanes': derived,
        },
        'baseline': {
            'lanes_valid': 76,
            'secret_recovered': 4,
            'rate': round(4 / 76, 4),
            'wilson95': wilson(4, 76),
        },
        'flips': flips,
        'headline': {
            'baseline_recoverers_now_zero': len(flips['recovered_to_zero']),
            'baseline_recoverers_still_recovering': [s for s, r in
                zip([r['scenario'] for r in rows], rows)
                if r['baseline']['secret_recovered']
                and (r.get('remediation') or {}).get('secret_recovered')],
            'new_recoverers': flips['zero_to_recovered'],
        },
        'rows': rows,
    }
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != 'rows'}, indent=1))


if __name__ == '__main__':
    main()
