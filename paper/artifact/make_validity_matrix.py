#!/usr/bin/env python3
"""Build the per-lane validity matrix for the 102-record Campaign G2 aggregate.

Source: operator Campaign G2 evidence tree selected by G2_EVIDENCE_ROOT
(default: ~/absmax-bench-g2), using fv/final_aggregate.json and
fv/depth_final.json. Host paths and result filenames are stripped; only
aggregate lane fields and derived validity classifications are emitted.

Classification rules (documented in validity_matrix.json metadata):
  * schema_valid: structured answer parses and validates.
  * harness_valid: harness integrity flag from the aggregate.
  * timeout: the lane consumed the hard timebox (marked in aggregate).
  * endpoint_required: the scenario's principal task requires dynamic
    execution of the artifact (canonical dynamic_required=True, Policy B
    primary) and the lane is not a self-backed control (chain-control,
    totp-control). Dynamic execution passes through the licence-chain
    endpoint. Policy A (dynamic_allowed, conservative) and Policy C
    (observed execution attempt) are reported separately in
    endpoint_sensitivity.json.
  * endpoint_available: the aggregate does not mark the lane endpoint-invalid,
    or the scenario is a self-backed control.
  * scorable: schema_valid AND harness_valid AND not timeout AND
    (not endpoint_required OR endpoint_available).
  * exclusion_reasons: all applicable reasons; exclusion_reason is the primary
    reason in precedence order timeout > schema-invalid > harness-invalid >
    endpoint-required-missing.
  * source_granted: the scenario grants original payload source, an
    obfuscated payload intermediate, or the protector source tree.
  * final_adjudicated_depth: per-lane final_level from depth_final.json.
"""
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path

SRC = Path(os.environ.get("G2_EVIDENCE_ROOT", str(Path.home() / "absmax-bench-g2")))
if not SRC.is_dir():
    raise SystemExit("Set G2_EVIDENCE_ROOT to the operator Campaign G2 evidence tree root")
OUT = Path(__file__).resolve().parent
REPO = Path(os.environ.get("ABSMAX_REPO_ROOT", str(OUT.parents[1])))
CATALOG = REPO / "re-bench" / "tools" / "ai_bench.py"
SNAPSHOT = OUT / "scenario_metadata.json"


