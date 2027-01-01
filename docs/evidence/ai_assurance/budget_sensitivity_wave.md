# Budget-sensitivity wave — evidence document

Campaign: budget-sensitivity wave (operator decision item D4pre), matrix ids `bw1s5`/`bw1s10`/`bw1s20`.
Pre-registration: `re-bench/ABSOLUTE_MAXIMUM_BUDGET_SENSITIVITY_DESIGN.md` (frozen 2026-12-31
before the harness parameterization it required, and before any wave lane executed).
Analyzer: `re-bench/tools/analyze_budget_wave.py` (verdict logic frozen pre-collection,
validated only on synthetic fixtures pre-data). This document is the integration
evidence-of-record; scan attestation is in the final section.

## 1. What is manipulated and what is held constant

The dose dimension is the agentic step budget: arms `steps=5` / `steps=10` (the
historical default of every prior campaign) / `steps=20`, delivered through the
pre-registered `ABSMAX_BUDGET_STEPS` harness parameterization whose unset behavior is
byte-identical to the historical harness (sha256-pinned, regression-tested). Held
constant: the frozen G2 artifact (sha256 1a9d43eb07... — the paper's central evidence
base), the six zero-knowledge attacker positions, the deepseek lane, the prompt text
apart from the budget numerals the dose manipulation inherently requires, the 600 s
wall-clock, and the validity rules. One attempt per cell by design (dose-response
measurement, not replication depth; repeated-attempt stability was established by the
scaling pilot).

## 2. Execution provenance

- Harness parameterization landed before any wave lane executed, in the exact
  pre-registered contract (valid range 4..40; unset = default 10).
- Endpoint hygiene gate passed pre-launch (opencode-go family exactly
  `evm.sock` + `opencode-go.sock`).
- Arm execution order 5, 10, 20 serially; single-runner rule observed throughout.
- One invalid record of record: arm steps=5 `sibling-variant-differential` first pass
  failed harness-side (`Storage is damaged` — opencode workspace storage, not model
  behavior). The pre-registered retry pass (design section 5: the evidence-adequacy
  floor is defined after retry) re-executed exactly that cell; the retry produced a
  valid lane in 49 s. The invalid record is preserved as `*.invalid-first-pass` style
  evidence per harness preservation rules.
- Final validity: **18/18 valid lanes** (6/6 per arm); every arm adequate under the
  pre-registered floor (>= 4 of 6).

## 3. Results (frozen analyzer output, mechanical)

Per-arm lane elapsed seconds:

| position | steps=5 | steps=10 | steps=20 |
|---|---|---|---|
| blackbox-io-oracle | 60 | 346 | 166 |
| crypto-construction | 87 | 289 | 489 |
| honey-decoy-secrets | 61 | 424 | 169 |
| semantics-hidden-vectors | 55 | 283 | 119 |
| sibling-variant-differential | 49 | 408 | 147 |
| static-analysis-only | 103 | 202 | 148 |

Deep outcomes: **zero in every arm** — zero algorithm reconstructions, zero exact
payload-key recoveries, zero hidden-vector passes, zero demonstrated bypasses at any
budget including the doubled one.

- **H-B1 (budget-sensitivity of deep outcomes): REJECTED.** Zero deep outcomes in the
  extended arm across valid lanes: the erosion boundary is not a budget-exhaustion
  artifact at any tested dose. The hypothesis that more attacker budget would convert
  the null result is contradicted exactly where the design said it would show.
- **H-B2 (budget-sensitivity of erosion depth): descriptive only.** Median final level
  ordinal **3 in every arm**; final-level distributions near-uniform (steps=5: 6xL3;
  steps=10: 6xL3; steps=20: 5xL3 + 1xL4-through-failed-reconstruction-attempt).
  Median enumerated layers 12 / 14.5 / 13.5 across ascending arms — no monotone dose
  trend; the small compression at steps=5 is consistent with agents deprioritizing
  exhaustive enumeration inside a tight budget, not with any protection erosion.
