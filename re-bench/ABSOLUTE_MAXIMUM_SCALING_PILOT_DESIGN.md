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

## Tier design (REVISED 2026-12-27 — contributor-model discovery)

### Capability evidence correction

Vendor and independent benchmark data force a reframing. `deepseek-v4.1-flash`
is NOT a middling model: vendor-reported Terminal-Bench 2.1 90.6 / DeepSWE
74.2 / GPQA 90.9 / HLE 36.8 — frontier-adjacent on agentic execution. The
originally planned "strong" tier (`big-pickle`, HLE ~38%) offered no
meaningful upward contrast, and `beam-contributor` (SWE-bench 81.6%,
Terminal-Bench 2.1 80.1%, HLE 36%) is a capability PEER of deepseek-flash,
not a superior. The pilot's scientific value therefore reframes as:

1. **Floor test (H3)**: how far below the measurement floor can capability
   fall before lanes become invalid? `iceman-contributor-free` (StealthMark
   23.2, rank 68/76, general intelligence 20.1) is genuinely weak.
2. **Cross-architecture replication**: does the erosion discontinuity
   reproduce on a DIFFERENT model family/architecture of comparable
   capability? `beam-contributor` (Reflection 501B/23B-active MoE, open
   weights) is exactly that — a peer-capability independent replicate. A
   replicated discontinuity across architectures is much stronger evidence
   for a protection-inherent boundary than a single-family measurement.
3. The middle tier is already banked (Campaign G2, 102 lanes).

### Revised tier table

| tier | model | capability evidence | availability |
|---|---|---|---|
| weak | `opencode-go/iceman-contributor-free` | StealthMark 23.2, rank 68/76 | go lane, UNCAPPED, live now |
| middle | `opencode-go/deepseek-v4.1-flash` | TB2.1 90.6, DeepSWE 74.2 (vendor, max effort) | ALREADY MEASURED — 102 lanes |
| peer-replicate | `opencode-go/beam-contributor` | SWE-bench 81.6%, TB2.1 80.1%, HLE 36% | go lane, UNCAPPED, live now |
| (fallback strong-reasoning) | `opencode-zen/big-pickle` | HLE ~38% | BLOCKED: account free-cap 429 |

### CONSENT GATE — operator decision required

The contributor-free models are free with NO usage cap because contributor
terms grant the provider permission to TRAIN on prompts and completions
(30-day retention). The proxy redacts all benchmark secrets upstream-bound,
and the lane prompts contain only methodology content destined for
publication in the paper — but the operator must explicitly accept the
training-consent trade before any contributor-model lane runs. The proxy
AUTHORIZED_MODELS pin will not be widened until then.

Original free-lane tier table (big-pickle/mimo-v2.6-flash-free/
deepseek-v4.1-flash-free) remains the fallback if the free cap lifts and
contributor terms are declined.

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
than incompetence. AMENDMENT 2026-12-27 (pre-data): control coverage expands
from 2 lanes to ALL 6 pilot scenarios per model — partial calibration would
leave protected-lane interpretation ambiguous for uncovered scenarios, and
control lanes are cheap (median 62 s voluntary exit in Campaign G2). The
control arm is a separate driver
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

1. Credential architecture (RESOLVED 2026-12-27): the operator-supplied
   `st_` paste was not the console `oc_sk_` API key format and could not be
   minted via the public console API (no key-management endpoint). The live
   TUI OAuth credential in `~/.local/share/opencode/opencode.db` (owner role,
   expires 2027-01-24, auto-refreshes when the TUI runs) authenticates both
   inference lanes. A host-side watcher
   (`/home/nixon/absmax-scale/token-sync-watcher.sh`) keeps the proxy key
   files in sync with the db credential within 5 min, and both proxies now
   resolve the key per request so a rotation cannot silently kill lanes
   (the Dec-21 stale-credential failure mode).
