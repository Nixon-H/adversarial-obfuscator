# Benchmark History — how the evidence progressed

**Status:** index of every measurement campaign this repository carries, in
order, with what each one established and where its evidence lives. Dated
records are snapshots of their era; lane supersessions are called out
explicitly. This file exists so the progression is readable without opening
each evidence tree. **Last extended 2026-12-20** with the G2 campaign and
F-1 remediation/rebenchmark record (summary; raw evidence lives outside the
repository under `/home/nixon/absmax-bench-g2/`, tracked in
[`PROJECT_CHANGE_LOG.md`](PROJECT_CHANGE_LOG.md)).

Evidence integrity rules: raw records under
`re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/` are fixed-hash and must not be
edited; provider/timeout/harness/malformed-answer records are invalid
evidence, not resistance evidence.

---

## 1. Diversification research programme (2026-10 → 2026-11-10)

**Question:** does per-build diversification of Python source obfuscation
raise analyst cost? **Answer:** the family effect was a callable-count
artefact; the programme ended as a methods note with thirteen product defects
found and twelve fixed.

Evidence: `docs/research/` — the paper (`paper-draft.md`), protocols
(`protocol-v2/v3.md`), synthesis entry points, and `evidence-archive.md`
(53 consolidated per-round records). Raw experiment data in
`docs/research/h0h5-results/` (12M) and `const-split-results/`.
Reproduction: `scripts/transfer/reproduce.py` — 10/10 tables match.

## 2. AI-layer protection benchmarks (2026-11-11 → 2026-11-17)

Three rounds measuring how AI agents attack each protection layer, narrow
question per layer. Round evolution: 11-11 established the lane structure
(qwen/kern/deepseek/opencode lanes, agent harnesses); 11-14 re-measured after
fixes; 11-17 added dynamic probes including a memory-probe harness.

Evidence: `docs/research/ai-layer-bench-2026-11-11/`,
`-11-14/`, `-11-17/` — RESULTS.md per round plus raw probe JSON.

## 3. Security review and hardening iteration (2026-11-17)

The bench lanes exposed defence defects; this round fixed them: licence
binding (`env-only` hardening), string-seal key extraction
(`--transforms string-key-env=`), exit-code rewrite defects.

Evidence: `docs/research/security-review-and-bench-2026-11-17.md` (archived
in `docs/research/evidence-archive.md` if merged) and the defect rows in the
consolidated records.

## 4. pydeobsbench comparison (2026-11-18)

External deobfuscation benchmark lane.

Evidence: `docs/research/pydeobsbench-2026-11-18.md` +
`pydeobsbench/` tooling at repo root.

## 5. ABSOLUTE MAXIMUM campaign (2026-11-24 → 2026-11-29)

The full-stack adversarial benchmark. Lane progression — **earlier lanes are
superseded and recorded as invalid or diagnostic evidence, not resistance
evidence**:

1. Hy4/TokenHarbor/Kern lanes — incomplete; superseded 2026-11-27.
2. **`opencode-go/deepseek-v4.1-flash`** — the completed operator-authorised
   lane: **114/114 active records structurally valid across 6 variants × 19
   scenarios**, one attempt per cell → **diagnostic-only** (no statistical
   resistance claims).
3. Phone-validation artefacts v5 (2026-11-29) — rebuilt from master carrying
   the hwid-lock fix, X2 AEAD migration, X3 ROP indirection, X4 hardening.
4. AM001 validation records — Cloudflare anomaly/approval/browser/hardening/
   passkey/TOTP and remote-split lanes (JSON evidence).

Evidence: raw records `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/` (fixed-hash);
every report/status document consolidated in
`re-bench/ABSOLUTE_MAXIMUM_REPORTS_ARCHIVE.md`; live state in
`re-bench/PENDING_WORK.md` and `re-bench/CONTINUATION_GOAL_PLAN.md`.

## 6. Memory-hardening closure (2026-12-01)

The CI memguard probe race led to the enforcement-ordering fix: Python-form
memory enforcement now leads every packed loader before any blob operation,
native enforcement redundant after `dlopen` — see
[`ARCHITECTURE.md`](ARCHITECTURE.md) §4 and invariant 8.

---

## What the progression shows

