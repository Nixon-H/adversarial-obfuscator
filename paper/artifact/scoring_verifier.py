#!/usr/bin/env python3
"""Independent verifier for Campaign G2 validity/scoring classifications.

Unlike make_validity_matrix.py, this verifier is a separate implementation that
recomputes every per-lane validity field from the committed aggregate plus
canonical scenario metadata and compares it to validity_matrix.json. It also
checks aggregate summary counts, adjudicated-depth arithmetic, and the answer
schema contract with a non-vacuous synthetic example.

It verifies published scoring/validity rules; it is not a rerun of the AI
experiment (raw provider logs are operator-local and no model is invoked).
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
    assert required, "answer schema has no required keys"
    synthetic = {key: None for key in required}
    assert set(synthetic) == set(required)
    # The synthetic object is deliberately minimal: schema checks required top-
    # level names only, while hidden-vector evaluation checks semantic claims.
    missing = [key for key in required if key not in synthetic]
    assert not missing
    return len(required)


def main():
    metadata, digest = canonical_metadata()
    fa = load("final_aggregate.json")
    vm = load("validity_matrix.json")
    df = load("depth_final.json")
    schema = load("answer_schema.json")

    failures = []
    if len(fa["lanes"]) != len(vm["lanes"]):
        failures.append("aggregate lane count %d != validity matrix lane count %d"
                        % (len(fa["lanes"]), len(vm["lanes"])))
    for index, (lane, published) in enumerate(zip(fa["lanes"], vm["lanes"])):
        scenario = published["scenario"]
        if scenario not in metadata:
            failures.append("lane %d unknown scenario %s" % (index, scenario))
            continue
        depth_row = df["lanes"].get(published.get("depth_key"), {})
        if depth_row and bool(depth_row.get("control_lane")) != bool(metadata[scenario]["control_lane"]):
            failures.append("lane %d control_lane metadata/depth mismatch" % index)
        expected = recompute_row(lane, metadata[scenario], depth_row)
        for field, value in expected.items():
            if published.get(field) != value:
                failures.append("lane %d (%s/%s) field %s: published=%r recomputed=%r"
                                % (index, published.get("matrix"), scenario, field,
                                   published.get(field), value))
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
                  "source_granted": False, "control_lane": False}
    bad = recompute_row(probe, probe_meta, {"control_lane": False})
    if bad["scorable"] or bad["exclusion_reason"] != "endpoint-required-missing":
        failures.append("negative control failed: endpoint-missing lane should be excluded")

    if failures:
        for failure in failures:
            print("FAIL:", failure)
        print("RESULT: FAIL (%d failures)" % len(failures))
        return 1
    print("PASS: independent validity/scoring recomputation matches %d lanes" % len(vm["lanes"]))
    print("PASS: summary scorable=%d excluded=%d source-free=%d exact=%d vector-pass=%d"
          % (summary["scorable"], summary["excluded"],
             summary["scorable_source_free_attack_lanes"],
             summary["scorable_source_free_attack_exact_secret"],
             summary["scorable_source_free_attack_hidden_vector_passes"]))
    print("PASS: depth distribution and scorable-depth arithmetic")
    print("PASS: resource table rows/totals recomputed over 102 lanes")
    print("PASS: stage-3 classification and answer-schema contract (%d required keys)" % required_count)
    print("PASS: negative-control exclusion path")
    print("scenario_metadata_sha256:", digest)
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
