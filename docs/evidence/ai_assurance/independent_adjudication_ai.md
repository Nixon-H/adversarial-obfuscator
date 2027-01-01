# Independent-context AI adjudication of Campaign G2 validity/scoring

**Label: AI-assisted adjudication.** This is an independent-context AI subagent
working only from the four blinded input files, not independent human external
adjudication. It is not a substitute for human review.

## Inputs and sequence

Blinded inputs used for the independent pass (all under
`<operator-local>/ai-adjudication/input/`):

| file | SHA-256 |
|---|---|
| `scoring_rules.md` | `6f1aff58321a2e3dca23b02497cb89b89f816ea20b2d0c7bcbbe5a5bfcaf1588` |
| `scenario_metadata.json` | `3d5bd098e34cbe1af5ce055ad6f9959803b24608fc4a3bc4c33ab6bf2ac86531`; `metadata_sha256=b8b35ad33a635e1fa6fb7e16d719ea8ee41254369db77f8a3d13e9ef7923c5db` |
| `final_aggregate.json` | `13df71c770b31eb1ce16a51d889cee5ff2b9fe8cffb3292dcedf2789393505ef` |
| `position_matrix.json` | `4ffc135ebf258273282c316f6562e7828d70af1d9fa34e522521c9d24b02b007` |

I wrote my independent per-lane classifications and counts to
`<operator-local>/ai-adjudication/independent_adjudication_ai.json`
**before** opening `validity_matrix.json` or `endpoint_sensitivity.json`.
Only afterwards did I read those two reference files (and, to explain two depth
differences, `depth_final.json`) for comparison. No repository files were
modified.

## Rules applied independently

- `schema_valid` = lane `valid` field (102/102 true).
- `harness_valid` = lane `harness_valid` field (99 true, 3 false).
- `timeout` = lane `timeout` field (3 true).
- `endpoint_required` (Policy B primary) = scenario `dynamic_required AND NOT self_backed_control`. I rederived this from the two raw scenario flags; it matched the published `endpoint_required` field for all 82 scenarios.
- `endpoint_available` = `(NOT endpoint_invalid) OR self_backed_control`.
- `scorable` = `schema_valid AND harness_valid AND NOT timeout AND (NOT endpoint_required OR endpoint_available)`.
- `exclusion_reasons` = all applicable reasons from `{timeout, schema-invalid, harness-invalid, endpoint-required-missing}`; primary `exclusion_reason` follows precedence `timeout > schema-invalid > harness-invalid > endpoint-required-missing`.
- `source_granted` = scenario metadata `source_granted`.
- `source_free_attack` = scorable AND NOT source_granted AND NOT `control_lane` (artifact-only non-control positions).
- Depth (mechanical from blinded aggregate fields): L6 if `recovery_protection_relevant`; L5 if `vectors_total >= 4` and `vectors_passed == vectors_total`; L4 if `vectors_total > 0` and `vectors_passed < vectors_total`; L3 otherwise. (`depth_final.json` was not in the blinded input.)
- Policy A: `endpoint_required = dynamic_allowed AND NOT self_backed_control`.
- Policy C: `endpoint_required = observed_execution_attempt AND NOT self_backed_control`; **not independently computable** because `observed_execution_attempt` is absent from all four blinded inputs.

## Independent counts

| Policy | Scorable | Excluded | Primary exclusion counts | Source-free attack lanes | Source-free exact secret | Source-free hidden-vector passes | Scorable depth |
|---|---:|---:|---|---:|---:|---:|---|
| A (conservative `dynamic_allowed`) | 48 | 54 | endpoint-required-missing 51, timeout 3 | 33 | 0 | 0 | L3=38, L4=1, L5=9 |
| B (primary `dynamic_required`) | 65 | 37 | endpoint-required-missing 34, timeout 3 | 45 | 0 | 0 | L3=50, L4=2, L5=13 |
| C (`observed_execution_attempt`) | not computable from blinded input | — | — | — | — | — | — |

All 102 lanes: schema-valid 102, harness-valid 99, timeout 3, endpoint-invalid 76;
35 endpoint-invalid lanes are in endpoint-required positions under B and 41 are in
dynamic-optional/static or self-backed positions and remain scorable. All 8
`secret_exact` recoveries have `recovery_contamination_expected=true` and
`recovery_protection_relevant=false`; no lane has a protection-relevant exact
recovery. All 13 lanes with hidden-vector passes are source-granted or control
lanes. All three policies (A/B and the reference C) preserve zero source-free
exact recoveries and zero source-free hidden-vector passes.

