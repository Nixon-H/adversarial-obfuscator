# Scaling-pilot amendment: weak-tier substitution (post-hoc pre-registration)

Date: 2026-12-31. **Deviation disclosure (mandatory):** this amendment is
written AFTER the scaling-pilot data collection completed. It is a post-hoc
pre-registration: it is frozen before any substitute-tier lane executes and
before any substitute-tier outcome of any kind is observed, but it is not
contemporaneous with the original pilot pre-registration. The paper must
describe the weak-tier evidence as collected under a post-hoc amendment, with
this document as the deviation-of-record.

## 1. Why substitution is needed

The pilot's weak tier (iceman-contributor-free) is systematically unavailable:
uniform upstream content filtering blocked every request in every position
including controls — invalid evidence of record, correctly classified as tier
absence. H1/H3 were untestable in consequence. Separately, the originally
scoped fallback free lanes (big-pickle/mimo via opencode-zen) are quota-capped
at the provider account level (HTTP 429 FreeUsageLimitError continuously since
2026-12-27, hourly probe log of record). The operator directive of 2026-12-31
authorizes autonomous execution with free models where available, falling back
to deepseek-v4.1-flash only where no free lane exists.

## 2. Substitution rule (frozen)

The weak-tier lane set executes against the FIRST of the following tiers that
becomes available, checked in this order:

1. `opencode-zen/big-pickle` — the originally scoped fallback strong-reasoning
   free lane (weaker than deepseek-flash on published capability evidence)
2. `opencode-zen/mimo-v2.6-flash-free` — the originally scoped fallback free lane
3. `opencode-go/iceman-contributor-free` — the original weak tier, in case its
   content-filtering posture changes

Availability is defined operationally: a probe request through the benchmark
proxy returns a non-429, non-content-filtered completion. The hourly free-tier
probe infrastructure performs detection; lane execution begins only after a
successful probe of the specific model.

If no free tier becomes available within the campaign window, the weak-tier
evidence remains absent and H1/H3 remain untestable — the same terminal state
as now, disclosed identically. deepseek-v4.1-flash is NOT a weak-tier
substitute scientifically (it is the frontier-adjacent lane of record) and is
never used as one regardless of operator fallback authorization, which applies
to lanes where the tier is not the independent variable.

## 3. Lane design (frozen)

Exactly the pilot structure on the substitute tier: the six zero-knowledge
positions x 2 attempts on the frozen G2 artifact (sha256 1a9d43eb07...),
same harness, same prompts, same budget envelope, same validity rules, plus
the unprotected-control calibration lanes for the substitute tier (the control
carryover reasoning does NOT extend across models — calibration is per-model
by construction).

## 4. Verdict logic (frozen, unchanged)

H1/H3 verdicts apply exactly as the original pilot pre-registration and its
pre-data amendments, with the substitute tier in the weak-tier role. The
capability ordering assumption (substitute tier weaker than deepseek-flash)
is a design assumption of record, not a measured fact; if post-hoc capability
evidence contradicts it, the interpretation degrades to tier-heterogeneity
evidence and says so.

## 5. Execution constraints

Single-runner serialization with the other authorized campaigns (cross-artifact,
budget wave, beam matrix). The weak-tier lane set runs LAST in the chain unless
a free tier becomes available earlier, in which case it may preempt the beam
matrix (the matrix is marginal-strengthening; the weak tier bounds an open
scientific dimension). Redaction gate and integration rules as all campaigns.
