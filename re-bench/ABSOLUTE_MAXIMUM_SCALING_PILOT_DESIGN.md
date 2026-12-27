# ABSOLUTE MAXIMUM capability-scaling pilot — design (2026-12-27)

## Scientific question

Does the erosion discontinuity measured in Campaign G2 (universal enumeration,
zero reconstruction across 64 zero-knowledge lanes on `deepseek-v4.1-flash`)
depend on model capability? Three outcomes are distinguishable:

1. **Capability-invariant boundary**: all tiers die at the same concealed-secret
   boundary — strengthens the protection claim (the boundary is cryptographic,
   not capability-contingent) and is the publishable headline either way.
2. **Capability-sensitive erosion**: a stronger-reasoning model penetrates
   further (deeper algorithm reconstruction, vector passes) — yields an erosion
   ordering and the first measured capability gradient against layered
   industrial protection in the literature.
3. **Weak-tier regression**: a weaker model fails earlier (format/enumeration
   errors) — establishes the lower capability bound for even reaching the
   measurement floor.

Any of the three is a novel published result; the measurement is decisive
because Campaign G2 already banked the middle tier at 102 lanes.

## Authorisation envelope (operator, 2026-12-27, verbatim intent)

"only 4.1 not pro or any tier model, free models and 4.1 that's it"

- ALLOWED: deepseek v4.1 family (flash, flash-free, :free, -1017) and
  zero-cost free-tier models.
- EXCLUDED: deepseek-v4-pro (explicitly), all paid/subscription tier models
  (kimi/glm/qwen/claude/gpt/gemini/grok etc.), all kern lanes (upstream dead),
  hy4 lanes (standing retirement rule — hy4-flash-free exists but is NOT
  re-authorised).

## Tier design

| tier | model | rationale |
|---|---|---|
| weak | `opencode-zen/mimo-v2.6-flash-free` | zero-cost, sub-flash capability class |
| middle | `deepseek-v4.1-flash` | ALREADY MEASURED (Campaign G2, 102 lanes) |
| strong-reasoning | `opencode-zen/big-pickle` | zero-cost stealth-free; independent benchmarks show stronger reasoning than DS-flash (HLE 38% vs 23%) though weaker agentic execution — exactly the interesting RE comparison |
| sanity | `opencode-zen/deepseek-v4.1-flash-free` | same family free variant — cross-checks service-tier comparability of the middle point |

## Lane selection (6 protected + 2 control per model, 2 attempts each)

Protected lanes chosen for discriminating power from the erosion analysis —
same frozen artifacts, same positions, same prompts as Campaign G2:

| lane | why |
|---|---|
| honey-decoy-secrets | deepest zk penetration (L4 outlier); decoy friction |
| semantics-hidden-vectors | deepest zk penetration (L4 outlier); vector endpoint |
| crypto-construction | concealment-terminal; transcript-characterised |
| static-analysis-only | deep static lane; transcript-characterised |
| sibling-variant-differential | 16-layer enumeration ceiling lane |
| blackbox-io-oracle | lowest enumeration (6 layers); oracle-style position |

Control lanes (unprotected-arm equivalents where available): instrument
calibration — verifies each model can solve the underlying task absent
protection, so protected-lane failure is attributable to protection rather
than incompetence. The control arm is a separate driver
(`/home/nixon/absmax-bench-g2/control-arm/control_driver.py`, variant
`unprotected-control`, fixed unprotected artifact) covering the same scenario
names; adapt it per-model post-key (small diff: model parameterisation).

Pilot size: (6+2) lanes x 2 attempts x 3 models = 48 lane-runs, ~4 min median
each, serialised at --parallel 2 ~= 2-3 h wall time per sweep round.

## Infrastructure state (prepared 2026-12-27, not yet active)

- `re-bench/tools/opencode_zen_unix_proxy.py` — zen/v1 variant of the Go proxy,
  identical redaction/secret posture; AUTHORIZED_MODELS pinned to exactly the
  three envelope models. Nothing else can pass even with a valid key.
- `re-bench/tools/ai_bench.py` — endpoint family routing `opencode-zen/` ->
  `('evm.sock','opencode-zen.sock')`; sandbox provider config block; MODELS
  list extended; fail-closed containment for secret-bearing lanes
  (`opencode-zen-runtime-secrets-blocked-redacting-proxy-unavailable`) with
  readiness probe `opencode_zen_redacting_proxy_ready()`.
- Execution shape (mirrors B11):
  `python3 re-bench/tools/run_profile_matrix.py --model opencode-zen/<model>
   --matrix-id g3scale1 --variants absolute-native-only
   --scenarios <6-lane list> --attempts 2 --parallel 2`
  Records namespace per serving model, so all three models can share one
  matrix-id without collision.

## Blockers and sequencing constraints

1. BLOCKED on operator action: the opencode console API key in
   `/home/nixon/absmax-tokenharbor-proxy/opencode-go.key` is dead (401 since
   ~2026-12-21/26; last success Dec ~20). A fresh console key must be minted
   (console.opencode.ai -> workspace -> API keys). The zen proxy reads
   `opencode-zen.key`; confirm whether one console key serves both go and zen
   endpoints — probe after refresh.
2. Single-runner rule: the B11 supervisor watchdog is armed for the Dec-30
   tokenharbor reset. The pilot must NOT run concurrently; sequencing is
   B11-first. If urgent, the operator must explicitly order the pilot ahead
   of B11 (the watchdog would then need pausing).
2a. Execution worktree: the pilot must run from a fresh worktree of the
   integration branch carrying the zen harness support (commit 6d0aea89 or
   later) -- NOT b11-build-wt, whose harness predates the zen routing. Create
   e.g. scale-build-wt after the B11 sweep completes and the push lands.
   `/home/nixon/absmax-scale/activate-zen-pilot.sh` performs key/proxy/probe
   activation; smoke lanes then run per the command shape in the script.
3. Post-key validation gates before any lane: (a) proxy probes return 200 for
   each pilot model with max_tokens=8; (b) one smoke lane per model on
   static-analysis-only validates harness-following + answer.json structure;
   (c) redaction scan clean.
4. Quota note: free-tier pools are separate from the tokenharbor pools the
   B11 sweep consumes, so the pilot does not compete for B11 budget — only
   for host CPU and the single-runner slot.