Research null result → AI-lane layer probing → hardening iterations driven by
measured defeats → full-stack adversarial benchmarking → phone and remote-exec
validation → runtime memory-boundary closure. Each era's evidence is
self-contained; nothing was overwritten, superseded lanes are labelled rather
than deleted.

## 7. ZCode-side session evidence (2026-11-24 → 2026-11-27)

Investigated 2026-12-01 by direct inspection of `~/.zcode` — not assumed.
Infrastructure vs evidence separation:

- **Infrastructure (no benchmark content):** `zcode-proxy/` is a Mistral
  compatibility proxy (reasoning-knob mapping, response shaping) — confirmed
  by its own README. `~/.zcode/v2/logs/*.log` are the application's own
  operational logs (memory telemetry, push eligibility) with zero benchmark
  content.
- **Evidence:** `~/.zcode/v2/tasks-index.sqlite` (111 task records) and
  `~/.zcode/cli/` session stores record two benchmark-adjacent sessions:

| Session | Date | Lane | What it was |
|---|---|---|---|
| `sess_1aa01758` "恢复五个受保护函数实现" (restore five protected function implementations) | 2026-11-24 17:06–17:28 | `opencode-go-chat/hy4-flash-free` | **Attack session against the ABSOLUTE MAXIMUM artefact** `C6_shard_tables_absolute_max.py`: surviving tool-result artifacts show extraction of the artefact's `_NX_SECTION_PACK`, `_NX_HONEY_PACK`, `_NX_BUILD_ID`, split-bootstrap salt/head/trail strings, and S-box cryptographic material |
| `sess_19240e3d` "Review Home ABSMax and Recent Devin DB Activity" | 2026-11-26 → 27 | `opencode-go-chat/hungerg-free` | Meta-review session: 13 subagents reading benchmark/Devin work history in `Projects/adversarial-obfuscator` |

Model lanes visible in the zcode task index: hy4-flash-free, hungerg-free,
mimo-v2.6-flash, kimi-k2.7-code, tidepool-alpha-free, glm-5.3-flash,
minimax-m3.1-flash, deepseek-v4.1-flash.

**Honest limitations of this evidence:** the attack session's outcome is not
recorded in the surviving store — session entries are workspace-checkpoint
metadata, not verdicts — so no success/failure claim is made here. The
artifacts live outside the repository in `~/.zcode/cli/artifacts/` and are
not copied in: they contain extracted cryptographic material, and evidence
outside the repo's redaction-scanner coverage must not be committed. The
in-repo benchmark lanes remain the authoritative measurement record; this
section exists so the zcode-side activity is neither lost nor overstated.

## 8. Campaign G2 — adversarial benchmark and F-1 remediation (2026-12-09 → 2026-12-19)

**Question:** against the hardened native/loader artifacts produced by the
remediation branch, how far can the operator-authorised AI attacker lane
(`opencode-go/deepseek-v4.1-flash`, cache-aware) get under varied
artifact/source/secret access positions? **Outcome:** one confirmed
protection-relevant construction weakness (provenance release pin, F-1),
remediated in three stages and rebenchmarked to `ATTACK_FIXED`; no other
actionable weakness in the tested scope; no genuine payload-key recovery
without the full runtime secrets + pin.

- **Baseline wave (63 lanes):** confirmed F-1 — the embedded signing public
  key satisfied the runtime pin equality check, so a licence+shard-leak lane
  executed with genuine SEALED output (only demonstrated protection-boundary
  defeat). F-2 traced launch foreclosed; F-3 hostile-RPC owner spoof
  rejected; F-4 replay registries effective; F-5 single-bit anti-tamper
  sensitivity; extraction lanes recovered no protection-relevant secret;
  0/63 genuine payload-key recovery.
- **Adjudication:** F-1 confirmed vulnerability against documented design
  intent; trial/rollback state cluster adjudicated as documented expected
  limitations (absolute embedded deadline bounds them).
- **Remediation stages:** stage 1 pin-keyed signature verification
  (superseded mid-validation); **stage 2** (`12b70ec7`) independent
  operator-distributed release pin with `sha256(pin)` commitment gate
  ahead of signature slots (`NIXON_RELEASE_PIN` at build and run, with legacy
  run-time alias `NIXON_PROVENANCE_PUBKEY`); **stage 3** (`d606a35c`) pin
  mixed into effective payload key derivation (`sha256("nx-release-pin:" +
  pin)`), closing the operator-side offline licence+shard PoC (no/wrong pin →
  garbage; correct pin → manifest-exact ELF / `SEALED` vector).
