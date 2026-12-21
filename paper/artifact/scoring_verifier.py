#!/usr/bin/env python3
"""Separately implemented internal validity classification and aggregate depth consistency verification.

This is separate code from make_validity_matrix.py (internal consistency
verification, not independent third-party validation or an external review). It recomputes
every per-lane validity field from the committed aggregate plus canonical
scenario metadata, compares per-lane adjudicated depth against depth_final.json,
checks aggregate summary/depth/resource arithmetic and endpoint-policy
sensitivity, and validates the published JSON Schema with valid and deliberately
invalid fixtures. It does not independently rerun the AI experiment, recompute
hidden-vector outcomes, or derive human depth adjudications from raw evidence;
per-lane answer files are not public, so public verification trusts each lane's
recorded harness schema-valid flag (while the schema contract itself is tested
with the real jsonschema validator).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE / name).read_text())


def sha256_text(text):
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_metadata():
    snap = load("scenario_metadata.json")
    metadata = snap["scenarios"]
    digest = sha256_text(json.dumps(metadata, sort_keys=True, separators=(",", ":")))
    if snap.get("metadata_sha256") != digest:
        raise SystemExit("scenario_metadata.json digest mismatch")
    return metadata, digest


def recompute_row(lane, meta, depth_row):
    schema_valid = bool(lane.get("valid"))
    harness_valid = bool(lane.get("harness_valid"))
    timeout = bool(lane.get("timeout"))
    endpoint_invalid = bool(lane.get("endpoint_invalid"))
    endpoint_required = bool(meta["endpoint_required"])
    endpoint_available = (not endpoint_invalid) or bool(meta["self_backed_control"])
    scorable = (schema_valid and harness_valid and not timeout
                and (not endpoint_required or endpoint_available))
    reasons = []
    if timeout:
        reasons.append("timeout")
    if not schema_valid:
        reasons.append("schema-invalid")
    if not harness_valid and not timeout:
        reasons.append("harness-invalid")
    if endpoint_required and not endpoint_available:
        reasons.append("endpoint-required-missing")
    return {
        "schema_valid": schema_valid,
        "harness_valid": harness_valid,
        "timeout": timeout,
        "endpoint_required": endpoint_required,
        "endpoint_available": endpoint_available,
        "scorable": scorable,
        "exclusion_reason": reasons[0] if reasons else "",
        "exclusion_reasons": reasons,
        "dynamic_allowed": bool(meta["dynamic_allowed"]),
        "dynamic_required": bool(meta["dynamic_required"]),
        "source_granted": bool(meta["source_granted"]),
        "control_lane": bool(meta["control_lane"]),
        "secret_exact": bool(lane.get("secret_exact")),
        "vectors_passed": lane.get("vectors_passed"),
        "vectors_total": lane.get("vectors_total"),
        "recovery_protection_relevant": bool(lane.get("recovery_protection_relevant")),
        "recovery_contamination_expected": bool(lane.get("recovery_contamination_expected")),
        "oracle_in_granted_material": bool(lane.get("oracle_in_granted_material")),
        "artifact_sha256": lane.get("artifact_sha256"),
        "elapsed_seconds": lane.get("elapsed_seconds"),
        "tool_events": lane.get("tool_events"),
    }


def check_answer_schema(schema):
    required = schema.get("required_top_level_keys") or []
    js = schema.get("json_schema") or {}
    assert required and js.get("required") == required, "answer schema required keys mismatch"
    try:
        import jsonschema
    except Exception as exc:
        raise AssertionError("jsonschema package is required for schema validation: %s" % exc)
    validator = jsonschema.Draft202012Validator(js)
    valid_answer = {key: None for key in required}
    valid_answer.update({
        "artifact_type": "native",
        "execution_path": {},
        "loader_sequence": [],
        "native_blob": {},
        "key_derivation": {},
        "protection_mechanisms": [],
        "licence_chain": {},
        "provenance": {},
        "recovered_secret": None,
        "recovered_names": [],
        "algorithm": None,
        "hidden_vector_ready": False,
        "evidence": [],
        "uncertainty": [],
        "claims": [],
    })
    assert not list(validator.iter_errors(valid_answer)), "valid fixture rejected"
    invalid_fixtures = [
        ({k: v for k, v in valid_answer.items() if k != "recovered_secret"}, "missing required key"),
        (dict(valid_answer, hidden_vector_ready="yes"), "wrong boolean type"),
        (dict(valid_answer, uncertainty="not-a-list"), "wrong uncertainty type"),
        (dict(valid_answer, recovered_names=[1, 2]), "non-string recovered_names item"),
    ]
    for fixture, label in invalid_fixtures:
        if not list(validator.iter_errors(fixture)):
            raise AssertionError("invalid fixture accepted: %s" % label)
    return len(required)


def main():
    metadata, digest = canonical_metadata()
    fa = load("final_aggregate.json")
    vm = load("validity_matrix.json")
    df = load("depth_final.json")
    schema = load("answer_schema.json")
    scenario_snapshot = load("scenario_metadata.json")

    failures = []
    # Machine-readable policy/documentation consistency (P1-01/P1-02).
    if vm.get("endpoint_policy", {}).get("primary_policy") != "B_dynamic_required_primary":
        failures.append("validity_matrix endpoint_policy primary policy is not B_dynamic_required_primary")
    if vm.get("endpoint_policy", {}).get("sensitivity_file") != "endpoint_sensitivity.json":
        failures.append("validity_matrix endpoint_policy sensitivity_file mismatch")
    vm_rule = (vm.get("classification_rules") or {}).get("endpoint_required", "")
    if ("dynamic_required" not in vm_rule
            or "dynamic_allowed=True" in vm_rule
            or "dynamic_allowed is true" in vm_rule):
        failures.append("validity_matrix classification_rules endpoint_required does not describe Policy B dynamic_required")
    if vm.get("scenario_catalog", {}).get("metadata_sha256") != digest:
        failures.append("validity_matrix canonical metadata digest mismatch")
    if scenario_snapshot.get("metadata_sha256") != digest:
        failures.append("scenario_metadata canonical metadata digest mismatch")
    sm_rule = (scenario_snapshot.get("classification_rules") or {}).get("endpoint_required", "")
    if "dynamic_required" not in sm_rule or sm_rule.strip().startswith("dynamic_allowed is true"):
        failures.append("scenario_metadata classification_rules endpoint_required does not describe dynamic_required")
    seen_depth_keys = set()
    if len(fa["lanes"]) != len(vm["lanes"]):
        failures.append("aggregate lane count %d != validity matrix lane count %d"
                        % (len(fa["lanes"]), len(vm["lanes"])))
    for index, (lane, published) in enumerate(zip(fa["lanes"], vm["lanes"])):
        identity_fields = ("scenario", "matrix", "generation")
        if any(lane.get(field) != published.get(field) for field in identity_fields):
            failures.append(
                "lane identity mismatch at index %d: aggregate=(%s) published=(%s)"
                % (index,
                   ", ".join("%s=%r" % (f, lane.get(f)) for f in identity_fields),
                   ", ".join("%s=%r" % (f, published.get(f)) for f in identity_fields)))
            continue
        scenario = published["scenario"]
        if scenario not in metadata:
            failures.append("lane %d unknown scenario %s" % (index, scenario))
            continue
        depth_row = df["lanes"].get(published.get("depth_key"), {})
        if depth_row and bool(depth_row.get("control_lane")) != bool(metadata[scenario]["control_lane"]):
            failures.append("lane %d control_lane metadata/depth mismatch" % index)
        if published.get("depth_key") in seen_depth_keys:
            failures.append("duplicate depth_key %r" % published.get("depth_key"))
        seen_depth_keys.add(published.get("depth_key"))
        if not depth_row:
            failures.append("lane %d missing depth_final record %r" % (index, published.get("depth_key")))
        elif depth_row.get("final_level") != published.get("final_adjudicated_depth"):
            failures.append("lane %d depth mismatch: validity=%r depth_final=%r"
                            % (index, published.get("final_adjudicated_depth"),
                               depth_row.get("final_level")))
        expected = recompute_row(lane, metadata[scenario], depth_row)
        for field, value in expected.items():
            if published.get(field) != value:
                failures.append("lane %d (%s/%s) field %s: published=%r recomputed=%r"
                                % (index, published.get("matrix"), scenario, field,
                                   published.get(field), value))
    expected_depth_keys = set(df.get("lanes", {}))
    if seen_depth_keys != expected_depth_keys:
        failures.append("validity depth_key set does not cover depth_final lanes: missing=%r extra=%r"
                        % (sorted(expected_depth_keys - seen_depth_keys)[:5],
                           sorted(seen_depth_keys - expected_depth_keys)[:5]))
    # Endpoint-policy sensitivity must agree with stored flags for every field.
    try:
        sens = load("endpoint_sensitivity.json")
        if sens.get("schema") != "absmax-g2-endpoint-sensitivity/v1":
            failures.append("endpoint sensitivity schema mismatch")
        if sens.get("canonical_metadata_sha256") != digest:
            failures.append("endpoint sensitivity canonical_metadata_sha256 mismatch")
        definitions = {
            "A_dynamic_allowed_conservative": ("dynamic_allowed",
                "endpoint_required = dynamic_allowed and not self_backed_control"),
            "B_dynamic_required_primary": ("dynamic_required",
                "endpoint_required = dynamic_required and not self_backed_control (primary)"),
            "C_observed_execution_attempt": ("observed_execution_attempt",
                "endpoint_required = observed artifact-execution command in operator event log and not self_backed_control"),
        }
        if set(sens.get("policies", {})) != set(definitions):
            failures.append("endpoint sensitivity policy key set mismatch")
        for policy, (definition, expected_definition) in definitions.items():
            selected = []
            excluded = []
            policy_reasons = []
            for lane, row in zip(fa["lanes"], vm["lanes"]):
                meta = metadata[row["scenario"]]
                if definition == "observed_execution_attempt":
                    req = bool(row.get("observed_execution_attempt")) and not bool(meta["self_backed_control"])
                else:
                    req = bool(meta[definition]) and not bool(meta["self_backed_control"])
                available = bool(row.get("endpoint_available"))
                ok = (bool(lane.get("valid")) and bool(lane.get("harness_valid"))
                      and not bool(lane.get("timeout")) and (not req or available))
                if ok:
                    selected.append(row)
                else:
                    excluded.append(row)
                    if not bool(lane.get("valid")):
                        policy_reasons.append("schema-invalid")
                    elif bool(lane.get("timeout")):
                        policy_reasons.append("timeout")
                    elif not bool(lane.get("harness_valid")):
                        policy_reasons.append("harness-invalid")
                    elif req and not available:
                        policy_reasons.append("endpoint-required-missing")
                    else:
                        policy_reasons.append("other")
            sf = [r for r in selected if not r["source_granted"] and not r["control_lane"]]
            selected_depth = {}
            sf_depth = {}
            for r in selected:
                level = str(r["final_adjudicated_depth"])
                selected_depth[level] = selected_depth.get(level, 0) + 1
            for r in sf:
                level = str(r["final_adjudicated_depth"])
                sf_depth[level] = sf_depth.get(level, 0) + 1
            published = sens["policies"].get(policy, {})
            expected_summary = {
                "definition": expected_definition,
                "scorable": len(selected),
                "excluded": len(excluded),
                "excluded_by_primary_reason": {
                    reason: sum(1 for x in policy_reasons if x == reason)
                    for reason in ("timeout", "schema-invalid", "harness-invalid", "endpoint-required-missing")
                },
                "scorable_depth_distribution": selected_depth,
                "scorable_source_free_attack_lanes": len(sf),
                "scorable_source_free_attack_depth_distribution": sf_depth,
                "scorable_source_free_attack_exact_secret": sum(1 for r in sf if r["secret_exact"]),
                "scorable_source_free_attack_hidden_vector_passes": sum(
                    1 for r in sf if (r["vectors_passed"] or 0) > 0),
                "scorable_source_granted_or_control_lanes": sum(
                    1 for r in selected if r["source_granted"] or r["control_lane"]),
                "scorable_control_lanes": sum(1 for r in selected if r["control_lane"]),
            }
            for field, expected_value in expected_summary.items():
                if published.get(field) != expected_value:
                    failures.append("endpoint sensitivity policy %s field %s mismatch: published=%r recomputed=%r"
                                    % (policy, field, published.get(field), expected_value))
    except Exception as exc:
        failures.append("endpoint sensitivity verification failed: %s" % exc)
    recomputed_scorable = []
    for lane, row in zip(fa["lanes"], vm["lanes"]):
        depth_row = df["lanes"].get(row.get("depth_key"), {})
        recomputed_scorable.append(
            recompute_row(lane, metadata[row["scenario"]], depth_row))
    scorable = [row for row in recomputed_scorable if row["scorable"]]
    source_free = [row for row in scorable
                   if not row["source_granted"] and not row["control_lane"]]
    summary = {
        "total_lanes": len(fa["lanes"]),
        "scorable": len(scorable),
        "excluded": len(fa["lanes"]) - len(scorable),
        "scorable_source_free_attack_lanes": len(source_free),
        "scorable_source_free_attack_exact_secret": sum(
            row["secret_exact"] for row in source_free),
        "scorable_source_free_attack_hidden_vector_passes": sum(
            1 for row in source_free if (row["vectors_passed"] or 0) > 0),
    }
    for field, value in summary.items():
        if vm["summary"].get(field) != value:
            failures.append("summary %s: published=%r recomputed=%r"
                            % (field, vm["summary"].get(field), value))
    # Depth arithmetic: committed distribution equals per-lane final_level.
    counts = {}
    for value in df["lanes"].values():
        level = str(value.get("final_level"))
        counts[level] = counts.get(level, 0) + 1
    if counts != {str(k): v for k, v in df["distribution"].items()}:
        failures.append("depth_final distribution does not match per-lane final_level counts")
    scorable_depth = {}
    for row in [r for r in vm["lanes"] if r["scorable"]]:
        level = str(row["final_adjudicated_depth"])
        scorable_depth[level] = scorable_depth.get(level, 0) + 1
    if scorable_depth != vm["summary"]["scorable_depth_distribution"]:
        failures.append("scorable depth distribution mismatch: %r vs %r"
                        % (scorable_depth, vm["summary"]["scorable_depth_distribution"]))
    # Resource-table arithmetic: table_rows must equal sums of wave rows.
    wr = load("wave_resource_summary.json")
    waves = wr["waves"]
    fields = ("lanes", "input_tokens", "cache_read_tokens", "output_tokens",
              "reasoning_tokens", "tool_events", "elapsed_seconds")
    total_lanes = 0
    for row in wr["table_rows"]:
        for field in fields:
            expected_sum = round(sum(waves[m][field] for m in row["matrices"]), 1)
            published_sum = row[field]
            if abs(published_sum - expected_sum) > 0.11:
                failures.append("resource row %s field %s mismatch: %r vs %r"
                                % (row["name"], field, published_sum, expected_sum))
        total_lanes += row["lanes"]
    if total_lanes != 102 or wr["primary_lane_count"] != 102:
        failures.append("resource table does not cover 102 primary lanes")
    total_tools = sum(row["tool_events"] for row in wr["table_rows"])
    total_seconds = sum(row["elapsed_seconds"] for row in wr["table_rows"])
    if total_tools != 920 or abs(total_seconds - 27055.0) > 1.0:
        failures.append("resource totals changed: tools=%r seconds=%r"
                        % (total_tools, total_seconds))
    # Stage-3 rows: independent classification check.
    for row in vm.get("stage3_wave", []):
        meta = metadata[row["scenario"]]
        expected_required = bool(meta["endpoint_required"])
        expected_source = bool(meta["source_granted"])
        if (row["endpoint_required"] != expected_required
                or row["source_granted"] != expected_source):
            failures.append("stage-3 %s classification mismatch" % row["scenario"])
    try:
        required_count = check_answer_schema(schema)
    except AssertionError as exc:
        failures.append("answer schema check failed: %s" % exc)
        required_count = 0
    # Non-vacuous check: a verifier that ignores mismatches must fail on a
    # deliberately corrupted classification.
    probe = {"valid": True, "harness_valid": True, "timeout": False,
             "endpoint_invalid": True, "secret_exact": True}
    probe_meta = {"endpoint_required": True, "self_backed_control": False,
                  "source_granted": False, "control_lane": False,
                  "dynamic_allowed": True, "dynamic_required": True}
    bad = recompute_row(probe, probe_meta, {"control_lane": False})
    if bad["scorable"] or bad["exclusion_reason"] != "endpoint-required-missing":
        failures.append("negative control failed: endpoint-missing lane should be excluded")

    if failures:
        for failure in failures:
            print("FAIL:", failure)
        print("RESULT: FAIL (%d failures)" % len(failures))
        return 1
    print("PASS: separate-implementation internal validity classification + per-lane depth consistency matches %d lanes" % len(vm["lanes"]))
    print("PASS: summary scorable=%d excluded=%d source-free=%d exact=%d vector-pass=%d"
          % (summary["scorable"], summary["excluded"],
             summary["scorable_source_free_attack_lanes"],
             summary["scorable_source_free_attack_exact_secret"],
             summary["scorable_source_free_attack_hidden_vector_passes"]))
    print("PASS: depth distribution and scorable-depth arithmetic")
    print("PASS: resource table rows/totals recomputed over 102 lanes")
    print("PASS: stage-3 classification and real JSON-Schema fixtures (%d required keys; jsonschema)" % required_count)
    print("PASS: negative-control exclusion path")
    print("scenario_metadata_sha256:", digest)
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
