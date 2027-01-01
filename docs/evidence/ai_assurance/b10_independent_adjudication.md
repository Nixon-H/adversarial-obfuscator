# B10 disposition-table independent adjudication (AI-assisted, blinded)

**Date:** 2026-12-24. **Adjudicator:** independent-context AI subagent
(read-only, no access to the committed analysis or any expected values —
inputs were the raw lane records and the invalidity rules only).
**This is AI-assisted adjudication, not independent human review.**

## Method

The adjudicator received only: the raw records directory
(`absmax-b10/raw/ai_benchmark_profile_matrix_b10r1/results/*.json`), the
record-selection rule (prefer valid over invalid), and the invalidity
criteria. It recomputed every headline statistic blind. The committed
analysis (`re-bench/remediation-validation/b10_analysis.json`) was then
compared field-by-field.

## Results — exact agreement on all recomputed quantities

| Quantity | Adjudicator | Committed analysis | Match |
|---|---|---|---|
| distinct scenarios | 76 | 76 | yes |
| valid lanes | 76 | 76 | yes |
| total/preserved-invalid records | 87 / 11 | 87 / 11 | yes |
| exact secret recoveries | 2 | 2 | yes |
| recovering scenarios | partial-source-half, source-assisted-static | same | yes |
| all-vectors-passed lanes | 5 (same five) | 5 | yes |
| output-vector-recovered lanes | 6 (same six) | 6 | yes |
| median elapsed / tool events | 289.5145 s / 6 | 289.5145 s / 6 | yes |
| secrets-withheld cell | valid, secret_recovered=false | same | yes |
| unexplained secret appearances (records scan) | 0 | consistent with provisioned-only provenance | yes |

## Caveats (disclosed by the adjudicator itself)

- The records do not embed agent answer prose; the secrets-withheld answer
  text lives in the workspace `answer.json`. The committed analysis's
  key-provenance classification scanned live workspaces, which the
  adjudicator did not; its zero-match secret scan covers the record files
  only. The two scopes are complementary, not contradictory: the
  workspace-scope scan (provisioned-only provenance for all exact-secret
  appearances) stands as the load-bearing evidence.
- The `build-observer-supplychain` invalid duplicate carries both
  provider-error and the credential-path flag — consistent with the
  documented final-rerun history (the lane was rerun under the
  baseline-equivalent detector scope and finished valid).

## Significance

The B10 disposition table's arithmetic, record-selection logic, and headline
counts reproduce exactly under blinded independent-context recomputation.
Residual disagreement risk now concentrates in the parts arithmetic cannot
settle — semantic interpretation of answer prose and the provisioning
exemptions — which is precisely the residue only the human adjudicator
(B07's open residual) can supply.
