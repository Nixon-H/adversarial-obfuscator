# Anonymised G2 Aggregate Artifact Bundle

Generated 2026-12-20 from the operator Campaign G2 evidence tree by
`make_artifact_bundle.py` (host paths stripped). It contains aggregate
machine-readable records used by the manuscript; raw lane transcripts and
workspaces are not included because they are large and may contain sandbox
detail. No secret values are included.

| File | Contents |
|---|---|
| `final_aggregate.json` | 102 lane-level aggregate records + campaign summary (validity, recovery flags, artifact hash, contamination/protection flags; host result paths removed) |
| `depth_final.json` | Adjudicated depth distribution and per-lane depth fields (`L3=84`, `L4=4`, `L5=13`, `L6=1`) |
| `before_after.json` | Baseline vs r1 dispositions (Baseline-only 64, Neutral 8, ATTACK_FIXED 1, CONTROL_PASS 3) |
| `resource_measurements.json` | Per-lane token/tool-time/resource telemetry and totals |
| `stage3_benchmark_summary.json` | Stage-3 PoC checks, 5/5 valid `g2s3pin` lane results, and repeat-attempt summary |

Re-generate with:

```bash
export G2_EVIDENCE_ROOT=<path-to-operator-G2-evidence-tree>
python3 make_artifact_bundle.py
```

The source records are in the operator-local Campaign G2 evidence tree (not
shipped with the bundle); the bundle was checked to contain no operator home
or workspace paths. The repository redaction scanner's `credential_hits=0`
verification applies to the campaign evidence; the bundle only copies
aggregate fields already free of secret values.
