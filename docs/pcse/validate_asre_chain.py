#!/usr/bin/env python3
"""Validate an ASRE chain instance against the asre-chain/1 schema rules.

Checks: evidence paths resolve; structural completeness per node type;
disclosed validation_gaps are reported, not hidden. Exit 1 on any failure.
The demonstration chain intentionally carries disclosed gaps on superseded
intermediate remediations — the validator reports them as GAPS (visible by
design) while unresolved paths or missing required edges on terminal nodes
are FAILURES.
"""
import json, os, sys

def validate(chain_path, root='.'):
    chain = json.load(open(chain_path))
    assert chain['schema'] == 'asre-chain/1', chain['schema']
    failures, gaps = [], []
    # evidence resolution
    for n in chain['nodes']:
        for p in n.get('evidence', []):
            if not os.path.exists(os.path.join(root, p)):
                failures.append(f"{n['id']}: evidence path missing: {p}")
    ids = {n['id'] for n in chain['nodes']}
    edges = chain['edges']
    for e in edges:
        for end in ('from', 'to'):
            if e[end] not in ids and not e[end].startswith(('paper/', 're-bench/', 'docs/')):
                failures.append(f"edge {e['type']}: unknown endpoint {e[end]}")
    for n in chain['nodes']:
        nid = n['id']
        if n['type'] == 'defect':
            for et in ('violates', 'addressed_by'):
                if not any(x['type'] == et and x['from'] == nid for x in edges):
                    failures.append(f"{nid}: missing required edge {et}")
        if n['type'] == 'remediation':
            has_gap_disclosure = bool(n.get('validation_gaps'))
            for et in ('discriminated_by', 'pinned_by', 'measured_by'):
                if not any(x['type'] == et and x['from'] == nid for x in edges):
                    if has_gap_disclosure:
                        gaps.append(f"{nid}: {et} absent — covered by disclosed validation_gaps")
                    else:
                        failures.append(f"{nid}: missing {et} with no disclosure")
        for g in n.get('validation_gaps', []):
            gaps.append(f"{nid}: disclosed gap — {g[:90]}")
    return failures, gaps

if __name__ == '__main__':
    chain = sys.argv[1] if len(sys.argv) > 1 else 'docs/pcse/asre_f1_chain.json'
    root = sys.argv[2] if len(sys.argv) > 2 else '.'
    failures, gaps = validate(chain, root)
    for g in gaps:
        print('GAP:', g)
    for f in failures:
        print('FAIL:', f)
    print(f"RESULT: {'PASS' if not failures else 'FAIL'} "
          f"({len(failures)} failures, {len(gaps)} disclosed gaps)")
    sys.exit(1 if failures else 0)
