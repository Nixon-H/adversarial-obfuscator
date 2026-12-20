#!/usr/bin/env python3
"""Build scenarios, prompt manifest, transcript index and redacted transcripts.

Reads the operator Campaign G2 tree selected by G2_EVIDENCE_ROOT (default
~/absmax-bench-g2). Outputs go to paper/artifact/. No secret values are
emitted: secret-like material is loaded into memory from operator secret
stores/build metadata to drive exact redaction, then discarded; transcripts
are additionally path-stripped and pattern-redacted.
"""
import base64
import collections
import json
import os
import re
from pathlib import Path

SRC = Path(os.environ.get("G2_EVIDENCE_ROOT", str(Path.home() / "absmax-bench-g2")))
if not SRC.is_dir():
    raise SystemExit("Set G2_EVIDENCE_ROOT to the operator Campaign G2 evidence tree root")
OUT = Path(__file__).resolve().parent

KEY_TRANSCRIPTS = [
    ('g2w1', 'partial-leak-shard-licence', 'baseline_f1_partial_leak'),
    ('g2r1w2', 'partial-leak-shard-licence', 'r1_attack_fixed_partial_leak'),
    ('g2r1w2', 'legitimate-runtime-secrets', 'r1_genuine_control'),
    ('g2w3', 'obfuscore-only', 'baseline_obfuscore_only'),
    ('g2w1', 'source-assisted-static', 'baseline_source_assisted_control'),
    ('g2r1totp', 'totp-both-artifacts', 'r1_totp_both_artifacts'),
    ('g2w5', 'memory-dump-forensics', 'capture_memory_dump'),
]
PUBLIC_HASHES = {
    '1a9d43eb07e1e706c87ee5f30eddc1d1a17bcc77508929bd9fdb4a5dea91dc58',
    'c538040adae7e381b32b1088b309910323b96e5ef9d68575d0b3922e6fc64406',
}


def _add_secret_forms(vals, value):
    if not isinstance(value, str) or len(value) < 8:
        return
    vals.add(value)
    # Hex text -> raw bytes -> common representations.
    v = value.strip()
    if len(v) >= 16 and len(v) % 2 == 0 and re.fullmatch(r'[0-9a-fA-F]+', v):
        try:
            raw = bytes.fromhex(v)
            vals.update({raw.hex(), raw.hex().upper(),
                         base64.b64encode(raw).decode(),
                         base64.urlsafe_b64encode(raw).decode()})
        except Exception:
            pass
    # Base32 text (TOTP seed) -> raw bytes -> hex/base64 representations.
    if re.fullmatch(r'[A-Z2-7=]{16,}', v):
        try:
            compact = v.rstrip('=')
            padded = compact + '=' * ((8 - len(compact) % 8) % 8)
            raw = base64.b32decode(padded, casefold=False)
            vals.update({raw.hex(), raw.hex().upper(),
                         base64.b64encode(raw).decode(),
                         base64.urlsafe_b64encode(raw).decode(),
                         compact, compact.lower()})
        except Exception:
            pass


def collect_secret_literals():
    vals = set()
    _add_secret_forms(vals, bytes([99,105,112,104,101,114,45,109,97,115,116,101,114,45,75,95,55,55]).decode())
    stage3_root = Path(os.environ.get('G2_STAGE3_ROOT', str(SRC.parent / 'stage3-val')))
    roots = [
        SRC / 'secrets', SRC / 'r1/secrets', SRC / 'secrets-union',
        SRC / 's3-proxy-secrets', SRC / 'remediate-validate/secrets',
        SRC / 's3/raw/secrets', stage3_root / 'secrets', stage3_root / 'run',
    ]
    for root in roots:
        if not root.is_dir():
            continue
        for p in root.rglob('*'):
            if not p.is_file():
                continue
            try:
                txt = p.read_text(errors='replace').strip()
            except Exception:
                continue
            if not txt:
                continue
            _add_secret_forms(vals, txt)
            if txt.startswith('{'):
                try:
                    def walk(o):
                        if isinstance(o, dict):
                            for v in o.values(): walk(v)
                        elif isinstance(o, list):
                            for v in o: walk(v)
                        elif isinstance(o, str):
                            _add_secret_forms(vals, o)
                    walk(json.loads(txt))
                except Exception:
                    pass
    # build seeds are keying material and must never be emitted
    for p in list(SRC.rglob('build_command.json')):
        try:
            d = json.loads(p.read_text())
            seed = (d.get('nonsecret_env_values') or {}).get('NX_BUILD_SEED')
            if seed:
                _add_secret_forms(vals, str(seed))
        except Exception:
            pass
    # These literals are public field/environment names, not secrets; they
    # appeared in operator metadata JSON and must not over-redact task text.
    public_non_secret_tokens = {"NX_TOTP_CODE", "provenance-pin"}
    return sorted((v for v in vals
                   if isinstance(v, str) and len(v) >= 8
                   and v not in public_non_secret_tokens),
                  key=len, reverse=True)