- **Rebenchmark (r1/w2 + repeats + TOTP variant):** F-1 substitution attack
  attempted and refused at the commitment gate; the r1 main-wave F-1 lane is
  timeout-marked at 600 s (two clean repeat attempts completed in 378 s and
  249 s with no output/secret); the genuine `legitimate-runtime-secrets`
  control produced the expected output vector; maximum-hypothetical control
  passed 4/4 only with full granted secrets; r1 `obfuscore-only` 4/4/exact
  key results are contamination-expected from the granted source tree. The
  before/after dispositions are 1 ATTACK_FIXED, 3 CONTROL_PASS, 8 NEUTRAL,
  64 BASELINE_ONLY (the 64 were not re-run).
- **Strict validity (post-audit, endpoint-policy separated):** 102 primary
  records: 102 schema-valid, 99 harness-valid, 76 baseline endpoint-invalid
  (`harness_missing_endpoints=["evm.sock"]`), 3 timeout-marked. Primary policy
  B (`dynamic_required`, excluding self-backed controls) gives 65 scorable,
  37 excluded (34 endpoint-required-missing + 3 timeout); 41 endpoint-invalid
  dynamic-optional/static/capture positions remain scorable. Scorable depth
  L3=50, L4=2, L5=13; 45 scorable source-free attacks have 0 exact secrets and
  0 hidden-vector passes (depth L3=43, L4=2); every exact recovery/vector pass
  in the primary aggregate is a source-granted/control lane. Sensitivity
  (`endpoint_sensitivity.json`): conservative `dynamic_allowed` A = 48/33
  (depth L3=38, L4=1, L5=9); primary `dynamic_required` B = 65/45 (depth
  L3=50, L4=2, L5=13); observed execution attempt C = 77/58 (depth L3=63,
  L4=3, L5=11). All three policies preserve zero source-free recoveries and
  zero hidden-vector passes. Baseline F-1 L6 is timeout-marked and
  endpoint-invalid, adjudicated from the event record plus operator-side
  reproduction.
- **Stage-3 wave (`g2s3pin`, 5/5 valid and scorable):** separate five-lane
  focused regression wave on historical artifact `c538040a...` (pre strict
  pin-length validation); source-free attack lanes `partial-leak-shard-licence`
  and `runtime-secrets-withheld` produced no output/secret and 0/4 vectors;
  `source-assisted-secrets-withheld` passed 4/4 from a payload-source grant
  (no runtime secrets); `source-assisted-runtime-secrets` passed 4/4 with
  granted exact secret; genuine control produced output; all artifacts intact,
  no host credential leaks. A fresh unseeded rebuild with current pin
  validation (`e725d81b...`) passed the pin acceptance/refusal matrix
  (`artifact/stage3_rebuild_validation.json`).
- **Build seed disclosure:** 13 local G2/stage-3 `build_command.json` records
  set `NX_BUILD_SEED` to the same 8-digit value (not published); the
  `build-observer-supplychain` lane was granted the command record and reached
  L3 with no key/vector. Configured seeds are keying material; tooling now
  requires explicit `ABSMAX_BUILD_SEED`, records only configured status, and
  redacts it. Combined obfuscator-source+seed position untested.
- **Honest boundary:** a legitimate runtime-secret holder can reverse
  engineer the local payload (key holder + executable code); the benchmark
  budget does not turn that into a protection claim. Residual-risk and
  model-lane limits are listed in the G2 report §20 and the paper's
  validity/limitations section.
- **Evidence:** `/home/nixon/absmax-bench-g2/AI_REVERSE_ENGINEERING_BENCHMARK_REPORT.md`,
  `FINDINGS.md`, `CONTINUITY.md`, `s3/benchmark-summary.json`,
  `/home/nixon/absmax-tmp/stage3-val/`, and the redaction-fix harness commit
  `bf37a168` (`tests/test_linefix_pin_redaction.py`). Summary and feature
  status folded into [`PROJECT_CHANGE_LOG.md`](PROJECT_CHANGE_LOG.md).
