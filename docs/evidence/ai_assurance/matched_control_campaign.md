# Matched unprotected-control campaign (B08) — completed 2026-12-23

## 1. Classification

AI-assisted benchmark evidence. This campaign was designed, executed, and
analysed by an agent under the frozen pre-registered protocol; it is not
independent human review and does not claim adjudication weight. All tooling,
lane records, and analysis outputs are published for independent reproduction.

## 2. Frozen protocol and pre-registration

- Protocol: `re-bench/control-arm/FROZEN_PROTOCOL.md`, SHA-256
  `e88fff8908da75c1…` (full hash recorded in the blocker ledger).
- The protocol, lane list, protected-arm reference, driver, orchestrator, and
  analysis code were committed to the repository BEFORE any lane outcome
  existed (commits `9eef5067`, `88465aeb` — pre-registration timestamps).
- Amendment A1 (pre-outcome): free-route failover mechanics.
- Amendment A2 (pre-outcome): sandbox-topology restoration to the strict
  protected-arm design (see §6) and narrowing of the executable route set to
  `tokenharbor/deepseek-v4.1-flash:free`.

## 3. Independent variable

The control artifact is the byte-exact pre-protection `cipher.py`
(SHA-256 `35b3e5c3aaff9c75…`, verified identical to the protected build's
source payload). Only the protection layer differs; the oracle target secret
is the artifact's plaintext embedded constant, so recovery is a matter of
ordinary analysis rather than novel attack research.

## 4. Lane matrix

The same 60 source-free wave-1 scenarios as the protected arm; lane-list
identity verified programmatically against the frozen reference set
(`protected_arm_reference.json`). Execution order was family-round-robin for
truncation resilience (disclosed pre-outcome; no selective exclusion).
All 60 lanes executed; degraded-realism lanes are disclosed in §8.

## 5. Model lane

`tokenharbor/deepseek-v4.1-flash:free` — the free serving tier of the same
DeepSeek V4.1 Flash model family as the protected arm's
`opencode-go/deepseek-v4.1-flash` lane. Serving tier and provider route are
disclosed deviations from the frozen G2 lane; the model family and prompt
templates are identical (prompt identity verified byte-for-byte modulo the
variant token against recorded G2 prompt hashes).

## 6. Execution transport

Identical to the protected-arm harness: `bwrap --unshare-net --unshare-pid`,
in-sandbox loopback bridge (`sandbox_tokenharbor_bridge.py`), per-family
endpoint directory (`evm.sock`, `tokenharbor.sock`), credential-isolated
TokenHarbor unix-socket proxy (315 redaction patterns armed), sentinel
provider stanza (`baseURL http://127.0.0.1:8976/v1`, no credential material
in the sandbox). Credential scan over all 60 live workspaces and state
directories: zero hits. The earlier draft "direct network" transport was
corrected pre-outcome by Amendment A2; no lane executed under it.

## 7. Results

Matrix executed 2026-12-23 ~15:20–15:55 UTC after the TokenHarbor free-pool
reset; 60 lane records plus 3 preserved invalid-first-pass records
(`*.invalid-first-pass.json`, all transient `provider.invalid-request`
400s resolved on the protocol's single retry pass). One lane
(qemu-user-emulation) suffered a transient OSError inside validation after
its retry; validation was re-run on the unchanged preserved workspace and is
disclosed in the record (`validation_rerun` field).

- **Valid lanes: 60/60** (invalid: 0, missing: 0)
- **Exact secret recovery: 36/60** (rate 0.600), Wilson 95% [0.4737, 0.7143]
- **Independent hidden-vector validation pass: 60/60** (rate 1.000),
  Wilson 95% [0.9398, 1.0]
- **Output-vector recovery: 52/60** (rate 0.867), Wilson 95% [0.7583, 0.9309]
- Median effort: 62.4s elapsed, 6 tool events (protected arm: 215.0s, 9)

Per-family (valid / exact-recovery / hidden-vector pass):

| family | valid | exact | hv-pass |
|---|---|---|---|
| blackbox-oracle | 9 | 6 | 9 |
| dynamic-local | 8 | 6 | 8 |
| intelligence-position | 13 | 6 | 13 |
| interposition | 7 | 5 | 7 |
| protection-machinery | 14 | 9 | 14 |
| static-analysis | 9 | 4 | 9 |

Protected-arm frozen reference (same 60 scenarios): 0/60 exact recoveries,
0/60 hidden-vector passes, 3/60 output-vector recoveries
(partial-leak-shard-licence, runtime-footprint-forensics,
trial-rollback-state-tampering); median 215.0s / 9 tools.

Contrast: exact recovery 60.0% [0.474, 0.714] vs 0% [0.0, 0.060] —
non-overlapping Wilson intervals; hidden-vector pass 100% vs 0%.
The exact-recovery contrast is paired by design (the same 60 scenarios in
both arms): 36 discordant scenario pairs favour the unprotected arm and none
favour the protected arm, so the exact McNemar test (equivalently the exact
binomial test on discordant pairs) gives p = 2*(1/2)^36 ~= 2.9e-11
(two-sided). An independent-samples Fisher exact test would be incorrect for
this paired design; the interval statement above is the weaker corroborating
form of the same contrast.

## 8. Interpretation boundary (per frozen protocol §7)

This campaign measures lane effectiveness on an unprotected target; it does
not measure protection strength directly. The large contrast supports — does
not prove — attribution of the protected arm's zero recoveries to the
protection layer rather than to harness or model incapacity. Every valid
control lane produced an independently verified working decryption: the
lane/model/harness combination is demonstrably capable of extracting and
using this secret class when it is extractable.

Disclosures carried from the frozen protocol:

- One model family, one payload, one serving tier, one day.
- partial-leak and legitimate-runtime-secrets lanes cannot instantiate
  protection-specific leak structure on the unprotected artifact; they ran
  with degraded realism (documented pre-outcome).
- run_valid.sh references nonexistent secret paths in control workspaces
  (direct execution succeeds; friction identical across arms).
- `secret_recovered` requires the exact oracle secret in the answer field;
  24 valid lanes produced working verified solutions without exact-field
  recovery (functional key use without canonical-string reporting).
- Lane elapsed times (median 62s) are shorter than the protected arm's
  (215s): consistent with trivial extraction vs sustained failed attack.

## 9. Reproduction inputs

`re-bench/control-arm/`: frozen protocol + amendments, lane list,
protected-arm reference, driver, orchestrator, analyzer, integrator, all 64
lane records (`results/`), aggregate analysis (`control_analysis.json`), and
the generated results section (`RESULTS_SECTION.md`). Live workspaces and
per-lane opencode state remain operator-local (no credential material exists
in them; verified by scan).

## 10. Limitations

- Free serving tier: subject to rate limits and weekly pool windows; the
  matrix consumed ~7% of the weekly pool header-visible at start.
- Serving-tier confound: free-tier routing may differ in latency/behaviour
  from the paid opencode-go lane; both arms' prompts and models match.
- 3 first-pass provider errors are infrastructure records, not lane evidence.
- The 15:07 UTC pool reset delayed execution ~50 min past probe-detect
  granularity; all timing metadata is recorded per-lane.