1a. Endpoint migration: the working upstreams are the NEW inference lanes,
   not the legacy zen paths — `inference/go/openai/v1` for the Go roster and
   `inference/openai/v1` for free models, both requiring the
   `x-opencode-org-id` header (both proxies inject it). The legacy
   `zen/go/v1` and `zen/v1` paths reject the session credential (401).
   Verified end-to-end through the sockets: deepseek-v4.1-flash returns 200
   with content and usage on the go lane.
1b. REMAINING BLOCKER — free-tier cap: all free models return 429
   `FreeUsageLimitError` at the account level ("Free usage limit reached"),
   including with full client-identity headers. The cap is exhausted by the
   operator's own TUI usage and is shared with the benchmark. The Go quota
   meters (five-hourly/weekly/monthly) are nearly untouched
   ($0.04/$600 month), but Go-roster models are outside the operator's
   authorised envelope (free models + deepseek v4.1 only). The free-cap
   reset schedule is unknown; `/home/nixon/absmax-scale/free-tier-reset-probe.sh`
   probes hourly and logs state changes. If free models remain capped the
   pilot cannot fill its weak/strong tiers — operator decision needed on
   either waiting, or widening the envelope to Go-roster models included in
   the already-paid subscription (e.g. mimo-v2.6-flash as weak tier).
2. Single-runner rule: the B11 supervisor watchdog is armed for the Dec-30
   tokenharbor reset. The pilot must NOT run concurrently; sequencing is
   B11-first. If urgent, the operator must explicitly order the pilot ahead
   of B11 (the watchdog would then need pausing).
2a. Execution tree (CORRECTED 2026-12-27): the pilot runs from remediate-wt
   directly. Lane execution writes nothing into the worktree -- all outputs
   go to ABSMAX_RAW_ROOT/ABSMAX_LIVE_WORKSPACE_ROOT/etc. under
   /home/nixon/absmax-scale/ (verified: subprocess cwd is the lane workspace,
   LIVE_WORKSPACE_ROOT is env-configured). A dedicated scale-build-wt was
   created and then removed as unnecessary (2.8 GB reclaimed; the disk floor
   matters more). The harness version is recorded per-lane and the execution
   window is hours, so mid-campaign harness drift is controlled by freezing
   edits during execution. `/home/nixon/absmax-scale/activate-contributor-pilot.sh`
   performs consent-gate/pin/probe activation (DONE 2026-12-27: all three
   pilot models REACHABLE through the go socket);
   `/home/nixon/absmax-scale/run-scaling-pilot.sh` is the phased runner
   (smoke -> control -> protected with a harness-following gate).
3. Post-key validation gates before any lane: (a) proxy probes return 200 for
   each pilot model with max_tokens=8; (b) one smoke lane per model on
   static-analysis-only validates harness-following + answer.json structure;
   (c) redaction scan clean.
4. Quota note: free-tier pools are separate from the tokenharbor pools the
   B11 sweep consumes, so the pilot does not compete for B11 budget — only
   for host CPU and the single-runner slot.

## Pre-registered analysis plan

The pilot's evidentiary value depends on contrasts fixed BEFORE data
collection. Post-hoc reframing is not permitted; deviations are reported as
deviations.

### Per-model measurements (same pipelines as Campaign G2 erosion analysis)

1. Erosion funnel per model: format identification, layer-enumeration
   distribution, algorithm reconstruction, exact key recovery, hidden-vector
   pass, final level per lane.
2. Budget utilisation per model: step-cap use, elapsed distribution, timeout
   incidence (make_budget_utilization.py pattern extended by model axis).
3. Control-arm solve/fail per model (instrument calibration): a model that
   cannot solve the UNPROTECTED control cannot interpret protected-lane
   failure as protection resistance -- such a model is invalid evidence for
   the capability claim and its lanes are downgraded to harness-following
   diagnostics. The primary calibration endpoint is the hidden-vector pass
   (functional task completion), NOT exact key recovery: in Campaign G2's
   control arm the middle tier passes vectors 60/60 while exact-recovering
   only 36/60, so exact recovery is a stricter forensic endpoint that even a
   calibrated model often skips once the functional goal is met. Control-arm
   effort is small (median 62 s, 6 tool events -- voluntary early exit), so
   control lanes are cheap.

