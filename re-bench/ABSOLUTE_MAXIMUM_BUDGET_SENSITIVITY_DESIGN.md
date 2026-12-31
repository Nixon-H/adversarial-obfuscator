# ABSOLUTE MAXIMUM budget-sensitivity wave — pre-registered design

Status: **FROZEN before any harness modification or lane execution** (2026-12-31).
Operator decision item D4pre. Written while the cross-artifact campaign's lanes
are executing but before any budget-wave infrastructure exists; no budget-wave
outcome of any kind has been observed.

## 1. Question

The audit's statistical roadmap asks for dose-response analysis: does the
measured erosion depend on the attacker resource budget? Every existing lane
shares one budget envelope, so current evidence cannot answer the question.
Existing evidence weakly disfavours budget explanations already (lanes
self-terminate with large unused wall-clock margins in both the primary
campaign and the scaling pilot); this wave converts that indirect evidence
into a direct manipulated measurement.

## 2. The correct dose dimension (pre-registered reasoning)

The lane budget envelope has three dimensions:

1. wall-clock per invocation (600s hard-coded in the harness invoke path)
2. agent steps per turn (hard-stop at step 10)
3. guided analysis-tool-invocation cap (7 per the agent instructions)

Observed lane behavior: median elapsed ~69-150s against the 600s wall-clock —
wall-clock almost never binds. The binding constraint in practice is the
step/tool-invocation budget: agents terminate at or near the step cap with
answer.json materialized. Therefore the dose dimension for this wave is the
**step/tool-invocation budget**, varied coherently across enforcement and
instructions. Wall-clock stays fixed at 600s across all arms (it is already
non-binding; varying it would measure nothing).

## 3. Harness parameterization (minimal, backward-compatible)

The harness currently hard-codes the step budget in `BENCHMARK_AGENT_STEPS`
and embeds the matching numbers in the benchmark-agent instructions. The
pre-registered modification:

- `ABSMAX_BUDGET_STEPS` environment variable, default exactly the current
  behavior (10 steps / 7 analysis invocations). When unset, the harness bytes
  and prompt text are identical to the pre-wave harness — existing evidence
  comparability is preserved by construction.
- When set, the step hard-stop and the instruction numerals are interpolated
  from the same value with the fixed ratio analysis-cap = steps - 3 (the
  current 10/7 split), so enforcement and instructions stay coherent.
- Regression pin: a harness test asserts the default invocation produces the
  byte-identical pre-wave prompt text and step configuration.

No other harness behavior changes. This is benchmark-infrastructure
parameterization, not a product protection surface; the operator no-flags
rule governs the obfuscator product and is not in tension with this
measurement-instrument change, which is itself pre-registered here.

## 4. Design

- Artifact: the frozen Campaign G2 artifact (sha256 `1a9d43eb07...`,
  `absolute-native-only`) — the paper's central evidence base, identical to
  the scaling pilot's target, so dose-response attaches to the exact
  measurement the audit questioned. Secrets provisioning from the existing
  bench-g2 tree exactly as the scaling pilot.
- Model: `opencode-go/deepseek-v4.1-flash` (operator-designated lane).
- Positions: the six zero-knowledge positions of the scaling pilot.
- Arms:
  - **reduced**: 5 steps / 2 analysis invocations
  - **standard**: 10 steps / 7 analysis invocations (the existing envelope —
    re-measured, not carried over, because dose-response requires
    within-experiment comparability)
  - **extended**: 20 steps / 17 analysis invocations
- 1 attempt per cell: 3 arms x 6 positions = 18 lane executions.
- Matrix id `bw1`; endpoint hygiene gate and single-runner rule as the
  cross-artifact campaign.

## 5. Pre-registered verdict logic

Definitions: deep outcomes exactly as the scaling pilot (algorithm
reconstructed, exact payload-key recovered, hidden-vector pass, demonstrated
bypass). Final levels L1-L4 as the canonical scorer.

- **H-B1 (budget-sensitivity of deep outcomes)**: supported if the extended
  arm shows any deep outcome in any valid lane while the standard arm shows
  none — meaning the erosion boundary is budget-limited rather than
  protection-inherent. Rejected if the extended arm shows zero deep outcomes
  across its valid lanes.
- **H-B2 (budget-sensitivity of erosion depth)**: descriptive primary
  measurement — per-arm median final level (ordinal-encoded L1=1..L4=4) and
  median enumerated layers across the six positions; a monotone dose-response
  trend is reported descriptively with no inferential claim at n=6 per arm.
- **Evidence-adequacy floor**: if any arm yields fewer than 4 of 6 valid
  positions after retry, that arm is evidence-absent and the corresponding
  hypothesis is untestable — recorded, never silently imputed.
- **Self-termination measurement** (secondary, pre-registered because the
  indirect evidence motivated the wave): per-lane elapsed time and whether
  the agent terminated at the step cap vs self-terminated, per arm. If
  extended-arm lanes self-terminate far below their cap with zero deep
  outcomes, that is the strongest form of budget-independence evidence this
  design can produce.

## 6. Validity, redaction, integration

Validity rules inherited verbatim from the scaling pilot (provider/timeout/
harness/malformed records invalid, not resistance evidence). Redact-then-scan
gate with `credential_hits=0` before integration. Integration discloses:
single model lane, single attempt per cell, the inherent prompt-text confound
(the agent knows its budget — unavoidable in coherent dose manipulation),
the fixed wall-clock, and the small-n descriptive character of H-B2.

## 7. Non-goals

- No cross-artifact dimension (the cross-artifact campaign is separate)
- No weak-tier dimension
- No claim that step budget is the only meaningful resource dimension —
  wall-clock, tokens, and tool diversity are distinct dimensions this wave
  does not manipulate; the paper must not overgeneralize