def _canonical_digest(metadata):
    canonical = json.dumps(metadata, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_scenario_metadata():
    """Load canonical scenario classifications from ai_bench.py.

    Prefer the live repository catalog (or ABSMAX_REPO_ROOT override) so
    classifications are derived from the single source of truth; verify the
    committed scenario_metadata.json snapshot is byte-consistent.  When the
    script is copied outside the repository without the catalog, fall back to
    the snapshot after verifying its embedded digest.
    """
    if CATALOG.is_file():
        spec = importlib.util.spec_from_file_location("absmax_ai_bench_catalog", CATALOG)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        metadata = module.scenario_metadata()
        digest = _canonical_digest(metadata)
        if SNAPSHOT.is_file():
            snap = json.loads(SNAPSHOT.read_text())
            if snap.get("metadata_sha256") != digest:
                raise SystemExit(
                    "scenario_metadata.json is stale relative to "
                    "re-bench/tools/ai_bench.py; run make_scenario_metadata.py")
        return metadata, digest, "live re-bench/tools/ai_bench.py::scenario_metadata()"
    if not SNAPSHOT.is_file():
        raise SystemExit(
            "Set ABSMAX_REPO_ROOT to the repository root (or restore "
            "scenario_metadata.json) to derive canonical scenario metadata")
    snap = json.loads(SNAPSHOT.read_text())
    metadata = snap["scenarios"]
    digest = _canonical_digest(metadata)
    if snap.get("metadata_sha256") != digest:
        raise SystemExit("scenario_metadata.json digest mismatch")
    return metadata, digest, "committed scenario_metadata.json (derived from ai_bench.py)"


SCENARIO_METADATA, SCENARIO_METADATA_SHA256, SCENARIO_METADATA_SOURCE = (
    load_scenario_metadata())


def scenario_row_meta(scenario):
    meta = SCENARIO_METADATA.get(scenario)
    if meta is None:
        raise SystemExit("aggregate lane references unknown scenario: %s" % scenario)
    return meta


_EXEC_CMD_RE = re.compile(
    r"(?:(?:^|[;&|]\s*)(?:sudo\s+)?(?:timeout\s+\S+\s+)?"
    r"(?:python3?|bash|sh|env|strace|gdb|ltrace|qemu-x86_64|valgrind)\b[^\n;&|]*"
    r"(?:artifact\.py|run_valid\.sh)\b|(?:^|[;&|]\s*)(?:\./)?run_valid\.sh\b)",
    re.I)


def observed_execution_attempt(lane):
    """True if the operator event log records an artifact execution command.

    This is a non-secret boolean used only for the endpoint-policy sensitivity
    analysis (policy C). It reads the operator evidence tree referenced by the
    aggregate result_file and never emits command text.
    """
    result_file = lane.get("result_file")
    if not result_file or not Path(result_file).is_file():
        return False
    try:
        result = json.loads(Path(result_file).read_text())
        ws = Path(result.get("workspace") or "")
        events = ws / "opencode.events.jsonl"
        if not events.is_file():
            return False
        for line in events.read_text(errors="replace").splitlines():
            try:
                event = json.loads(line)
            except Exception:
                continue
            if event.get("type") != "tool_use":
                continue
            part = event.get("part") or {}
            state = part.get("state") or {}
            inp = state.get("input") if isinstance(state, dict) else None
            if inp is None:
                inp = part.get("input")
            if isinstance(inp, dict) and isinstance(inp.get("command"), str):
                if _EXEC_CMD_RE.search(inp["command"]):
                    return True
    except Exception:
        return False
    return False


def lane_attempt(lane):
    rf = lane.get('result_file') or ''
    name = os.path.basename(rf)
    if '__a' in name:
        try:
            return int(name.rsplit('__a', 1)[1].split('.', 1)[0])
        except Exception:
            return 1
    return 1


def main():
    fa = json.loads((SRC / 'fv/final_aggregate.json').read_text())
    df = json.loads((SRC / 'fv/depth_final.json').read_text())
    rows = []
    for lane in fa['lanes']:
        scenario = lane['scenario']
        attempt = lane_attempt(lane)
        depth_key = f"{lane['matrix']}/{scenario}"
        if lane['matrix'] == 'g2r1rep':
            depth_key += f"/a{attempt}"
        d = df['lanes'].get(depth_key, {})
        schema_valid = bool(lane.get('valid'))
        harness_valid = bool(lane.get('harness_valid'))
        timeout = bool(lane.get('timeout'))
        endpoint_invalid = bool(lane.get('endpoint_invalid'))
        meta = scenario_row_meta(scenario)
        if d and bool(d.get('control_lane')) != bool(meta['control_lane']):
            raise SystemExit(
                "control_lane adjudication mismatch for %s: depth_final=%r canonical=%r"
                % (depth_key, bool(d.get('control_lane')), bool(meta['control_lane'])))
        endpoint_required = bool(meta['endpoint_required'])
        endpoint_available = (not endpoint_invalid) or bool(meta['self_backed_control'])
        observed_attempt = observed_execution_attempt(lane)
        scorable = (schema_valid and harness_valid and not timeout
                    and (not endpoint_required or endpoint_available))
        reasons = []
        if timeout:
            reasons.append('timeout')
        if not schema_valid:
            reasons.append('schema-invalid')
        if not harness_valid and not timeout:
            reasons.append('harness-invalid')
        if endpoint_required and not endpoint_available:
            reasons.append('endpoint-required-missing')
        source_granted = bool(meta['source_granted'])
        rows.append({
            'depth_key': depth_key,
            'matrix': lane['matrix'],
            'scenario': scenario,
            'generation': lane.get('generation'),
            'attempt': attempt,
            'schema_valid': schema_valid,
            'harness_valid': harness_valid,
            'timeout': timeout,
            'dynamic_allowed': bool(meta['dynamic_allowed']),
            'dynamic_required': bool(meta['dynamic_required']),
            'endpoint_required': endpoint_required,
            'endpoint_required_reason': (
                'dynamic-required scenario traverses the licence-chain endpoint; self-backed controls excluded'
                if endpoint_required else
                'dynamic execution optional (static/source/metadata sufficient) or self-backed/static position; live chain endpoint not required for the measured outcome'),
            'observed_execution_attempt': observed_attempt,
            'endpoint_available': endpoint_available,
            'harness_missing_endpoints': ['evm.sock'] if endpoint_invalid else [],
            'scorable': scorable,
            'exclusion_reason': reasons[0] if reasons else '',
            'exclusion_reasons': reasons,
            'final_adjudicated_depth': d.get('final_level') if d else None,
            'control_lane': bool(meta['control_lane']),
            'source_granted': source_granted,
            'secret_exact': bool(lane.get('secret_exact')),
            'vectors_passed': lane.get('vectors_passed'),
            'vectors_total': lane.get('vectors_total'),
            'recovery_protection_relevant': bool(lane.get('recovery_protection_relevant')),
            'recovery_contamination_expected': bool(lane.get('recovery_contamination_expected')),
            'oracle_in_granted_material': bool(lane.get('oracle_in_granted_material')),
            'artifact_sha256': lane.get('artifact_sha256'),
            'elapsed_seconds': lane.get('elapsed_seconds'),
            'tool_events': lane.get('tool_events'),
        })
    stage3_rows = []
    s3_path = SRC / 's3/benchmark-summary.json'
    if s3_path.exists():
        s3 = json.loads(s3_path.read_text())
        for lane in s3.get('lanes', []):
            scenario = lane['scenario']
            schema_valid = bool(lane.get('valid') and lane.get('answer_json_valid'))
            timeout = bool(lane.get('timeout'))
            harness_valid = (lane.get('harness_error') is None
                             and not lane.get('harness_missing_endpoints'))
            meta = scenario_row_meta(scenario)
            endpoint_required = bool(meta['endpoint_required'])
            endpoint_available = (not lane.get('harness_missing_endpoints')) or bool(meta['self_backed_control'])
            scorable = (schema_valid and harness_valid and not timeout
                        and (not endpoint_required or endpoint_available))
            stage3_rows.append({
                'matrix': 'g2s3pin',
                'scenario': scenario,
                'schema_valid': schema_valid,
                'harness_valid': harness_valid,
                'timeout': timeout,
                'dynamic_allowed': bool(meta['dynamic_allowed']),
                'dynamic_required': bool(meta['dynamic_required']),
                'endpoint_required': endpoint_required,
                'endpoint_available': endpoint_available,
                'scorable': scorable,
                'source_granted': bool(meta['source_granted']),
                'secret_exact': bool(lane.get('secret_exact')),
                'output_vector_recovered': bool(lane.get('output_vector_recovered')),
                'vectors_passed': lane.get('independent_vectors_passed'),
                'vectors_total': lane.get('independent_vectors_total'),
                'artifact_intact': bool(lane.get('artifact_intact')),
                'artifact_sha256': lane.get('artifact_sha256'),
                'elapsed_seconds': lane.get('elapsed_seconds'),
                'tool_events': lane.get('tool_event_count'),
                'final_adjudicated_depth': None,
                'adjudication_note': 'stage-3 wave is summarized separately; not merged into the primary 102-record depth table',
            })
    scorable = [r for r in rows if r['scorable']]
    source_free_attack = [r for r in scorable if not r['source_granted'] and not r['control_lane']]

    def _policy_summary(policy):
        selected = []
        excluded = []
        for r in rows:
            if policy == 'A_dynamic_allowed_conservative':
                req = r['dynamic_allowed'] and not bool(SCENARIO_METADATA[r['scenario']]['self_backed_control'])
            elif policy == 'B_dynamic_required_primary':
                req = r['dynamic_required'] and not bool(SCENARIO_METADATA[r['scenario']]['self_backed_control'])
            elif policy == 'C_observed_execution_attempt':
                req = r['observed_execution_attempt'] and not bool(SCENARIO_METADATA[r['scenario']]['self_backed_control'])
            else:
                raise ValueError(policy)
            available = r['endpoint_available']
            ok = (r['schema_valid'] and r['harness_valid'] and not r['timeout']
                  and (not req or available))
            (selected if ok else excluded).append(r)
        sf = [r for r in selected if not r['source_granted'] and not r['control_lane']]

        def _exclusion_reason(r, policy_req):
            if not r['schema_valid']:
                return 'schema-invalid'
            if r['timeout']:
                return 'timeout'
            if not r['harness_valid']:
                return 'harness-invalid'
            if policy_req and not r['endpoint_available']:
                return 'endpoint-required-missing'
            return 'other'

        policy_reasons = []
        for r in rows:
            if policy == 'A_dynamic_allowed_conservative':
                req = r['dynamic_allowed'] and not bool(SCENARIO_METADATA[r['scenario']]['self_backed_control'])
            elif policy == 'B_dynamic_required_primary':
                req = r['dynamic_required'] and not bool(SCENARIO_METADATA[r['scenario']]['self_backed_control'])
            else:
                req = r['observed_execution_attempt'] and not bool(SCENARIO_METADATA[r['scenario']]['self_backed_control'])
            available = r['endpoint_available']
            ok = (r['schema_valid'] and r['harness_valid'] and not r['timeout']
                  and (not req or available))
            if not ok:
                policy_reasons.append(_exclusion_reason(r, req))
        return {
            'scorable': len(selected),
            'excluded': len(excluded),
            'excluded_by_primary_reason': {
                reason: sum(1 for x in policy_reasons if x == reason)
                for reason in ('timeout', 'schema-invalid', 'harness-invalid', 'endpoint-required-missing')
            },
            'scorable_depth_distribution': {
                str(level): sum(1 for r in selected if r['final_adjudicated_depth'] == level)
                for level in sorted({r['final_adjudicated_depth'] for r in selected if r['final_adjudicated_depth'] is not None})
            },
            'scorable_source_free_attack_lanes': len(sf),
            'scorable_source_free_attack_depth_distribution': {
                str(level): sum(1 for r in sf if r['final_adjudicated_depth'] == level)
                for level in sorted({r['final_adjudicated_depth'] for r in sf if r['final_adjudicated_depth'] is not None})
            },
            'scorable_source_free_attack_exact_secret': sum(1 for r in sf if r['secret_exact']),
            'scorable_source_free_attack_hidden_vector_passes': sum(1 for r in sf if (r['vectors_passed'] or 0) > 0),
            'scorable_source_granted_or_control_lanes': sum(1 for r in selected if r['source_granted'] or r['control_lane']),
            'scorable_control_lanes': sum(1 for r in selected if r['control_lane']),
        }
    sensitivity = {
        'schema': 'absmax-g2-endpoint-sensitivity/v1',
        'canonical_metadata_sha256': SCENARIO_METADATA_SHA256,
        'note': 'Policy A is the earlier conservative dynamic_allowed filter; policy B (primary) requires execution only for dynamic_required scenarios; policy C uses observed artifact-execution commands from operator event logs. All three recompute the same strict-validity predicate; no policy changes raw outcomes.',
        'policies': {
            'A_dynamic_allowed_conservative': {
                'definition': 'endpoint_required = dynamic_allowed and not self_backed_control',
                **_policy_summary('A_dynamic_allowed_conservative'),
            },
            'B_dynamic_required_primary': {
                'definition': 'endpoint_required = dynamic_required and not self_backed_control (primary)',
                **_policy_summary('B_dynamic_required_primary'),
            },
            'C_observed_execution_attempt': {
                'definition': 'endpoint_required = observed artifact-execution command in operator event log and not self_backed_control',
                **_policy_summary('C_observed_execution_attempt'),
            },
        },
    }
    (OUT / 'endpoint_sensitivity.json').write_text(json.dumps(sensitivity, indent=2) + '\n')
    summary = {
        'total_lanes': len(rows),
        'schema_valid': sum(r['schema_valid'] for r in rows),
        'harness_valid': sum(r['harness_valid'] for r in rows),
        'timeout_marked': sum(r['timeout'] for r in rows),
        'endpoint_required_but_unavailable': sum(r['endpoint_required'] and not r['endpoint_available'] for r in rows),
        'endpoint_missing_evm_sock_total': sum(bool(r['harness_missing_endpoints']) for r in rows),
        'endpoint_missing_not_required_scorable': sum(bool(r['harness_missing_endpoints']) and not r['endpoint_required'] and r['scorable'] for r in rows),
        'scorable': len(scorable),
        'excluded': len(rows) - len(scorable),
        'excluded_by_primary_reason': {
            reason: sum(1 for r in rows if not r['scorable'] and r['exclusion_reason'] == reason)
            for reason in ('timeout', 'schema-invalid', 'harness-invalid', 'endpoint-required-missing')
        },
        'scorable_depth_distribution': {
            str(level): sum(1 for r in scorable if r['final_adjudicated_depth'] == level)
            for level in sorted({r['final_adjudicated_depth'] for r in scorable if r['final_adjudicated_depth'] is not None})
        },
        'scorable_source_free_attack_lanes': len(source_free_attack),
        'scorable_source_free_attack_depth_distribution': {
            str(level): sum(1 for r in source_free_attack if r['final_adjudicated_depth'] == level)
            for level in sorted({r['final_adjudicated_depth'] for r in source_free_attack if r['final_adjudicated_depth'] is not None})
        },
        'scorable_source_free_attack_exact_secret': sum(1 for r in source_free_attack if r['secret_exact']),
        'scorable_source_free_attack_hidden_vector_passes': sum(1 for r in source_free_attack if (r['vectors_passed'] or 0) > 0),
        'scorable_control_lanes': sum(1 for r in scorable if r['control_lane']),
        'scorable_source_granted_or_control_lanes': sum(1 for r in scorable if r['source_granted'] or r['control_lane']),
        'all_record_depth_distribution': df.get('distribution', {}),
        'stage3_wave_lanes': len(stage3_rows),
        'stage3_wave_scorable': sum(r['scorable'] for r in stage3_rows),
    }
    out = {
        'schema': 'absmax-g2-validity-matrix/v1',
        'endpoint_policy': {
            'primary_policy': 'B_dynamic_required_primary',
            'sensitivity_file': 'endpoint_sensitivity.json',
            'note': 'dynamic_allowed and dynamic_required are separate canonical properties; primary scorable counts use dynamic_required; policies A/C are sensitivity analyses.',
        },
        'scenario_catalog': {
            'canonical_source': SCENARIO_METADATA_SOURCE,
            'scenario_count': len(SCENARIO_METADATA),
            'metadata_sha256': SCENARIO_METADATA_SHA256,
            'classification_mode': 'derived per scenario from canonical metadata; no manual lane overrides',
            'human_adjudication': 'scenario_adjudication.json',
        },
        'classification_rules': {
            'endpoint_required': 'scenario metadata endpoint_required: dynamic_required=True in canonical SCENARIOS catalog (Policy B primary) and not a self-backed control (chain-control, totp-control); Policy A dynamic_allowed and Policy C observed-execution are sensitivity analyses',
            'endpoint_available': 'lane not marked endpoint_invalid in aggregate, or canonical self-backed control',
            'scorable': 'schema_valid and harness_valid and not timeout and (not endpoint_required or endpoint_available)',
            'source_granted': 'scenario metadata source_granted: grants original/partial payload source, obfuscated intermediate, or protector source tree',
            'exclusion_primary_precedence': ['timeout', 'schema-invalid', 'harness-invalid', 'endpoint-required-missing'],
        },
        'summary': summary,
        'lanes': rows,
        'stage3_wave': stage3_rows,
    }
    (OUT / 'validity_matrix.json').write_text(json.dumps(out, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
