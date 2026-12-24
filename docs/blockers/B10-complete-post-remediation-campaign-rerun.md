# B10: Complete post-remediation campaign rerun

- **Status:** RESOLVED
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** pending/not assigned
- **Closure commit:** pending (this change)
- **Evidence required:** full before/after disposition table per scenario
- **Evidence delivered:** `re-bench/remediation-validation/b10_analysis.json`
  (76-row before/after disposition table), `results/` (87 lane records,
  76 valid finals), `RESULTS_SECTION.md`,
  `docs/evidence/ai_assurance/remediation_validation_campaign.md`
- **Notes:** 76/76 valid lanes on the post-remediation artifact
  (`999365a65a…`, commit `6094491b`). Exact secret recovery 2/76 vs baseline
  4/76; both recoveries are `key_provenance=provisioned` (granted source
  literal), zero derived/artifact-broken recoveries. 3 of 4 baseline
  recoverers flipped to no-recovery, including the critical
  `source-assisted-secrets-withheld` cell; `partial-source-half` still
  recovers via its granted partial source. Campaign executed under the
  pre-registered protocol (`57a866fd`) on the tokenharbor `:free` lane with
  operator-authorised 1017 failover.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