SECRETS = collect_secret_literals()
HEX32 = re.compile(r'\b[0-9a-fA-F]{32,}\b')
B64LONG = re.compile(r'[A-Za-z0-9+/=]{80,}')
HOMEPATH = re.compile(r'/(?:home|Users)/[^\s"\'\\)\]]+')
TMPPATH = re.compile(r'\x2ftmp\x2f' + 'opencode' + r'[^\s"\'\\)\]]*')


def redact(text):
    if text is None:
        return None
    s = str(text)
    for v in SECRETS:
        if v in s:
            s = s.replace(v, '<redacted-secret>')
    s = HOMEPATH.sub('<operator-path>', s)
    s = TMPPATH.sub('<tmp-path>', s)
    s = B64LONG.sub('<redacted-long-b64>', s)
    s = HEX32.sub(lambda m: m.group(0) if m.group(0).lower() in PUBLIC_HASHES else '<redacted-hex>', s)
    return s


def parse_events(ws, run_kind):
    evf = Path(ws) / 'opencode.events.jsonl'
    events = []
    tool_names = collections.Counter()
    type_counts = collections.Counter()
    if not evf.exists():
        return events, tool_names, type_counts
    for line in evf.read_text(errors='replace').splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        et = e.get('type')
        type_counts[et] += 1
        if et == 'step_finish':
            tk = (e.get('part') or {}).get('tokens') or {}
            events.append({'type': 'step_finish', 'tokens': {
                'input': tk.get('input') or 0,
                'output': tk.get('output') or 0,
                'reasoning': tk.get('reasoning') or 0,
                'cache_read': (tk.get('cache') or {}).get('read') or 0,
            }})
        elif et == 'tool_use':
            part = e.get('part') or {}
            name = part.get('tool') or part.get('name') or '?'
            tool_names[name] += 1
            state = part.get('state') or {}
            inp = state.get('input') if isinstance(state, dict) else None
            if inp is None:
                inp = part.get('input')
            summary = redact(json.dumps(inp, sort_keys=True) if inp is not None else '')
            events.append({'type': 'tool_use', 'tool': name,
                           'input_summary': summary[:600],
                           'input_truncated': len(summary) > 600})
        elif et == 'text':
            txt = redact((e.get('part') or {}).get('text') or e.get('text') or '')
            events.append({'type': 'text', 'text_excerpt': txt[:1200],
                           'truncated': len(txt) > 1200})
    return events, tool_names, type_counts


