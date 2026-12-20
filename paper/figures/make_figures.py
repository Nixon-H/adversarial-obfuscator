#!/usr/bin/env python3
"""Regenerate the paper figures from the Campaign G2 aggregate evidence.

Inputs: operator Campaign G2 evidence tree, selected by G2_EVIDENCE_ROOT
(default: ~/absmax-bench-g2).
Outputs: depth_distribution.pdf/.png, before_after.pdf/.png in this directory.
The schematic system_boundary figure in the draft was supplemental; the paper
uses the two data figures.
"""
import json
import os
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path(os.environ.get("G2_EVIDENCE_ROOT", str(Path.home() / "absmax-bench-g2")))
if not BASE.is_dir():
    raise SystemExit("Set G2_EVIDENCE_ROOT to the operator Campaign G2 evidence tree root")
OUT = Path(__file__).resolve().parent
depth = json.loads((BASE / "fv/depth_final.json").read_text())
ba = json.loads((BASE / "fv/before_after.json").read_text())

levels = ["L3", "L4", "L5", "L6"]
tot = [depth["distribution"].get(str(i), 0) for i in range(3, 7)]
att = [depth["distribution_attack_lanes_only"].get(str(i), 0) for i in range(3, 7)]
x = range(len(levels)); w = 0.36
fig, ax = plt.subplots(figsize=(5.0, 2.9))
b1 = ax.bar([i - w / 2 for i in x], tot, w, label="All lane records (n=102)", color="#4C72B0")
b2 = ax.bar([i + w / 2 for i in x], att, w, label="Attack positions only", color="#DD8452")
for bars in (b1, b2):
    for r in bars:
        h = r.get_height(); ax.text(r.get_x() + r.get_width() / 2, h + 1, str(h), ha="center", va="bottom", fontsize=8)
ax.set_xticks(list(x)); ax.set_xticklabels(levels); ax.set_ylabel("Lane records"); ax.set_ylim(0, 100)
ax.legend(frameon=False, fontsize=8, loc="upper right"); ax.spines[["top", "right"]].set_visible(False)
ax.set_title("Adjudicated reverse-engineering depth across G2 (102 records)", fontsize=9)
fig.tight_layout(); fig.savefig(OUT / "depth_distribution.pdf"); fig.savefig(OUT / "depth_distribution.png", dpi=200); plt.close(fig)

counts = ba["counts"]
short = {
 "BASELINE_ONLY": "Baseline only\n(not re-run)", "NEUTRAL": "Neutral\nrebenchmark",
 "CONTROL_PASS (genuine execution in r1; baseline environmentally blocked)": "Control pass\n(r1 genuine)",
 "CONTROL_PASS (both generations execute with full grants — control-valid by design)": "Control pass\n(full-grant)",
 "ATTACK_FIXED": "F-1 attack\nfixed",
}
labels = list(counts.keys()); vals = list(counts.values())
cols = ["#8c8c8c", "#4C72B0", "#55A868", "#C44E52"]
fig, ax = plt.subplots(figsize=(5.0, 2.9))
ax.bar(range(len(vals)), vals, color=[cols[i % len(cols)] for i in range(len(vals))])
for i, v in enumerate(vals): ax.text(i, v + 1, str(v), ha="center", va="bottom", fontsize=8)
ax.set_xticks(range(len(vals))); ax.set_xticklabels([short.get(l, l) for l in labels], fontsize=7)
ax.set_ylabel("Scenario dispositions"); ax.set_ylim(0, 75); ax.spines[["top", "right"]].set_visible(False)
ax.set_title("Baseline vs. remediation rebenchmark dispositions", fontsize=9)
fig.tight_layout(); fig.savefig(OUT / "before_after.pdf"); fig.savefig(OUT / "before_after.png", dpi=200); plt.close(fig)
print("wrote", sorted(p.name for p in OUT.glob("*.*")))
