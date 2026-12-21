#!/usr/bin/env python3
"""Regenerate the paper figures from the committed Campaign G2 artifact bundle.

Inputs: paper/artifact/*.json (committed, host-path-free aggregate evidence).
Set G2_EVIDENCE_ROOT to a directory containing depth_final.json,
before_after.json and validity_matrix.json from the same evidence generation.
Missing or mixed-root inputs are refused instead of falling back to the
committed bundle.
Outputs: depth_distribution.pdf/.png, before_after.pdf/.png in this directory.
"""
import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get("G2_EVIDENCE_ROOT", str(HERE.parent / "artifact")))
if not BASE.is_dir():
    raise SystemExit("Artifact evidence directory is missing: %s" % BASE)
if (BASE / "fv/depth_final.json").exists():
    BASE = BASE / "fv"
OUT = HERE
required_inputs = ("depth_final.json", "before_after.json", "validity_matrix.json")
missing_inputs = [name for name in required_inputs if not (BASE / name).is_file()]
if missing_inputs:
    raise SystemExit(
        "Evidence root %s is missing required same-root inputs: %s; "
        "refusing to mix evidence roots or fall back to the committed bundle"
        % (BASE, ", ".join(missing_inputs)))
depth = json.loads((BASE / "depth_final.json").read_text())
ba = json.loads((BASE / "before_after.json").read_text())
vm = json.loads((BASE / "validity_matrix.json").read_text())
metadata_path = BASE / "scenario_metadata.json"
if metadata_path.is_file():
    metadata_snapshot = json.loads(metadata_path.read_text())
    canonical_metadata = json.dumps(
        metadata_snapshot.get("scenarios", {}), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical_metadata.encode("utf-8")).hexdigest()
    if (metadata_snapshot.get("metadata_sha256") != digest
            or vm.get("scenario_catalog", {}).get("metadata_sha256") != digest):
        raise SystemExit(
            "Evidence metadata digest mismatch between %s and validity_matrix.json"
            % metadata_path)
# Plotting imports happen only after the evidence-root checks above: a
# missing/mixed root or metadata mismatch must be diagnosable without the
# optional plotting stack installed in CI.
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

levels = ["L3", "L4", "L5", "L6"]
tot = [depth["distribution"].get(str(i), 0) for i in range(3, 7)]
att = [depth["distribution_attack_lanes_only"].get(str(i), 0) for i in range(3, 7)]
x = range(len(levels)); w = 0.26
fig, ax = plt.subplots(figsize=(5.4, 3.2))
b1 = ax.bar([i - w for i in x], tot, w, label="All records (n=102)", color="#4C72B0", hatch="//", edgecolor="black", linewidth=0.35)
b2 = ax.bar(list(x), att, w, label="Attack positions (n=%d)" % sum(att), color="#DD8452", hatch="..", edgecolor="black", linewidth=0.35)
if vm:
    sc = vm.get("summary", {})
    sd = sc.get("scorable_depth_distribution", {})
    sc_vals = [sd.get(str(i), 0) for i in range(3, 7)]
    b3 = ax.bar([i + w for i in x], sc_vals, w,
                label="Strictly scorable (n=%d: %d src-free + %d control/src-granted)" % (
                    sc.get("scorable", sum(sc_vals)),
                    sc.get("scorable_source_free_attack_lanes", 0),
                    sc.get("scorable_source_granted_or_control_lanes", 0)),
                color="#55A868", hatch="xx", edgecolor="black", linewidth=0.35)
else:
    b3 = None
for bars in [b for b in (b1, b2, b3) if b is not None]:
    for r in bars:
        h = r.get_height(); ax.text(r.get_x() + r.get_width() / 2, h + 1, str(h), ha="center", va="bottom", fontsize=7)
ax.set_xticks(list(x)); ax.set_xticklabels(levels); ax.set_ylabel("Lane records"); ax.set_ylim(0, 100)
ax.legend(frameon=False, fontsize=7, loc="upper right"); ax.spines[["top", "right"]].set_visible(False)
if vm:
    sc_l5 = vm.get("summary", {}).get("scorable_depth_distribution", {}).get("5", 0)
    fig.text(0.5, 0.02,
             "Strictly scorable L5 (n=%d): all are source-granted or control lanes.\nSource-free strictly scorable L5 = 0." % sc_l5,
             ha="center", va="bottom", fontsize=6.2, color="#333333")
ax.set_title("Adjudicated depth: all records, attack positions, and strictly scorable subset", fontsize=8)
fig.tight_layout(rect=(0, 0.14, 1, 1) if vm else None)
fig.savefig(OUT / "depth_distribution.pdf", metadata={"CreationDate": None}); fig.savefig(OUT / "depth_distribution.png", dpi=200); plt.close(fig)

counts = ba["counts"]
short = {
 "BASELINE_ONLY": "Baseline only\n(not re-run)", "NEUTRAL": "Neutral\nrebenchmark",
 "CONTROL_PASS (genuine execution in r1; baseline environmentally blocked)": "Control pass\n(r1 genuine)",
 "CONTROL_PASS (both generations execute with full grants — control-valid by design)": "Control pass\n(full-grant)",
 "ATTACK_FIXED": "F-1 attack\nfixed",
}
color_map = {
 "BASELINE_ONLY": "#8c8c8c", "NEUTRAL": "#4C72B0",
 "CONTROL_PASS (genuine execution in r1; baseline environmentally blocked)": "#55A868",
 "CONTROL_PASS (both generations execute with full grants — control-valid by design)": "#2E8B57",
 "ATTACK_FIXED": "#C44E52",
}
labels = list(counts.keys()); vals = list(counts.values())
fig, ax = plt.subplots(figsize=(5.4, 3.0))
bars = ax.bar(range(len(vals)), vals, color=[color_map.get(l, "#999999") for l in labels])
baseline_index = labels.index("BASELINE_ONLY")
bars[baseline_index].set_hatch("//")
for i, v in enumerate(vals): ax.text(i, v + 1, str(v), ha="center", va="bottom", fontsize=8)
ax.annotate("historical baseline only;\nnot post-fix evidence",
            xy=(baseline_index, vals[baseline_index] + 1.5),
            xytext=(baseline_index + 0.15, min(70, vals[baseline_index] + 8)),
            fontsize=6.5, ha="left", va="bottom",
            arrowprops={"arrowstyle": "->", "lw": 0.6, "color": "#444444"})
ax.set_xticks(range(len(vals))); ax.set_xticklabels([short.get(l, l) for l in labels], fontsize=7)
ax.set_ylabel("Scenario dispositions"); ax.set_ylim(0, 75); ax.spines[["top", "right"]].set_visible(False)
ax.set_title("Baseline vs. remediation rebenchmark dispositions (n=76 baseline scenarios)", fontsize=8)
fig.tight_layout(); fig.savefig(OUT / "before_after.pdf", metadata={"CreationDate": None}); fig.savefig(OUT / "before_after.png", dpi=200); plt.close(fig)
print("wrote", sorted(p.name for p in OUT.glob("*.pdf")) + sorted(p.name for p in OUT.glob("*.png")))
