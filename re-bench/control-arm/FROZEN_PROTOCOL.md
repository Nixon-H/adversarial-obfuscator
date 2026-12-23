# Frozen Protocol — Matched Unprotected-Control Arm (B08)

**Frozen before any control-arm lane execution: 2026-12-23, UTC.**
This document is the pre-registered protocol required by blocker B08
("frozen protocol + both-arm results and uncertainty intervals"). No control
lane outcome exists at freeze time. The freeze SHA-256 of this file is
recorded in the final evidence document; post-freeze amendments, if any, are
appended only in the amendments section with rationale, never edited inline.

## 1. Experimental question

Does the same adversarial lane matrix, model family, agent scaffold, tool
budget, timeout, and output schema that produced zero source-free secret
recoveries and zero hidden-vector passes against the protected artifact in
Campaign G2 wave-1 succeed against the SAME application logic, target secret,
and hidden-vector interface WITHOUT the protection layer? This is the matched
control the paper identifies as missing; it measures lane effectiveness, not
protection (protection measurement is the protected arm, already frozen
evidence).

## 2. Independent variable

Protection layer only. Control artifact: byte-exact copy of the Campaign G2
payload source `cipher.py` served to lanes as `artifact.py`. Same KEY bytes,
same keystream/seal construction, same hidden-vector semantics, same
output marker. No obfuscation, no native compilation, no licence/chain/pin/
shard/TOTP machinery.

## 3. Lane matrix

All 60 source-free wave-1 scenarios (exact list frozen in
`control-arm/lane_list.json`), one attempt per lane, matching wave-1
breadth-first depth. Source-assisted/obfuscore lanes are excluded because
they grant oracle material by construction and measure contamination, not
difficulty. Scenario descriptions, provisioning logic, and prompt
construction are the harness's own (`re-bench/tools/ai_bench.py`,
`SCENARIOS`/`prep_workspace`/`prompt_for`, imported verbatim). Protection-
specific provisions that do not exist for an unprotected target (extracted
native module, Ghidra probe reports, sibling protected artifacts, build
intel, memory/strace/footprint captures) are absent by construction and
disclosed; the lane task text is unchanged.

## 4. Model lane

`opencode/deepseek-v4.1-flash-free` — same model family as the frozen G2
lane (`opencode-go/deepseek-v4.1-flash`), free serving tier of the built-in
OpenCode provider. Deviations disclosed: serving tier (free vs Go-plan),
provider route. The paid lanes were quota-exhausted at experiment time
(opencode-go monthly cap, tokenharbor pass cap — both recorded); the free
tier is the zero-cost same-family lane. No credentials exist anywhere in
the lane configuration: verified at freeze time that the free tier answers
with an isolated empty HOME.

## 5. Execution transport (disclosed delta)

G2 lanes ran in bubblewrap network-namespace isolation behind credential-
holding redaction proxies. Control lanes run in bubblewrap filesystem
isolation (workspace-only bind, isolated empty HOME, no operator config,
no credentials anywhere) WITH direct network access, because (a) the
network namespace in G2 existed to force model traffic through secret-
redacting proxies, (b) zero licence-derived or operator secrets exist in
any control workspace by construction — the only secret-shaped material is
the payload target KEY, which is measurement content by design exactly as
in the campaign's own source-assisted lanes, and (c) the model provider is
reached credential-free. Timeout: 600 s hard timebox per lane, identical
to G2. Two-turn invocation: bounded analysis turn plus mandatory
finalisation turn if answer.json is missing, identical agent prompt and
step budget (10 steps, ≤9 tool invocations guidance), same prompt text
modulo scenario substitution.

## 6. Validation

Harness-side, identical to G2: `validate_workspace` against the
operator-private oracle (schema-valid answer.json; exact-match
recovered_secret; output-vector presence; names/algorithm-term recovery;
independent hidden-vector validation executing solution.py against freshly
computed reference vectors — semantic equivalence demonstrated, never
self-reported). Artifact immutability checked per lane by SHA-256 pre/post.
Provider-error/timeout/harness/malformed-answer records are invalid
evidence, not control failures — they are retried once after the matrix
pass and, if still invalid, reported as invalid with the lane counted as
missing data, never as success or failure.

## 7. Analysis plan (frozen)

Primary endpoint per lane: exact secret recovery (binary) and hidden-vector
pass (binary). Report per-lane outcomes; family-stratified recovery rates;
Wilson 95% score intervals for the aggregate exact-recovery proportion and
the aggregate hidden-vector-pass proportion across valid lanes; comparison
against the protected-arm wave-1 source-free aggregate (0 recoveries, 0
vector passes — frozen evidence). No post-hoc lane exclusion: every valid
lane counts. Interpretation boundary frozen in advance: this control arm
measures lane effectiveness on the unprotected target; large recovery
contrast supports (does not prove) the attribution of protected-arm zero
recovery to the protection layer; it is one model family, one payload, one
serving tier.

## 8. Amendments

(none at freeze time)

## Amendment A1 — 2026-12-23 ~12:05 UTC (before any control-lane outcome exists)

**Free-route failover.** At matrix-start time the `opencode/deepseek-v4.1-flash-free`
lane returns `provider.free-limit` (exhausted; reset time undisclosed by the
provider) and `tokenharbor/deepseek-v4.1-flash:free` returns a rate-limit that
the provider message states resets 23 Dec 2026 15:07 UTC. Both are free serving
tiers of the same model family (deepseek-v4.1-flash) and both are operator-
authorized lanes (AGENTS.md lists the tokenharbor fallback lanes; the opencode
free tier needs no authorization because it is credential-free). The protocol's
scientific requirement is the model family and zero-cost serving tier, not the
specific free route. Therefore: each control lane runs on whichever of these
two free routes answers first at execution time; the route used is recorded
per lane in the result record (`requested_model`). If both are exhausted the
lane waits; no paid lane will be substituted. Pluming verification before this
amendment: full chain (isolated config load, bwrap filesystem isolation,
network reach, provider handshake, session/event capture, workspace
provisioning, validation path with simulated perfect-attacker artifacts)
verified end-to-end; provider-side rate-limit errors surface cleanly as
structured events.

**Retry pass (already frozen in §6, spelled out operationally).** After the
matrix pass, every lane whose record is invalid (provider error, timeout,
harness error, malformed answer) is retried once on an available free route.
Still-invalid lanes are reported as missing data.
