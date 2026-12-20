# Anonymised Campaign G2 Artifact and Reproducibility Bundle

Generated 2026-12-20 from the operator Campaign G2 evidence tree using the
scripts in this directory. Host paths, workspace paths, secrets, and raw
transcripts are not included. The bundle contains aggregate and per-lane
evidence, a strict per-lane validity matrix, derived redacted transcripts,
scenario/prompt metadata, figure inputs, and a checksum manifest.

| File | Contents |
|---|---|
| `final_aggregate.json` | 102 primary lane-level aggregate records + campaign summary (validity, recovery flags, artifact hash, contamination/protection flags; host result paths removed) |
| `depth_final.json` | Adjudicated depth distribution and per-lane depth fields (`L3=84`, `L4=4`, `L5=13`, `L6=1`) |
| `before_after.json` | Baseline vs r1 dispositions (Baseline-only 64, Neutral 8, ATTACK_FIXED 1, CONTROL_PASS 3) |
| `resource_measurements.json` | Baseline wave per-lane token/tool-time/resource telemetry and totals (75 lanes) |
| `wave_resource_summary.json` | Derived per-wave resource totals over all 102 primary lanes and table rows, generated from `opencode.events.jsonl` step token telemetry |
| `validity_matrix.json` | Per-lane schema/harness/timeout/endpoint requirement/availability/scorable/reason/final depth plus stage-3 wave classification and summaries |
| `scenarios.json` | 82 scenario definitions (task descriptions, execution policy, endpoint/source/control classification) |
| `prompt_manifest.json` | Per-lane prompt version/hash/execution-policy metadata |
| `transcript_index.json` | Derived per-lane event/tool/validation index for all 102 primary lanes |
| `redacted_transcripts/` | Selected decisive-lane transcripts (baseline F-1, r1 ATTACK_FIXED, genuine control, obfuscore, source-assisted control, TOTP disclosure, capture, stage-3 lanes); exact secret literals and their hex/base64/encoded forms, build seed, long hex/base64 tokens and operator/tmp paths replaced; tool inputs/text truncated |
| `prompt_templates.json` | Extracted benchmark-agent/finalization prompts and scenario prompt template (operator tool root replaced by placeholder; per-lane hashes in `prompt_manifest.json`) |
| `answer_schema.json` | Required answer keys, hidden-vector execution contract, recovery rule and depth bands |
| `build_seed_disclosure.json` | Aggregate build-seed reuse disclosure (13 records, 8-digit value withheld), build-observer lane facts and remediation notes |
| `scoring_rules.md` | Structured-answer schema, hidden-vector validation, contamination controls, depth bands, validity-matrix rules and stage-3 wave notes |
| `stage3_benchmark_summary.json` | Stage-3 PoC checks, 5/5 valid `g2s3pin` lane results, and repeat-attempt summary (host paths removed) |
| `stage3_rebuild_validation.json` | Fresh unseeded current-tree stage-3 rebuild hash and pin-gate acceptance/refusal matrix (historical benchmark hash preserved separately) |
| `make_artifact_bundle.py` | Rebuilds the core aggregate JSON files from `G2_EVIDENCE_ROOT` |
| `make_validity_matrix.py` | Rebuilds `validity_matrix.json` from operator aggregates |
| `make_wave_resources.py` | Rebuilds `wave_resource_summary.json` from operator event logs |
| `make_repro_package.py` | Rebuilds scenario/prompt/transcript metadata and redacted transcripts |
| `make_evidence_metadata.py` | Rebuilds `build_seed_disclosure.json`, `answer_schema.json`, and `prompt_templates.json` |
| `reproduce.py` | Verifies `SHA256SUMS` and cross-checks aggregate/validity/depth/disposition/resource counts; checks no home paths |
| `update_sha256sums.py` | Regenerates `SHA256SUMS` over all bundle files |
| `SHA256SUMS` | SHA-256 manifest for every file in this directory except itself |

## Regenerating from operator evidence

```bash
export G2_EVIDENCE_ROOT=<path-to-operator-G2-evidence-tree>
python3 make_artifact_bundle.py
python3 make_validity_matrix.py
python3 make_wave_resources.py
python3 make_repro_package.py
python3 make_evidence_metadata.py
python3 update_sha256sums.py
python3 reproduce.py
```

## Reproducing the paper figures

The figure script defaults to this committed bundle (no operator tree
needed):

```bash
python3 ../figures/make_figures.py
```

Set `G2_EVIDENCE_ROOT` to rebuild from an operator tree after regenerating the
bundle.

## Key evidence qualifications

- **Strict validity subset.** All 102 primary lanes are schema-valid; 99 are
  harness-valid (3 timeout-marked). All 76 baseline endpoint-invalid records
  carry `harness_missing_endpoints=["evm.sock"]`. Under the conservative
  endpoint-required classification (dynamic-execution scenario, excluding
  self-backed controls), 48 lanes are scorable and 54 excluded (51
  endpoint-required-missing + 3 timeout). The scorable subset has 33
  source-free attack lanes with zero exact secret recoveries and zero
  hidden-vector passes; its depth distribution is L3=38, L4=1, L5=9. The sole
  L6 record (baseline F-1) is timeout-marked and endpoint-invalid; its
  adjudication rests on the recorded attacker event and operator-side host
  reproduction (disclosed in the manuscript).
- **Stage-3 wave is separate.** The five-lane `g2s3pin` wave is not part of
  the 102 primary records. In that wave `source-assisted-secrets-withheld`
  (source grant, runtime secrets withheld) passed 4/4 hidden vectors, and
  `source-assisted-runtime-secrets` (source grant + runtime secrets) had an
  exact granted secret and 4/4 vectors; no source-free lane passed hidden
  vectors or recovered an exact secret.
- **Resource numbers.** `wave_resource_summary.json` derives the table rows
  from event logs (`total_processed_tokens = input + cache.read`, matching
  the baseline resource convention). The committed baseline
  `resource_measurements.json` (75 lanes) is kept separately; minor
  differences against the older report narrative are resolved in favor of
  the committed derived summary.
- **Build seed disclosure.** Operator build records show `NX_BUILD_SEED` was
  configured in the local G2/stage-3 builds (a reused 8-digit value, not
  published in this manuscript or bundle) and appeared in the `build-observer-supplychain` lane's
  granted build metadata. Per `docs/SEED_ARCHITECTURE.md` the configured seed
  is keying material; the new benchmark tooling no longer hard-codes it and
  records it as redacted. The manuscript discloses this configuration and
  lane limitation without publishing the value.
- **No secret values.** The bundle was checked for operator home/workspace
  paths and secret literals; the repository redaction scanner reports
  `credential_hits=0` on campaign evidence. Redacted transcripts are derived
  summaries, not raw provider traffic.