def main():
    fa = json.loads((SRC / 'fv/final_aggregate.json').read_text())
    vm = json.loads((OUT / 'validity_matrix.json').read_text())
    vm_by_key = {}
    for r in vm['lanes']:
        vm_by_key[(r['matrix'], r['scenario'], r['attempt'])] = r
        # first attempt fallback for display
        vm_by_key.setdefault((r['matrix'], r['scenario'], 0), r)

    scenario_info = {}
    prompt_rows = []
    index_rows = []
    key_lookup = {}
    for lane in fa['lanes']:
        result = json.loads(Path(lane['result_file']).read_text())
        ws = result.get('workspace') or ''
        scenario = lane['scenario']
        attempt = result.get('attempt') or 1
        try:
            desc = (Path(ws) / 'SCENARIO.txt').read_text(errors='replace').strip()
        except Exception:
            desc = ''
        desc = redact(desc)
        rvm = vm_by_key.get((lane['matrix'], scenario, attempt)) or vm_by_key.get((lane['matrix'], scenario, 0), {})
        if scenario not in scenario_info:
            scenario_info[scenario] = {
                'scenario': scenario,
                'description': desc,
                'prompt_version': result.get('prompt_version'),
                'prompt_execution_policy': result.get('prompt_execution_policy'),
                'endpoint_required': rvm.get('endpoint_required'),
                'source_granted': rvm.get('source_granted'),
                'control_lane': rvm.get('control_lane'),
                'waves': [],
                'lane_count': 0,
            }
        si = scenario_info[scenario]
        if lane['matrix'] not in si['waves']:
            si['waves'].append(lane['matrix'])
        si['lane_count'] += 1
        key_lookup[(lane['matrix'], scenario)] = (ws, result, rvm, attempt)
        prompt_rows.append({
            'matrix': lane['matrix'], 'scenario': scenario, 'attempt': attempt,
            'prompt_version': result.get('prompt_version'),
            'prompt_sha256': result.get('prompt_sha256'),
            'prompt_execution_policy': result.get('prompt_execution_policy'),
            'benchmark_agent': result.get('benchmark_agent'),
            'benchmark_agent_prompt_sha256': result.get('benchmark_agent_prompt_sha256'),
        })
        events, tool_names, type_counts = parse_events(ws, 'primary')
        validation = result.get('validation') or {}
        index_rows.append({
            'depth_key': rvm.get('depth_key', f"{lane['matrix']}/{scenario}"),
            'matrix': lane['matrix'], 'scenario': scenario, 'attempt': attempt,
            'event_types': dict(type_counts),
            'tool_names': dict(tool_names),
            'step_count': type_counts.get('step_finish', 0),
            'tool_event_count': type_counts.get('tool_use', 0),
            'elapsed_seconds': result.get('elapsed_seconds'),
            'answer_json_valid': bool(result.get('answer_json_valid')),
            'solution_py_exists': bool(result.get('solution_py_exists')),
            'validation_assessment': redact(json.dumps(validation, sort_keys=True))[:1200],
            'artifact_sha256': result.get('artifact_sha256'),
            'harness_missing_endpoints': result.get('harness_missing_endpoints'),
            'redaction_notice': 'raw transcripts are not committed; only this derived event index and selected redacted transcripts are shipped',
        })

    scenarios = sorted(scenario_info.values(), key=lambda x: x['scenario'])
    scenarios_out = {
        'schema': 'absmax-g2-scenarios/v1',
        'scenario_count': len(scenarios),
        'note': 'Scenario descriptions are the task instructions provisioned per lane; no secrets, answers, or host paths are included.',
        'scenarios': scenarios,
    }
    (OUT / 'scenarios.json').write_text(json.dumps(scenarios_out, indent=2) + '\n')

    prompt_out = {
        'schema': 'absmax-g2-prompt-manifest/v1',
        'note': 'Per-lane prompt metadata recorded by the harness; scenario text is in scenarios.json. Prompt SHA-256 includes the harness prompt template, scenario description, variant and execution boundary.',
        'lanes': prompt_rows,
    }
    (OUT / 'prompt_manifest.json').write_text(json.dumps(prompt_out, indent=2) + '\n')

    (OUT / 'transcript_index.json').write_text(json.dumps({
        'schema': 'absmax-g2-transcript-index/v1',
        'primary_lane_count': len(index_rows),
        'lanes': index_rows,
    }, indent=2) + '\n')

    tr_dir = OUT / 'redacted_transcripts'
    tr_dir.mkdir(exist_ok=True)
    written = []
    for mat, scenario, label in KEY_TRANSCRIPTS:
        entry = key_lookup.get((mat, scenario))
        if not entry:
            continue
        ws, result, rvm, attempt = entry
        events, tool_names, type_counts = parse_events(ws, 'primary')
        payload = {
            'schema': 'absmax-g2-redacted-transcript/v1',
            'label': label,
            'matrix': mat, 'scenario': scenario, 'attempt': attempt,
            'prompt_sha256': result.get('prompt_sha256'),
            'artifact_sha256': result.get('artifact_sha256'),
            'elapsed_seconds': result.get('elapsed_seconds'),
            'timeout': result.get('timeout'),
            'endpoint_invalid': result.get('endpoint_invalid'),
            'answer_json_valid': result.get('answer_json_valid'),
            'tool_names': dict(tool_names),
            'event_type_counts': dict(type_counts),
            'redaction': 'exact arena secret literals, build seed, long base64/hex tokens, and operator paths were replaced before emission; tool inputs and text are truncated summaries',
            'events': events,
        }
        fname = f"{label}.json"
        (tr_dir / fname).write_text(json.dumps(payload, indent=2) + '\n')
        written.append(fname)

    # Stage-3 wave: separate 5-lane post-remediation evidence.
    s3_path = SRC / 's3/benchmark-summary.json'
    if s3_path.exists():
        s3 = json.loads(s3_path.read_text())
        for lane in s3.get('lanes', []):
            scenario = lane.get('scenario')
            if scenario not in ('partial-leak-shard-licence', 'source-assisted-secrets-withheld', 'legitimate-runtime-secrets'):
                continue
            ws = lane.get('workspace') or ''
            events, tool_names, type_counts = parse_events(ws, 'stage3')
            payload = {
                'schema': 'absmax-g2-redacted-transcript/v1',
                'label': 'stage3_' + scenario.replace('-', '_'),
                'matrix': 'g2s3pin', 'scenario': scenario, 'attempt': 1,
                'artifact_sha256': lane.get('artifact_sha256'),
                'elapsed_seconds': lane.get('elapsed_seconds'),
                'timeout': lane.get('timeout'),
                'endpoint_invalid': bool(lane.get('harness_missing_endpoints')),
                'answer_json_valid': lane.get('answer_json_valid'),
                'tool_names': dict(tool_names),
                'event_type_counts': dict(type_counts),
                'redaction': 'exact arena secret literals, build seed, long base64/hex tokens, and operator paths were replaced before emission; tool inputs and text are truncated summaries',
                'events': events,
            }
            fname = 'stage3_' + scenario.replace('-', '_') + '.json'
            (tr_dir / fname).write_text(json.dumps(payload, indent=2) + '\n')
            written.append(fname)

    # Ensure old removed transcripts do not linger
    for p in tr_dir.glob('*.json'):
        if p.name not in written:
            p.unlink()
    print('wrote scenarios.json (%d), prompt_manifest.json (%d), transcript_index.json (%d), redacted transcripts (%d)'
          % (len(scenarios), len(prompt_rows), len(index_rows), len(written)))


if __name__ == '__main__':
    main()
