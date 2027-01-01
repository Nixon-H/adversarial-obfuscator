# Scaling-pilot evidence staging (2026-12-31)

This directory stages the pre-registered capability-scaling pilot evidence
into the repository tree so the paper's claim-evidence matrix can cite
durable repo-relative paths. The authoritative execution tree remains the
operator-host pilot root (`/home/nixon/absmax-scale/`); these copies are
post-redaction versions taken after the mandatory redaction gate
(`redact_benchmark_credentials.py` rc=0, 2026-12-30T23:06Z) and match the
scan-verified state byte-for-byte at staging time.

Contents:

- `pilot_analysis.json` — output of the pre-registered analyzer
  (`re-bench/tools/analyze_scaling_pilot.py`; verdict logic fixed
  2026-12-27 before data collection, post-hoc edits prohibited). H2
  (architecture-sensitive erosion) REJECTED with 12 valid lane executions
  per model; H1/H3 untestable (weak tier absent).
- `pilot_extraction.json` — extraction aggregation (per-model validity
  accounting, control detail).
- `pilot_depth.json` — per-lane depth-format records (final levels, deep
  outcomes, demonstrated_bypass flags).
- `pilot_control.json` — control-pass booleans per model.
- `pilot_stability.json` — supplementary descriptive measurement of
  repeated-attempt concordance and ordering effects (pre-declared reportable
  measurement class; not part of the hypothesis-verdict logic). Terminal-level
  concordance 5/6 cells per model, discordance shallow-only, deep outcomes
  zero in every attempt of both models.
- `results/` — 36 lane records (12 valid beam-contributor, 12 valid
  deepseek-v4.1-flash, 12 invalid iceman-contributor-free provider
  content-filter blocks), copied from
  `raw/ai_benchmark_profile_matrix_g3scale1/results/` post-redaction.

Execution provenance notes:

1. The first pilot execution (chain-fired 2026-12-30T20:24Z on the B11
   completion marker) produced zero valid protected-lane evidence: a
   stale B10-era supervisor process was force-hardlinking tokenharbor.sock
   into every sandbox endpoint family dir on a 20-second cycle, and the
   harness fail-closed every opencode-go lane in milliseconds. Diagnosis
   and repair are documented in the operator-host note
   `absmax-scale/PILOT-INFRASTRUCTURE-REPAIR-2026-12-31.md` (endpoint
   scoping corrected, vacuous smoke gate patched fail-closed). The staged
   evidence is the post-repair re-execution.
2. iceman-contributor-free (the weak tier) is absent, not shallow: the
   provider upstream content-filtered every request in every lane
   including controls. The pre-registration specifies exactly this
   handling; the invalid records are staged here as the evidence of
   record for the tier absence.
2a. Amendment-pass reconfirmation (2026-12-31): the post-hoc substitution
   amendment (`re-bench/SCALING_PILOT_AMENDMENT_WEAK_TIER.md`, frozen before
   any substitute-tier lane executed) re-tested the tier when benign probe
   traffic began passing the filter. Every adversarial benchmark prompt was
   again uniformly content-filtered — 12/12 protected lanes and 12/12 control
   lanes — so the tier absence is workload-dependent and confirmed at the
   workload level. The fallback free tiers (big-pickle, mimo-v2.6-flash-free)
   remained quota-capped throughout. The second-generation invalid records
   are staged in `results-amendment-pass/` (post-redaction copies, covered by
   the budget-wave gate scan of 2026-12-31 which reported credential_hits=0
   across the full evidence universe including this tree); first-generation
   records are preserved in the campaign tree under the harness
   `.invalid-first-pass` convention. H1/H3 remain untestable exactly as the
   pre-registration specifies; the refreshed analysis output is byte-identical
   to the original because the substitute tier contributed zero valid lanes.
3. Redaction-scan verification of the pilot evidence tree ran with the
   pilot secret-generation environment (G2 secrets root) as part of the
   integration gate; the canonical scan summary is recorded in the
   integration commit message.
