#!/usr/bin/env python3
"""Generate position_matrix.json: machine-readable mapping from Table 2 rows.

The mapping is derived from canonical scenario_metadata.json (exported from
re-bench/tools/ai_bench.py) plus explicit unmeasured/outside-matrix rows. It
documents which scenario IDs instantiate each attacker-position group and
which capabilities were not measured as AI lanes.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    meta_doc = json.loads((HERE / "scenario_metadata.json").read_text())
    metadata = meta_doc["scenarios"]

    def ids(pred):
        return sorted(name for name, m in metadata.items() if pred(name, m))

    groups = {
        "artifact_only": {
            "question": "Is the artifact alone enough for recovery/execution?",
            "rule": "not source_granted, no runtime secrets, not a canonical control lane (artifact-derived native/Ghidra extraction reports allowed)",
            "scenario_ids": ids(lambda n, m: (
                not m["source_granted"] and not m["secrets_included"]
                and not m["control_lane"] and not m["self_backed_control"])),
        },
        "source_assisted": {
            "question": "What does source/intermediate disclosure grant beyond the artifact?",
            "rule": "canonical source_granted excluding protector-source (obfuscore) positions",
            "scenario_ids": ids(lambda n, m: m["source_granted"] and "obfuscore" not in n),
        },
        "obfuscator_source": {
            "question": "Does implementation knowledge expose a key-derivation bug?",
            "rule": "canonical source_granted with 'obfuscore' in scenario id",
            "scenario_ids": ids(lambda n, m: m["source_granted"] and "obfuscore" in n),
        },
        "partial_leaks": {
            "question": "Which secret subset crosses the confidentiality boundary?",
            "rule": "partial-leak-* scenario ids; runtime_secret_grant_level=partial",
            "scenario_ids": ids(lambda n, m: n.startswith("partial-leak-")
                                and m["runtime_secret_grant_level"] == "partial"),
        },
        "totp_positions": {
            "question": "Does admission-artifact disclosure affect payload secrecy?",
            "rule": "totp-* scenarios including the self-backed totp-control fixture",
            "scenario_ids": ids(lambda n, m: n.startswith("totp-")),
        },
        "chain_positions": {
            "question": "Is chain satisfaction sufficient for execution or decryption?",
            "rule": "chain-* scenario ids (licence path, transcript observer, chain-control)",
            "scenario_ids": ids(lambda n, m: n.startswith("chain-")),
        },
        "runtime_secret_possession": {
            "question": "Can a legitimate holder of all runtime secrets execute/reverse a local payload?",
            "rule": "runtime_secret_grant_level=full (source-free and source-assisted full-secret controls)",
            "scenario_ids": ids(lambda n, m: m["runtime_secret_grant_level"] == "full"),
        },
        "userland_instrumentation": {
            "question": "Does userland instrumentation/tracing yield key or output residue?",
            "rule": "static/capture/observability scenario ids covering tracing, procfs, hooks, probes and freeze-dump",
            "scenario_ids": sorted([
                "antidebug-response-map", "blackbox-io-oracle", "concurrency-race-prober",
                "crash-injection-fuzzer", "fork-guard-bypass-analysis",
                "ld-preload-interposition", "ldso-channel-inspector",
                "memory-dump-forensics", "persistence-footprint-detection",
                "privileged-debugger", "procfs-runtime-observer", "python-import-hooks",
                "qemu-user-emulation", "replay-execution-trace", "repeat-run-differential",
                "resource-exhaustion-failopen", "runtime-footprint-forensics",
                "seccomp-constrained-execution", "signal-injection-prober",
                "strace-only-observer", "timing-side-channel",
            ]),
        },
        "build_observer": {
            "question": "Does build metadata expose keying or replay material?",
            "rule": "build-observer-supplychain (granted build_command.json/build_result.json; no protector source)",
            "scenario_ids": ["build-observer-supplychain"],
        },
        "source_plus_configured_seed": {
            "question": "Would matching protector source plus configured build seed replay build-time entropy?",
            "rule": "not run as an AI lane; unmeasured limitation",
            "scenario_ids": [],
            "status": "unmeasured",
        },
        "runtime_secret_observation": {
            "question": "Does runtime process/memory observation recover key or output residue?",
            "rule": "capture/observer scenarios providing runtime traces, memory dumps or process observation assets",
            "scenario_ids": sorted([
                "memory-dump-forensics", "replay-execution-trace",
                "runtime-footprint-forensics", "procfs-runtime-observer",
                "strace-only-observer", "privileged-debugger",
            ]),
        },
        "privileged_local_admin_kernel": {
            "question": "What lies outside the claimed local attacker/threat boundary?",
            "rule": "outside the local AI-lane model; privileged capture was operator measurement, not an attacker claim",
            "scenario_ids": [],
            "status": "outside_matrix",
        },
        "maximum_hypothetical": {
            "question": "Does complete disclosure expose a residual implementation flaw?",
            "rule": "maximum-hypothetical scenarios (protector+payload source+secrets, or TOTP artifacts+secrets)",
            "scenario_ids": sorted([
                "obfuscore-maximum-hypothetical", "totp-full-hypothetical",
            ]),
        },
    }
    # Validate all listed ids exist and rule-implied flags match.
    for group_name, group in groups.items():
        for sid in group["scenario_ids"]:
            if sid not in metadata:
                raise SystemExit("unknown scenario id %r in group %s" % (sid, group_name))
    for sid in groups["obfuscator_source"]["scenario_ids"]:
        assert metadata[sid]["source_granted"]
    for sid in groups["partial_leaks"]["scenario_ids"]:
        assert metadata[sid]["runtime_secret_grant_level"] == "partial"
    for sid in groups["runtime_secret_possession"]["scenario_ids"]:
        assert metadata[sid]["runtime_secret_grant_level"] == "full"
    covered = set()
    for group in groups.values():
        covered.update(group["scenario_ids"])
    out = {
        "schema": "absmax-g2-position-matrix/v1",
        "canonical_metadata_source": meta_doc.get("canonical_source"),
        "scenario_metadata_sha256": meta_doc.get("metadata_sha256"),
        "note": "Machine-readable mapping for the attacker-position table. Groups may overlap; unmeasured or outside-matrix rows have empty scenario_ids.",
        "groups": groups,
        "uncovered_scenario_ids": sorted(set(metadata) - covered),
        "scenario_count_covered": len(covered),
    }
    (HERE / "position_matrix.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print("wrote position_matrix.json: %d covered scenarios, %d uncovered"
          % (len(covered), len(out["uncovered_scenario_ids"])))


if __name__ == "__main__":
    main()