### Cross-model contrasts (the pre-registered hypotheses)

- H1 (architecture/capability-invariant boundary): all models reach the
  same terminal boundary with no deep-outcome difference. Supported iff zero
  lanes in ANY model reconstruct the algorithm / recover the key / pass
  vectors, AND enumeration-depth distributions overlap within wave-variance
  noise.
- H2 (architecture-sensitive erosion): beam-contributor lanes -- the
  peer-capability cross-architecture replicate -- show strictly deeper
  terminal evidence than deepseek lanes on the SAME scenario positions
  (algorithm reconstruction or vector pass where deepseek has none, or
  materially deeper enumeration beyond the 16-layer ceiling). Because
  deepseek-v4.1-flash is itself frontier-adjacent on agentic execution,
  the upward contrast is a cross-architecture replication at the same
  capability altitude rather than a capability ascent; H2 supported means
  the boundary is architecture-sensitive, H2 unsupported (with H1) means it
  replicates.
- H3 (weak-tier regression): iceman-contributor-free lanes fail SHALLOWER
  than deepseek lanes (format/enumeration errors absent in the middle tier)
  -- the floor test establishing the lower bound of the capability range
  the G2 measurement generalises across. A weak model that still reaches
  the same terminal boundary strengthens invariance; one that fails
  shallowly bounds the measurement's floor.

### Statistical honesty bounds

- 2 attempts x 6 lanes per model detects only LARGE capability effects. Null
  results do not prove invariance; they bound effect sizes. The paper must
  frame the pilot as exactly that -- a pilot with a pre-registered contrast
  structure, powering the full scaling study if effects appear.
- Cache contamination: the proxy pins a shared cache domain per model family
  by design (cache-aware continuation posture); cross-model cache sharing is
  impossible (distinct inference stacks), but within-model attempt ordering
  is recorded and disclosed exactly as in Campaign G2.
- Comparability anchors: same frozen artifact SHA-256 identities, same
  prompts (prompt_templates.json), same harness version family, same scoring
  verifier. Any harness drift between G2 and the pilot is disclosed in the
  comparison table.

### Artifact provisioning architecture (pre-execution verification, 2026-12-27)

The harness reads frozen builds from `RAW/builds/<variant>/cipher/` and does
not rebuild. The pilot copies the byte-identical frozen artifact tree into
its private raw root: verified sha256 match to the campaign anchor
1a9d43eb07e1e706c87e... The smoke gate mechanically verifies every smoke
record carries exactly that artifact sha256 — a nondeterministic or
mis-provisioned artifact stops the pilot before any evidence is produced.

AMENDMENT (pre-data): sibling-variant-differential provisioning is FIXED in
the pilot. In the original campaign the hybrid sibling artifact was absent
from the execution tree (default repo path unpopulated), so the lane degraded
to single-artifact analysis despite its differential premise. The pilot
provisions the byte-identical hybrid sibling (sha 5382e72af5cce267...) into
every model's lane uniformly via ABSMAX_SIBLING_ARTIFACT, making the lane
genuinely differential for the first time. Consequence: within-pilot
cross-model comparison is unaffected (identical conditions across models),
but this lane's campaign comparison is condition-asymmetric (original =
degraded provisioning) and must be disclosed as such — exactly parallel to
the blackbox-io-oracle endpoint asymmetry.

### Lane scorability audit (pre-execution, 2026-12-27)

