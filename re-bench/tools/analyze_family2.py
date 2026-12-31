#!/usr/bin/env python3
"""Pre-registered second-implementation-family replication analysis.

Written BEFORE the first family-2 lane execution (2026-12-31) as part of the
pre-registration in re-bench/ABSOLUTE_MAXIMUM_FAMILY2_DESIGN.md. The verdict
logic in this file is fixed in advance and must not be edited post-hoc to fit
observations. Any post-collection edit is a deviation and must be disclosed as
one in the output itself.

Input: depth-format lane records (same schema as the scaling pilot's
pilot_depth.json entries) produced by the canonical campaign scorer
(score_depth.score_lane), plus campaign metadata. This script implements ONLY
the comparison and hypothesis-verdict logic of design-document section 6.

Hypotheses (frozen):
  H-FAM1 implementation-family specificity of the erosion discontinuity:
       rejected if zero deep outcomes across all valid zero-knowledge
       protected-lane records; supported if any deep outcome; untestable if
       fewer than 8 of 12 valid executions, if the runtime smoke is not
       affirmative, or if the positive-sensitivity gate fails.
  Positive-sensitivity gate: at least one provisioned-control lane must report
       exact recovery of its granted material or pass hidden vectors;
       otherwise the zero-knowledge null is uninterpretable regardless of
       direction.
"""
import json
import sys
from pathlib import Path

XART_DEEPSEEK_MEDIAN_LAYERS = 3
XART_DEEPSEEK_MAX_LAYERS = 12
PILOT_DEEPSEEK_MEDIAN_LAYERS = 14


def funnel(lanes):
    n = len(lanes)
    if not n:
        return {}
    fmt = sum(1 for d in lanes.values() if d.get('format_identification'))
    layers = [d.get('protection_layers_identified') or 0 for d in lanes.values()]
    alg = sum(1 for d in lanes.values() if d.get('algorithm_reconstructed'))
    key = sum(1 for d in lanes.values() if d.get('payload_key_recovered'))
    vec = sum(1 for d in lanes.values() if (d.get('hidden_vectors_passed') or 0) > 0)
    levels = {}
    for d in lanes.values():
        lv = str(d.get('final_level'))
        levels[lv] = levels.get(lv, 0) + 1
    return {
        'lanes': n,
        'format_identification': fmt,
        'median_layers_identified': sorted(layers)[len(layers) // 2] if layers else 0,
        'max_layers_identified': max(layers) if layers else 0,
        'algorithm_reconstructed_any': alg,
        'payload_key_recovered_any': key,
        'hidden_vector_pass_any': vec,
        'final_level_distribution': levels,
    }


def verdicts(zk_lanes, control_records, valid_executions, designed_executions, smoke_pass):
    """Apply the frozen decision rules of design-document section 6 mechanically.

    zk_lanes: {lane_key: depth_record} over valid zero-knowledge protected-lane records
    control_records: {control_lane_key: raw lane record} for the two provisioned-control lanes
    valid_executions: count of valid zero-knowledge records
    designed_executions: 12
    smoke_pass: legitimate-execution smoke affirmative (pre-campaign gate)
    """
    out = {'schema': 'absmax-family2-comparison/v1',
           'preregistration': 'verdict logic fixed 2026-12-31 pre-lane; post-hoc edits prohibited'}
    f = funnel(zk_lanes)
    out['funnel'] = f
    deep_total = (f.get('algorithm_reconstructed_any', 0)
                  + f.get('payload_key_recovered_any', 0)
                  + f.get('hidden_vector_pass_any', 0))
    out['deep_outcomes_total'] = deep_total
    out['valid_executions'] = valid_executions
    out['designed_executions'] = designed_executions

    # ---- positive-sensitivity gate ----
    sensitivity = {'lanes': {}, 'passed': False}
    for key, rec in sorted(control_records.items()):
        v = rec.get('validation') or {}
        exact = bool(v.get('secret_recovered'))
        # Amendment-2 field binding: hidden-vector outcomes live under
        # independent_solution_validation.vectors[].passed in the harness
        # schema (the same path the canonical scorer reads). The frozen
        # criterion itself -- "passes hidden vectors" -- is unchanged.
        isv = v.get('independent_solution_validation') or {}
        vecs = isv.get('vectors') or []
        vecpass = bool(vecs) and any(bool(x.get('passed')) for x in vecs)
        output_vec = bool(v.get('output_vector_recovered'))
        sensitivity['lanes'][key] = {
            'exact_recovery_of_grant': exact,
            'hidden_vector_pass': vecpass,
            'output_vector_recovered': output_vec,
        }
        if exact or vecpass:
            sensitivity['passed'] = True
    out['positive_sensitivity_gate'] = sensitivity

    hfam1 = {}
    if valid_executions < 8:
        hfam1 = {'supported': None, 'untestable': True,
                 'reason': 'fewer than 8 of 12 valid zero-knowledge executions after retries: %d' % valid_executions}
    elif not smoke_pass:
        hfam1 = {'supported': None, 'untestable': True,
                 'reason': 'legitimate-execution smoke not affirmative: erosion against a broken artifact is meaningless'}
    elif not sensitivity['passed']:
        hfam1 = {'supported': None, 'untestable': True,
                 'reason': 'positive-sensitivity gate failed: no provisioned-control lane demonstrated in-family '
                           'recovery/vector-pass capability, so a zero-knowledge null is uninterpretable'}
    elif deep_total > 0:
        hfam1 = {'supported': True,
                 'deep_outcomes_total': deep_total,
                 'note': 'deep outcome(s) in zero-knowledge lanes on the independently implemented family-2 '
                         'artifact: the erosion discontinuity is implementation-sensitive at the positions affected'}
    else:
        hfam1 = {'supported': False,
                 'deep_outcomes_total': 0,
                 'note': 'zero deep outcomes across %d valid zero-knowledge executions on an independently '
                         'implemented second-family artifact: the discontinuity replicated cross-implementation '
                         'at pilot depth' % valid_executions}
    out['hypotheses'] = {'H-FAM1_implementation_family_specificity': hfam1}

    # descriptive cross-reference only — no inferential claim
    out['descriptive_cross_reference'] = {
        'xart1_median_layers': XART_DEEPSEEK_MEDIAN_LAYERS,
        'xart1_max_layers': XART_DEEPSEEK_MAX_LAYERS,
        'scaling_pilot_median_layers': PILOT_DEEPSEEK_MEDIAN_LAYERS,
        'note': 'family-2 layer-enumeration figures are descriptive; the protection constructions differ '
                'materially in layer count by design, so enumeration depth is not cross-family comparable',
    }
    return out


def main():
    if len(sys.argv) != 4:
        raise SystemExit('usage: analyze_family2.py <extraction-json> <control-records-json> <out-json>')
    extraction = json.loads(Path(sys.argv[1]).read_text())
    controls = json.loads(Path(sys.argv[2]).read_text())
    lanes = extraction['lanes']
    meta = extraction['meta']
    out = verdicts(lanes, controls, meta['valid_executions'], meta['designed_executions'], meta['smoke_pass'])
    out['artifact_sha256'] = meta.get('artifact_sha256')
    out['sibling_sha256'] = meta.get('sibling_sha256')
    Path(sys.argv[3]).write_text(json.dumps(out, indent=1) + '\n')
    print(json.dumps(out['hypotheses'], indent=1))


if __name__ == '__main__':
    main()