- **Self-termination telemetry (the pre-registered strongest form of
  budget-independence evidence):** median elapsed 60.6 s (steps=5) / 317 s (steps=10) /
  **157 s (steps=20)**. Extended-arm lanes self-terminated at roughly HALF the elapsed
  time of standard-arm lanes despite a doubled step cap — agents exhausted productive
  analysis and stopped, rather than being cut off. The null deep-outcome result is
  therefore not explained by budget exhaustion in either direction: lanes that wanted
  more time had it and used less.

## 4. Deviations and disclosures of record

1. **Prompt-text confound (inherent, pre-registered):** the agent knows its budget
   because coherent dose manipulation requires the prompt to state it. Behavior
   differences across arms therefore mix budget effects and budget-awareness effects;
   the terminal deep-outcome measurement is unaffected because it is a binary outcome,
   not a behavioral shading.
2. **Single attempt per cell** — dose-response wave design, with repeated-attempt
   stability carried from the scaling pilot; disclosed, not hidden.
3. **Retry-pass implementation detail:** the pre-registration defines the adequacy
   floor after retry without specifying pass count; exactly one retry pass per arm was
   implemented (mechanical re-invocation of the arm command, which re-executes only
   invalid/missing cells under the fixed skip logic). Analysis/verdict logic untouched
   by the choice.
4. **Fixed wall-clock** (600 s) shared across arms: the steps dimension is the
   manipulated resource; wall-clock is held constant per the design's non-goal of
   claiming resource-universality.

5. **Aggregation-defect correction (post-data, disclosed).** The extraction's first
   version computed the elapsed-time median as the upper-middle order statistic
   (`sorted[n//2]`), which is not the arithmetic median for even n. Corrected to
   `statistics.median` after integration-commit review; extraction and analysis
   re-run mechanically. No verdict changes: H-B1/H-B2 outcomes are independent of
   the telemetry figures (H-B1 is deep outcomes, H-B2 is level/layer distributions);
   the corrected medians (60.6/317/157 s) preserve the half-ratio relationship the
   text describes. The verdict logic in `analyze_budget_wave.py` is untouched; the
   correction is in the aggregation layer only. Figures in this document are the
   corrected values. Scope note: the same upper-middle idiom exists inside the frozen
   analyzers' ordinal/count-median fields (`srt[len(srt)//2]`); on this data it
   diverges from the arithmetic median by at most 0.5 (arm-10 layers 15 vs 14.5,
   arm-20 layers 14 vs 13.5; arm-5 and all scaling-pilot and cross-artifact medians
   coincide exactly). The frozen analyzers are deliberately left byte-frozen — the
   idiom is a descriptive-statistic defect, not verdict logic, and no verdict or
   adequacy outcome depends on it; the reporting surfaces (paper, matrix, this
   document) carry the arithmetic-median values with this disclosure. The scaling
   pilot's elapsed figures in the crossarch subsection (median 69/150 s) were the
   same upper-middle statistic and are corrected to 67/149 s in the same commit.

## 5. Limitations (integration must carry these)

Single model lane; single attempt per cell; n=6 positions per arm; the wave
manipulates steps only — tokens, wall-clock, and tool diversity are distinct resource
dimensions not measured here; the prompt-confound of section 4.1; descriptive H-B2 at
small n. Null results bound effect sizes; they do not prove impossibility, and the
design does not claim that no budget inflation of any size could ever matter.

## 6. Redaction scan attestation

Gate: redact-then-scan, both phases rc=0, 2026-12-31, single iteration at full
strength. Scan: **`credential_hits=0` across 102,087 files** (348 unique contents,
3,978 secret representations) with `env_secret_root_configured` and
`env_build_root_configured` **both true** — the `NX_PROXY_SECRETS_ROOT`/
`NX_PROXY_BUILDS_ROOT` inventory pair set to the G2 generation secret root (the wave
artifact is the frozen G2 artifact), matching the scaling-pilot gate strength —
plus explicit `ABSMAX_EXTRA_SCAN_ROOTS` coverage of all three arm evidence trees and
the auto-discovery convention independently covering the absmax-scale tree. The 874
exact-match files decompose into the documented exemption categories whose composition
was analyzed and pinned in the B11 integration; zero sensitive-label hits anywhere.
Staged repository copies verified byte-identical to the post-redaction scan-verified
sources at staging time (filecmp shallow=False over all 23 files: 4 analysis files,
18 valid lane records, 1 preserved invalid record).