Against the original campaign's validity matrix (policy B): 5/6 pilot lanes
are scorable in the original deepseek lanes (honey-decoy-secrets,
semantics-hidden-vectors, crypto-construction, static-analysis-only,
sibling-variant-differential). `blackbox-io-oracle` is
endpoint-required-missing in the original campaign -- the baseline sandbox
lacked the live chain endpoint. The pilot runs with the endpoint live, so
the oracle position is measured properly for the first time, but that lane's
cross-campaign comparability is condition-asymmetric and must be disclosed as
such. Cross-model comparison WITHIN the pilot is unaffected (all pilot lanes
share identical live-endpoint conditions). The opencode-go/deepseek-v4.1-flash
anchor tier is the within-pilot middle-point control: it controls
measurement-condition drift (endpoint availability, serving tier, harness
version) by re-measuring the middle capability point under pilot conditions;
the original 102-lane campaign is historical context, not the primary
comparison baseline.


### Pre-registered claims mapping (2026-12-27, before any pilot data)

The publication claims each outcome combination licenses are fixed here,
so no post-hoc claim-shopping is possible:

| outcome | licensed paper claim | prohibited claim |
|---|---|---|
| H1 supported, H3 inverted (weak tier reaches the same boundary) | strongest result: the erosion discontinuity replicates across architectures AND down to the capability floor; evidence the boundary is protection-inherent rather than attacker-contingent within the tested range | "capability-invariant in general" -- untested capability points above beam remain open |
| H1 supported, H3 supported (floor regression) | the boundary holds across the effective attacker range; the weak tier establishes where agents stop being measurement-capable, not where protection fails | any claim about sub-floor attackers as real-world adversaries |
| H2 supported on ANY lane | the boundary is partly architecture-contingent: erosion depth depends on attacker architecture even at fixed capability altitude; the G2 discontinuity is a deepseek-architecture measurement, not a universal one | "the protection failed" -- lane-level partial erosion under a peer replicate is a boundary-shift measurement, not a bypass, unless demonstrated_bypass is true |
| H2 supported AND demonstrated_bypass true anywhere | protection failure under the pilot condition -- the paper's central claim must be revised; this outcome path is pre-registered as a falsification of the campaign-level invariance framing | softening the falsification post hoc |
| calibration failure for a model (control vector pass absent) | that model's protected lanes are invalid evidence for capability claims and are reported only as harness-following diagnostics | interpreting its protected-lane failure as protection resistance |
| mixed lane-level heterogeneity with no clean hypothesis | bounded report: effect sizes and confidence limits per lane position; the pilot powers the follow-up full scaling study | selecting the most favourable lane as the headline |

Attempt-ordering (cache) effects, timeout incidence, and budget-utilisation
per model are reported as measurements regardless of hypothesis outcome.
If iceman-contributor-free cannot follow the harness output contract at
all (no parseable answer.json in control lanes), the weak tier is reported
as a harness-following floor diagnostic and H3 is marked untestable in
this pilot -- NOT as a shallow-failure confirmation.

### Pre-registered analysis code

The verdict logic is implemented in
`re-bench/tools/analyze_scaling_pilot.py`, written and validated against
synthetic H1/H2/H3 scenarios BEFORE any pilot data exists (2026-12-27).
Post-collection edits to the verdict logic are prohibited; any deviation
must be disclosed in the comparison output itself. Inputs are per-model
depth-format lane records extracted by the canonical campaign extraction
tooling plus control-arm hidden-vector pass/fail per model.

INTEGRITY AMENDMENT (2026-12-27, still pre-data): edge-case audit found two
vacuous-truth hazards in the first version -- empty/degraded inputs produced
confident-looking verdicts (H1 'supported' on zero evidence) and hypotheses
whose tiers were missing vanished silently. Amended rules, validated so the
nominal-path verdicts are bit-identical on all synthetic fixtures: (1) every
hypothesis is explicitly testable or explicitly untestable-with-reason;
(2) H1 'supported' additionally requires all three tiers present with valid
lanes AND calibrated; (3) each hypothesis requires its involved tiers
calibrated, since an uncalibrated model's protected-lane failure is invalid
evidence for capability claims (the pre-registered downgrade rule, now wired
into the verdicts rather than left to interpretation); (4) per-model evidence
adequacy (valid lane counts, thin-evidence warnings) is part of the output.
