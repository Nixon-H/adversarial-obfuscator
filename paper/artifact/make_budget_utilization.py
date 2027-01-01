#!/usr/bin/env python3
"""Build per-lane budget-utilization statistics for Campaign G2.

Source: operator Campaign G2 evidence tree selected by G2_EVIDENCE_ROOT
(default: ~/absmax-bench-g2), reading per-lane result records from the
baseline waves (raw/) and r1 waves (r1/raw/). Host paths are stripped; only
aggregate budget fields are emitted. Every number quoted in the paper's
budget-utilization passage is reproducible from budget_utilization.json.

Questions answered:
  * Does the wall-clock timebox (600 s) bind, or the agent step cap?
  * How much lane time remains unused when lanes terminate?
"""
import json
import os
import statistics
from pathlib import Path

SRC = Path(os.environ.get("G2_EVIDENCE_ROOT", str(Path.home() / "absmax-bench-g2")))
if not SRC.is_dir():
    raise SystemExit("Set G2_EVIDENCE_ROOT to the operator Campaign G2 evidence tree root")
OUT = Path(__file__).resolve().parent

TIMEBOX_S = 600


def lane_key(wave, rec):
    scen = rec.get("scenario")
    att = rec.get("attempt")
    base = f"{wave}/{scen}"
    # depth_final keys carry /aN only for multi-attempt lanes (g2r1rep)
    return base, (f"{base}/a{att}" if att else base)


def main():
    depth = json.loads((OUT / "depth_final.json").read_text())["lanes"]
    meta = json.loads((OUT / "scenario_metadata.json").read_text())["scenarios"]
    depth_keys = set(depth.keys())

    records = {}
    roots = list(SRC.glob("raw/ai_benchmark_profile_matrix_*/results")) + \
            list((SRC / "r1" / "raw").glob("ai_benchmark_profile_matrix_*/results"))
    for rdir in roots:
        wave = rdir.parent.name.replace("ai_benchmark_profile_matrix_", "")
        for f in sorted(rdir.glob("*.json")):
            try:
                rec = json.loads(f.read_text())
            except Exception:
                continue
            base, keyed = lane_key(wave, rec)
            key = keyed if keyed in depth_keys else base
            if key not in depth_keys:
                continue
            records[key] = {
                "elapsed_seconds": round(rec.get("elapsed_seconds") or 0, 1),
                "agent_steps": rec.get("benchmark_agent_steps"),
                "tool_events": rec.get("tool_event_count"),
                "timeout": bool(rec.get("timeout")),
            }

    matched = len(records)
    def zk(rec_lane):
        scen = rec_lane.split("/")[1] if "/" in rec_lane else rec_lane
        m = meta.get(scen, {})
        return (not depth[rec_lane].get("control_lane")
                and not m.get("source_granted")
                and m.get("runtime_secret_grant_level") == "none"
                and not scen.startswith("totp-"))

    zk_keys = [k for k in records if k in depth and zk(k)]

    def agg(keys):
        el = [records[k]["elapsed_seconds"] for k in keys if records[k]["elapsed_seconds"]]
        st = [records[k]["agent_steps"] for k in keys if records[k]["agent_steps"] is not None]
        if not el:
            return {}
        return {
            "lanes": len(keys),
            "with_elapsed": len(el),
            "median_elapsed_s": statistics.median(el),
            "mean_elapsed_s": round(statistics.mean(el), 1),
            "max_elapsed_s": max(el),
            "lanes_at_timebox": sum(1 for e in el if e >= TIMEBOX_S),
            "lanes_over_400s": sum(1 for e in el if e >= 400),
            "timeout_flagged": sum(1 for k in keys if records[k]["timeout"]),
            "step_distribution": {str(s): st.count(s) for s in sorted(set(st))},
            "median_unused_time_s": round(TIMEBOX_S - statistics.median(el), 1),
        }

    result = {
        "schema": "absmax-g2-budget-utilization/v1",
        "timebox_seconds": TIMEBOX_S,
        "depth_lanes_matched": matched,
        "depth_lane_count": len(depth_keys),
        "all_lanes": agg(list(records.keys())),
        "zero_knowledge_cohort": agg(zk_keys),
        "per_lane": {k: records[k] for k in sorted(records)},
    }
    (OUT / "budget_utilization.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print(f"budget_utilization.json: {matched}/{len(depth_keys)} lanes matched, {len(zk_keys)} zk")


if __name__ == "__main__":
    main()
