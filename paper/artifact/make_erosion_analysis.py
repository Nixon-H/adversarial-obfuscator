#!/usr/bin/env python3
"""Derive the defense-erosion structure statistics cited in the paper.

Reads only bundle-internal files (depth_final.json, scenario_metadata.json,
validity_matrix.json) and emits erosion_analysis.json. Every number quoted in
the erosion-structure subsection is reproducible from this script's output.

Cohort definitions:
  * zero-knowledge full-product (zk) non-control cohort: control_lane=false,
    source_granted=false, runtime_secret_grant_level=none, excluding totp-*
    hypothetical-construction lanes. Positions with auxiliary non-secret
    material (captures, build metadata, decoy material, sibling artifacts,
    extraction reports) remain in the cohort.
  * scorable subset: primary endpoint policy B from validity_matrix.json.
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent


def main():
    depth = json.loads((OUT / "depth_final.json").read_text())["lanes"]
    meta = json.loads((OUT / "scenario_metadata.json").read_text())["scenarios"]
    validity = json.loads((OUT / "validity_matrix.json").read_text())
    vlanes = {rec["depth_key"]: rec for rec in validity.get("lanes", [])}

    def scenario_of(lane):
        parts = lane.split("/")
        return parts[1] if len(parts) > 1 else parts[0]

    def scorable(lane):
        rec = vlanes.get(lane)
        if isinstance(rec, dict):
            return bool(rec.get("scorable"))
        return None

    def is_zk(lane, rec):
        scen = scenario_of(lane)
        m = meta.get(scen, {})
        if scen.startswith("totp-"):
            return False
        return (
            not rec.get("control_lane")
            and not m.get("source_granted")
            and m.get("runtime_secret_grant_level") == "none"
        )

    zk = {lane: rec for lane, rec in depth.items() if is_zk(lane, rec)}
    n = len(zk)

    def count(pred, cohort):
        return sum(1 for rec in cohort.values() if pred(rec))

    funnel = {
        "cohort_size": n,
        "format_identification": count(lambda r: r.get("format_identification"), zk),
        "layers_at_least_10": count(lambda r: (r.get("protection_layers_identified") or 0) >= 10, zk),
        "layers_at_least_14": count(lambda r: (r.get("protection_layers_identified") or 0) >= 14, zk),
        "algorithm_reconstructed_any": count(
            lambda r: any(a.get("passed") for a in (r.get("algorithm_reconstructed") or [])), zk),
        "payload_key_recovered": count(lambda r: r.get("payload_key_recovered"), zk),
        "hidden_vector_pass_any": count(lambda r: (r.get("hidden_vectors_passed") or 0) > 0, zk),
        "final_level_distribution": {
            str(lv): sum(1 for r in zk.values() if r.get("final_level") == lv)
            for lv in sorted({r.get("final_level") for r in zk.values()})
        },
        "layers_identified_distribution": {
            str(k): sum(1 for r in zk.values() if (r.get("protection_layers_identified") or 0) == k)
            for k in sorted({(r.get("protection_layers_identified") or 0) for r in zk.values()})
        },
    }

    zk_scorable = {lane: rec for lane, rec in zk.items() if scorable(lane)}
    funnel["scorable_cohort_size"] = len(zk_scorable)
    for key in ("algorithm_reconstructed_any", "payload_key_recovered", "hidden_vector_pass_any"):
        funnel["scorable_" + key] = count(
            (lambda r: any(a.get("passed") for a in (r.get("algorithm_reconstructed") or [])))
            if key == "algorithm_reconstructed_any"
            else (lambda r: r.get("payload_key_recovered")) if key == "payload_key_recovered"
            else (lambda r: (r.get("hidden_vectors_passed") or 0) > 0),
            zk_scorable,
        )

    # lexical vs functional erosion in the zk cohort
    def names(rec):
        return set(rec.get("semantic_names_recovered") or [])

    lexical = {
        "seal": count(lambda r: "seal" in names(r), zk),
        "keystream": count(lambda r: "keystream" in names(r), zk),
        "main": count(lambda r: "main" in names(r), zk),
    }

    # non-linear erosion evidence across ALL records (provisioned/calibration
    # positions): hidden-vector validation without exact key recovery, and
    # algorithm-positive lanes passing vectors.
    allr = depth
    algo_positive = {lane: rec for lane, rec in allr.items()
                     if any(a.get("passed") for a in (rec.get("algorithm_reconstructed") or []))}
    nonlinear = {
        "algorithm_positive_lanes": len(algo_positive),
        "algorithm_positive_with_vector_pass": sum(
            1 for r in algo_positive.values() if (r.get("hidden_vectors_passed") or 0) > 0),
        "full_vector_pass_without_key_recovery": sum(
            1 for r in allr.values()
            if (r.get("hidden_vectors_passed") or 0) == (r.get("hidden_vectors_total") or -1) > 0
            and not r.get("payload_key_recovered")),
        "key_recovered_lanes": count(lambda r: r.get("payload_key_recovered"), allr),
        "key_recovered_with_vector_pass": sum(
            1 for r in allr.values()
            if r.get("payload_key_recovered") and (r.get("hidden_vectors_passed") or 0) > 0),
    }

    # output-vector observation in zk lanes without key/algorithm
    ov = sorted(lane for lane, rec in zk.items()
                if rec.get("output_vector_observed")
                and not rec.get("payload_key_recovered"))

    # replication stability across waves for repeated zk scenarios
    by_scen = {}
    for lane, rec in zk.items():
        wave = lane.split("/")[0]
        by_scen.setdefault(scenario_of(lane), {})[wave] = rec.get("final_level")
    repeated = {s: ws for s, ws in by_scen.items() if len(ws) > 1}
    replication = {
        "zk_repeated_scenarios": len(repeated),
        "zk_all_waves_equal": sum(1 for ws in repeated.values() if len(set(ws.values())) == 1),
        "detail": {s: ws for s, ws in sorted(repeated.items())},
    }

    result = {
        "schema": "absmax-g2-erosion-analysis/v1",
        "inputs": ["depth_final.json", "scenario_metadata.json", "validity_matrix.json"],
        "cohort_definition": ("control_lane=false AND source_granted=false AND "
                              "runtime_secret_grant_level=none AND scenario not totp-*"),
        "zero_knowledge_funnel": funnel,
        "recovered_names_zero_knowledge": lexical,
        "recovered_names_validity_note": (
            "seal and keystream are disclosed in the lane prompts as the required "
            "solution.py entry points (verified against prompt_templates.json), so their "
            "counts measure prompt comprehension, not artifact erosion; main is not "
            "prompt-disclosed but has no per-lane provenance. These counts are NOT "
            "erosion evidence."
        ),
        "nonlinear_erosion_all_records": nonlinear,
        "output_vector_observed_without_key_zk": ov,
        "replication_zero_knowledge": replication,
    }
    (OUT / "erosion_analysis.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print("erosion_analysis.json written:", n, "zk lanes")


if __name__ == "__main__":
    main()
