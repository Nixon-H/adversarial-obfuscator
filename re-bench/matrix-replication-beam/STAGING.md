# Matrix-replication beam evidence staging

Staged 2026-12-31 from `/home/nixon/absmax-b11beam/` after the completed
redact-then-scan gate: `files_scanned=113507`, `credential_hits=0`,
both env-strength flags true (`NX_PROXY_SECRETS_ROOT` = the B11 secrets generation,
`NX_PROXY_BUILDS_ROOT` = beam builds root); full attestation in
`docs/evidence/ai_assurance/matrix_replication_beam.md`. All 82 staged files verified
byte-identical to the post-redaction canonicals.

Contents:
- `beam_analysis.json` — frozen-analyzer mechanical verdict output
  (`analyze_matrix_replication.py`, verdict logic frozen pre-collection)
- `beam_extraction.json` / `beam_depth.json` / `beam_meta.json` — extraction
  products of `extract_beam_matrix.py` over the canonical lane records
- `deepseek_matrix.json` — the deepseek matrix of record re-derived by the
  same extraction from the frozen B11 staged records, scored identically
- `results/` — 77 canonical lane record files: 76 valid position records
  (byte-identical copies of the post-redaction canonicals) plus
  `absolute-native-only__totp-control__opencode-go_beam-contributor__a1.invalid-first-pass.json`,
  the harness-preserved malformed-answer first pass retried per the design's
  retry rule (valid on second pass)

Provenance notes:
- the artifact under test is the frozen B11 v2 artifact sha256
  870eb071f8b7af60de44cd24d06f1787d05f9e9aceb4102a422f080bb03287bd — uniform
  across all lane records; byte-identical target as the deepseek matrix of record
- secrets provisioning read the B11 generation (`/home/nixon/absmax-b11/secrets`)
  exactly as B11 did; the beam tree carries build/workspace/evidence only
- the extraction's key_provenance population is the disclosed scenario-deterministic
  control-classification restoration documented in the evidence document §5 —
  the frozen analyzer itself is untouched byte-for-byte
- all analysis/verdict figures in the paper, claim matrix, and evidence document
  derive from these files; the median figures elsewhere in the campaign record
  are arithmetic medians (see the budget-wave evidence document's aggregation
  correction disclosure — the matrix extraction computes no medians itself)