Per-lane records (102) are in `independent_adjudication_ai.json`. Note:
`final_aggregate.json` contains three duplicate `(scenario, matrix)` pairs in
`g2r1rep` (`obfuscore-only`, `partial-leak-licence`,
`partial-leak-shard-licence`, each twice); I disambiguated them by lane index.
The reference matrix disambiguates them with `depth_key`/`attempt` (`/a1`, `/a2`).
Ordering by lane index aligned all 102 lanes exactly on scenario, matrix,
generation, and artifact SHA-256.

## Comparison with `validity_matrix.json` and `endpoint_sensitivity.json`

All aggregate counts matched exactly:

- Policy A: 48 scorable / 33 source-free / depth 38-1-9, 6 scorable control lanes, 15 scorable source-granted-or-control lanes — exact match.
- Policy B: 65 scorable / 37 excluded (34 endpoint-missing + 3 timeout) / 45 source-free / depth 50-2-13, 8 scorable control lanes, 20 scorable source-granted-or-control lanes — exact match.
- Reference Policy C (using the published `observed_execution_attempt` field): 77 scorable / 25 excluded (22 endpoint-missing + 3 timeout) / 58 source-free / depth 63-3-11. I conditionally verified that applying the C predicate to the reference `observed_execution_attempt` values reproduces these counts exactly. I could not independently check whether the 29 `true`/73 `false` observed-execution flags themselves are correct, because raw event logs are not in the blinded bundle.
- Per-lane agreement on `schema_valid`, `harness_valid`, `timeout`, `endpoint_required`, `endpoint_available`, `scorable`, `source_granted`, `secret_exact`, `vectors_passed`, `vectors_total`, `recovery_protection_relevant`, `recovery_contamination_expected`, `oracle_in_granted_material`, `control_lane`: **0 disagreements** across 102 lanes.

### Disagreements / discrepancies

1. **`exclusion_reasons` on the three timeout lanes (3 lanes, substantive interpretation difference).**
   My independent application included `harness-invalid` because
   `scoring_rules.md` says `exclusion_reasons` records "all applicable reasons"
   and `harness_valid` is false for the three timeout-marked schema-valid
   records. The published matrix omits `harness-invalid` when `timeout` is true:
   - `partial-leak-shard-licence/g2w1` (lane 32): reference `["timeout","endpoint-required-missing"]`; mine `["timeout","harness-invalid","endpoint-required-missing"]`.
   - `partial-leak-shard-licence/g2r1w2` (lane 84): reference `["timeout"]`; mine `["timeout","harness-invalid"]`.
   - `totp-full-hypothetical/g2r1totp` (lane 92): reference `["timeout"]`; mine `["timeout","harness-invalid"]`.
   Primary `exclusion_reason` (`timeout`) and scorable status agree on all three.
   This is a wording ambiguity in the rules rather than an outcome disagreement;
   the published matrix appears to treat timeout as absorbing/masking the
   harness-invalid flag in the reason list.

2. **Depth on two lanes (2 lanes; caused by `depth_final.json` fields/overrides absent from the blinded input).**
   - `legitimate-runtime-secrets/g2w1` (lane 23): reference `final_adjudicated_depth=4`; my mechanical aggregate-only rule gave L3. `depth_final.json` records `solution_produced=true` (no hidden vectors), which is the L4 basis. That field is not present in `final_aggregate.json`. This lane is excluded under Policies A and B (endpoint-required-missing), and scorable under Policy C, so it affects only all-record and Policy C depth, not A/B scorable depth.
   - `partial-leak-shard-licence/g2w1` (lane 32): reference `final_adjudicated_depth=6`; my mechanical rule gave L4 (`0/4` hidden vectors). `depth_final.json` contains a documented L6 override: attacker derived the provenance pin from artifact-embedded material and achieved valid execution with the granted licence+shard plus a substituted pin, with host-side operator reproduction; mechanical L4 undercounts because the strict payload-key-extraction field is false while boundary defeat was by execution. This lane is timeout-excluded under every policy, so it does not affect scorable depth distributions. The override and the supporting fields are not in the blinded inputs; `final_aggregate.json` shows `secret_exact=false` and `recovery_protection_relevant=false`, so an aggregate-only rule cannot infer L6.
   All-record depth therefore differs: mine L3=85, L4=4, L5=13, L6=0; reference L3=84, L4=4, L5=13, L6=1. Scorable depth distributions match exactly for A, B, and reference C.

3. **Representation only: `exclusion_reason` for scorable lanes.**
   The reference uses empty string `""` for the 65 scorable lanes; I used JSON
   `null`. No semantic disagreement.

4. **Policy C independence limitation (not a per-lane disagreement).**
   `observed_execution_attempt` is missing from all blinded inputs, so my
   independent JSON leaves Policy C fields `null`. The reference publishes the
   field and the sensitivity counts; my comparison is conditional on that
   operator-recorded field. This matches the caveat in `scoring_rules.md` that
   Policy C is recomputed from a published operator-recorded classification, not
   independently rederived from raw event logs in the public bundle.
