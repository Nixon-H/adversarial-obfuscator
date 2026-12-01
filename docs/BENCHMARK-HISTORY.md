# Benchmark History — how the evidence progressed

**Status:** index of every measurement campaign this repository carries, in
order, with what each one established and where its evidence lives. Dated
records are snapshots of their era; lane supersessions are called out
explicitly. This file exists so the progression is readable without opening
each evidence tree.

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
