#!/usr/bin/env python3
"""Summarize per-wave agent resource telemetry from operator G2 evidence.

Reads the operator campaign tree selected by G2_EVIDENCE_ROOT (default
~/absmax-bench-g2): fv/final_aggregate.json plus each lane result's
opencode.events.jsonl. Only aggregate counts are emitted; no paths, event
text, prompts or secret values are copied.

Method: for each of the 102 primary aggregate lanes, sum tokens over
`step_finish` events (input, output, reasoning, cache.read) and count
`tool_use` events. `total_processed_tokens` = input + cache.read (matching
the baseline resource-measurements convention); cache percentage is
cache.read / total_processed_tokens.
"""
import collections
import json
import os
from pathlib import Path

SRC = Path(os.environ.get("G2_EVIDENCE_ROOT", str(Path.home() / "absmax-bench-g2")))
if not SRC.is_dir():
    raise SystemExit("Set G2_EVIDENCE_ROOT to the operator Campaign G2 evidence tree root")
OUT = Path(__file__).resolve().parent


def extract(ws):
    evf = Path(ws) / 'opencode.events.jsonl'
    out = {'input_tokens': 0, 'output_tokens': 0, 'reasoning_tokens': 0,
           'cache_read_tokens': 0, 'tool_events': 0, 'steps': 0}
    if not evf.exists():
        return out
    for line in evf.read_text(errors='replace').splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get('type') == 'step_finish':
            tk = (e.get('part') or {}).get('tokens') or {}
            out['input_tokens'] += tk.get('input') or 0
            out['output_tokens'] += tk.get('output') or 0
            out['reasoning_tokens'] += tk.get('reasoning') or 0
            out['cache_read_tokens'] += (tk.get('cache') or {}).get('read') or 0
            out['steps'] += 1
        elif e.get('type') == 'tool_use':
            out['tool_events'] += 1
    return out


def main():
    fa = json.loads((SRC / 'fv/final_aggregate.json').read_text())
    waves = collections.defaultdict(lambda: {
        'lanes': 0, 'elapsed_seconds': 0.0, 'input_tokens': 0, 'output_tokens': 0,
        'reasoning_tokens': 0, 'cache_read_tokens': 0, 'tool_events': 0, 'steps': 0,
    })
    for lane in fa['lanes']:
        result = json.loads(Path(lane['result_file']).read_text())
        x = extract(result.get('workspace') or '')
        w = waves[lane['matrix']]
        w['lanes'] += 1
        w['elapsed_seconds'] += result.get('elapsed_seconds') or 0.0
        for key in x:
            w[key] += x[key]
    for w in waves.values():
        w['total_processed_tokens'] = w['input_tokens'] + w['cache_read_tokens']
        w['cache_read_fraction'] = (round(w['cache_read_tokens'] / w['total_processed_tokens'], 3)
                                    if w['total_processed_tokens'] else 0.0)
        w['cache_read_percent'] = round(100 * w['cache_read_fraction'], 1)
        w['lane_minutes'] = round(w['elapsed_seconds'] / 60.0, 1)

    def group(name, matrices):
        keys = [m for m in matrices if m in waves]
        out = {'name': name, 'matrices': sorted(keys),
               'lanes': sum(waves[m]['lanes'] for m in keys)}
        for field in ('elapsed_seconds', 'input_tokens', 'output_tokens',
                      'reasoning_tokens', 'cache_read_tokens', 'tool_events',
                      'steps', 'total_processed_tokens'):
            out[field] = round(sum(waves[m][field] for m in keys), 1)
        total = out['total_processed_tokens'] or 1
        out['cache_read_fraction'] = round(out['cache_read_tokens'] / total, 3)
        out['cache_read_percent'] = round(100 * out['cache_read_fraction'], 1)
        out['lane_minutes'] = round(out['elapsed_seconds'] / 60.0, 1)
        return out

    table_rows = [
        group('Baseline waves 1-4', ['g2w1', 'g2w2', 'g2w3', 'g2w4']),
        group('Rebenchmark g2r1w2', ['g2r1w2']),
        group('Capture g2w5', ['g2w5']),
        group('TOTP positions g2r1totp', ['g2r1totp']),
        group('Repeat trials g2r1rep', ['g2r1rep']),
        group('Max-hyp extra g2r1w2mh', ['g2r1w2mh']),
    ]
    out = {
        'schema': 'absmax-g2-wave-resources/v1',
        'method': 'sum step_finish token events and tool_use events from each final-aggregate lane result opencode.events.jsonl; total_processed_tokens = input + cache.read; cache percent = cache.read / total_processed_tokens',
        'primary_lane_count': len(fa['lanes']),
        'waves': {k: waves[k] for k in sorted(waves)},
        'table_rows': table_rows,
    }
    (OUT / 'wave_resource_summary.json').write_text(json.dumps(out, indent=2) + '\n')
    print('wrote wave_resource_summary.json:', len(table_rows), 'rows,', len(waves), 'waves')


if __name__ == '__main__':
    main()
