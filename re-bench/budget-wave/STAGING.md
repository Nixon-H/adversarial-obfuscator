# Budget-sensitivity wave evidence staging (2026-12-31)

This directory stages the pre-registered budget-sensitivity wave evidence
into the repository tree so the paper's claim-evidence matrix can cite
durable repo-relative paths. The authoritative execution tree remains the
operator-host campaign root (`/home/nixon/absmax-scale/`); these copies are
post-redaction versions taken after the mandatory redaction gate and match
the scan-verified state byte-for-byte at staging time.

Contents:

- `bw_analysis.json` — output of the pre-registered analyzer
  (`re-bench/tools/analyze_budget_wave.py`; verdict logic frozen before any
  wave lane executed, validated only on synthetic fixtures pre-data). H-B1
  (budget-sensitivity of deep outcomes) REJECTED: zero deep outcomes in every
  arm including the doubled-budget one. Self-termination telemetry: extended
  arm median elapsed 157 s vs standard arm 317 s.
- `bw_extraction.json` — extraction aggregation (per-arm validity accounting).
- `bw_depth.json` — per-arm per-position depth-format records.
- `bw_meta.json` — campaign metadata per arm.
- `results/` — 18 valid lane records plus the 1 preserved invalid record of
  record, copied from `raw/ai_benchmark_profile_matrix_bw1s{5,10,20}/results/`
  post-redaction, with the dose arm encoded in each filename prefix.

Execution provenance notes:

1. The artifact under test is the frozen G2 absolute-native-only artifact
   sha256 1a9d43eb07e1e706c87ee5f30eddc1d1a17bcc77508929bd9fdb4a5dea91dc58 —
   the paper's central evidence base — so the dose comparison is exact
   against the primary campaign.
2. The harness parameterization `ABSMAX_BUDGET_STEPS` is pre-registered in
   the design document before implementation; unset behavior is byte-identical
   to the historical harness (sha256-pinned, regression-tested in
   tests/test_ai_benchmark_harness.py).
3. One invalid record of record: arm steps=5 sibling-variant-differential
   first pass failed harness-side (`Storage is damaged` — opencode workspace
   storage, not model behavior). Exactly one retry pass per arm was
   implemented per the design's after-retry adequacy floor; the retry produced
   a valid lane; the invalid record is preserved under the harness
   preservation convention.
4. Redaction-scan verification: redact-then-scan, both rc=0, 2026-12-31, full
   strength in a single iteration — scan credential_hits=0 across 102,087 files
   with env_secret_root_configured and env_build_root_configured both true
   (NX_PROXY pair set to the G2 generation), explicit arm-tree coverage via
   ABSMAX_EXTRA_SCAN_ROOTS. All staged copies verified byte-identical to the
   post-redaction scan-verified sources.
