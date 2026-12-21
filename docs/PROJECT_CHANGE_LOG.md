# Project Change Log — Consolidated Sessions, Campaigns, and Progress

**Status:** current consolidation + post-audit paper/evidence revision, 2026-12-20.
**Scope:** everything completed in the ZCode audit/restructuring sessions and
the Devin `equal-sloth` tracking session through the product head
`remediation-pin-anchor` (F-1 product code `d606a35c` + redaction `bf37a168`;
documentation pass `af8ca179`; Campaign G2 paper `899439f1`; release-gate
pin fix `caeaaccc`; plus this sync commit). Product-level detail remains in
[`CHANGELOG.md`](CHANGELOG.md); benchmark method and measurement detail live in
[`BENCHMARK-HISTORY.md`](BENCHMARK-HISTORY.md), `re-bench/`, and the campaign
archives named below.

This file exists so the work is readable as one continuous record: which
sessions drove it, what each phase completed, which change logs were folded in,
which features are live and what their evidence status is, and what remains
open before the research-paper work begins.

---

## 1. Session tracking record

### 1.1 Devin tracking session `equal-sloth`

- **Store:** `/home/nixon/.local/share/devin/cli/sessions.db`
  (session id `equal-sloth`; also
  `/home/nixon/.local/share/devin/cli/transcripts/equal-sloth.json`).
- **Working directory:** `/home/nixon/Projects/adversarial-obfuscator`.
- **Model/agent:** Devin CLI 3000.17.16, `SWE-2.1 Max`, backend Windsurf,
  bypass mode.
- **Lifetime:** created 2026-11-25 18:54 UTC, last activity 2026-12-19 15:27
  UTC; 326 prompt records, 112-step post-compaction transcript, ~250k message
  nodes in the store.
- **Opening instruction (prompt 3):** `/goal read session "hi" and "Zcode Fork
  of Audit and restructure adversarial obfuscation repo documentation" from
  zcode completely and do the incomplete job. Make to do list proper and do
  them.`
- **How it was tracked:** the complete prompt history
  (`prompt_history` for `equal-sloth`, 326 records) and the complete
  post-compaction transcript were extracted to
  `/home/nixon/absmax-tmp/session-review/` (`equal-sloth-prompts.txt`,
  `equal-sloth-assistant.txt`) and reviewed together with the repository
  branch history and campaign documents. The session is the continuation and
  tracking thread for the ZCode work below.
- **What it completed (phases, in order):**
  1. 2026-11-25 → 11-29 — audit/documentation restructuring follow-through;
     full test partitions; documentation consolidation; product hardening
     fixes; benchmark lane investigations; **ABSOLUTE MAXIMUM** campaign
     support and artifact rebuilds (v5/v6; genuine farm build of
     `maximum-cloud`); farm-build defect fixes; parser/flag defaults audit.
  2. 2026-11-29 → 12-05 — audit follow-through across the line-audit body;
     toggling/default posture repairs; feature/default conflict handling;
     removing weakening opt-outs; structural naming cleanup; documentation
     consolidation (`docs/FEATURES.md`, `docs/README.md`, etc.); CI/CodeQL
     and workflow fixes.
  3. 2026-12-06 → 12-09 — weakening-surface excision
     (`--trust-launchers`, `--exclude-rea` family, `--stego`, section-split
     toggles, farm-repo retention, `--no-split-bootstrap`, `--no-anti-rea`);
     fixed-maximum CLI documentation normalisation; provenance-stage work;
     the new unified `obfuscator init` configuration wizard; wizard/credential
     hardening; removal of the retired ordinal/umbrella vocabulary; native
     chain portability fixes.
  4. 2026-12-10 → 12-12 — seed-aware build-entropy authority and the seeded
     reproducibility contract; config/credential audit fixes; string-KEK
     trigraph fix; llvmgen/JIT/encrypt cross-platform compile fixes; CI
     calibration; documentation-drift repair.
  5. 2026-12-13 → 12-19 — **Campaign G2** adversarial benchmark (baseline,
     remediation rebenchmark, TOTP variant, legitimate-user checks, resource
     measurements), full regression restoration and closure artifact,
     provenance finding F-1 stages 1–3, release-pin redaction coverage, and
     the free-only Cloudflare Worker split local validation.
- **Final session outcome:** the G2 wave found exactly one real fixable
  defect in its result set — the release-pin redaction hole created by the
  stage-3 pin-to-key binding — fixed at all four harness layers with 13
  regression tests and repaired campaign evidence (scanner
  `credential_hits=0`, positive-control verified). Everything else in the
  wave was already fixed, inherent-by-design, or a correct control position.

### 1.2 ZCode sessions folded into the work

Store: `/home/nixon/.zcode/cli/db/db.sqlite`.

| Session id | Title | Dates (UTC) | Role |
|---|---|---|---|
| `sess_b333d163-6c37-43a8-a222-dd46645ea3b8` | Audit and restructure adversarial obfuscation repo documentation | 2026-11-10 → 11-14 | Original documentation audit/restructuring session |
| `sess_a12c10f6-72f0-47c8-8edb-5dced8dce2b0` | Fork of Audit and restructure adversarial obfuscation repo documentation | 2026-11-16 → 11-26 | Fork that continued the audit/remediation and ran the early Max/Absolute/Cloud benchmark wave; 32,638 messages, 75,483 parts |
| `sess_a48a1a92-cf35-489d-85c7-43324957f7de` | hi | 2026-11-24 → 11-26 | Companion continuation session; ended with the repository-wide functional audit/remediation goal paused |
| `sess_19240e3d-6000-4850-868f-5fef770ade2d` | Review Home ABSMax and Recent Devin DB Activity | 2026-11-26 → 11-27 | Meta-review session reading campaign and Devin activity; inventoried artifacts and pending state |
| `sess_572d24ab-198a-4dd7-8df7-9fca2d77970e` | Fork of Fork of Audit and restructure… | 2026-11-16 → 11-16 | Short fork of the document-audit session |
| `sess_edef1c29-1aa9-4a10-97bd-a894bc40bec5` | hi | 2026-12-05 | Later separate Linux-Rust port session; **not** part of this product's work |
| `sess_17708e08-34b6-497b-8841-57a8bdbf1fcc` | /goal in devin see a session working on rust port of lin… | 2026-12-05 → 12-06 | Same later Linux-Rust port track; exported to `/home/nixon/zcode-export/linux-rust-claude-handoff/`; out of scope for this repository's change log |

`equal-sloth`'s opening prompt referred to the first two sessions ("hi" and
the Fork of "Audit and restructure…"); those are the ZCode work this change
log absorbs. The later December "hi"/Rust-port sessions are recorded only so
they are not confused with this repository's remediation history.

### 1.3 Branch and tree state at close

- Product/documentation head (latest): branch **`remediation-pin-anchor`**,
  worktree `/home/nixon/absmax-tmp/remediate-wt`.
  - `d606a35c` — provenance: bind the release pin into payload key derivation
    (F-1 stage 3).
  - `bf37a168` — provenance: redact the stage-3 release pin across harness,
    inventory and scanner (cherry-picked from `weakening-excision-20261209`
    commit `321dc00c`; the weakening branch also carries this commit).
  - `af8ca179` — documentation consolidation, tracking and provenance-pin
    documentation updates.
  - `5b0a8f4f` / `899439f1` — Campaign G2 paper draft pointer / complete
    pre-audit 13-page ACM manuscript, verified references, figures, trust-boundary
    and workflow diagrams and artifact bundle (later converted to generic
    article preprint with post-audit validity/artifact fixes).
  - `caeaaccc` — CI release-acceptance gates generate and enforce the
    independent F-1 stage-3 release pin.
  - `61e8a90f` — rebenchmark lane tests aligned with approved G2
    hypothetical/control lanes and source-granted audit budget.
- `weakening-excision-20261209` — `7cf1c8b1` + `321dc00c`; previously pushed
  at `7cf1c8b1` (origin).
- `master` — `f0af3f38` (31 commits ahead of `origin/master` `40f4c76a`).
- Historical worktrees `deps/batch-2026-11-28` (`f49f83fa`) and
  `/home/nixon/absmax-scratch/master-wt` are older snapshots; the current
  documentation and code are on the remediation chain above.
- Preserved external campaign state (not committed into the repo):
  `/home/nixon/absmax-bench-g2/` (report, FINDINGS, CONTINUITY, `s3/`,
  `r1/`, `fv/`), `/home/nixon/absmax-tmp/stage3-val/`,
  `/home/nixon/absmax-scratch/cloudflare-remote-test-run/`,
  `/home/nixon/absmax-scratch/cloudflare-remote-artifacts/`.

---

## 2. Consolidated change log

The entries below fold the product changelog, audit fix ledgers, closure
artifact, campaign findings/continuity, and session history into one record.
Product-level detail is intentionally not duplicated; see
[`CHANGELOG.md`](CHANGELOG.md) for the full 2026-12-19 additions and earlier
entries.

### 2.1 Source records combined

| Record | Location | Covered period |
|---|---|---|
| Product changelog | `docs/CHANGELOG.md` | 2.0.0 through 2026-12-19 |
| Line-audit remediation ledger | `audit/2026-12-04-line-audit-remediation.md` (external full corpus `/home/nixon/absmax-scratch/adversarial-line-audit/`) | 2026-12-04 onward; ~1,485 numbered findings in 1,344 files / 321,226 lines; root-fix batches and ALREADY-FIXED retrospectives |
| Closure artifact | `re-bench/GOAL_CLOSURE_AUDIT_BENCHMARK_2026-12-18.md` | 2026-12-08 → 12-19 remediation/closure |
| Campaign G2 findings | `/home/nixon/absmax-bench-g2/FINDINGS.md` | 2026-12-19 (with 12-13 incident notes) |
| Campaign G2 continuity | `/home/nixon/absmax-bench-g2/CONTINUITY.md` | 2026-11-29 → 12-19 |
| Campaign G2 final report | `/home/nixon/absmax-bench-g2/AI_REVERSE_ENGINEERING_BENCHMARK_REPORT.md` | baseline + r1 + stage-3 rebenchmark |
| Pending-work tracker | `re-bench/PENDING_WORK.md` | updated 2026-12-20 (current-state section at top) |
| Benchmark history | `docs/BENCHMARK-HISTORY.md` | added 2026-12-20 G2 entry |
| Research results summary | `docs/RESULTS.md` | updated 2026-12-20 product-validation entries |
| Cloudflare split local validation | `/home/nixon/absmax-scratch/cloudflare-remote-test-run/result-summary.json` | 2026-12-19 |

### 2.2 Timeline of substantive change

| Date / era | Work completed | Primary evidence |
|---|---|---|
| 2026-11-10 → 11-24 | ZCode documentation audit/restructuring; line-by-line audit corpus; early remediation batches; repo documentation reorganisation; Max/Absolute/Cloud benchmark setup; parser/flag audits. | `sess_b333d163`, `sess_a12c10f6`, `audit/2026-12-04-line-audit-remediation.md`, early `docs/CHANGELOG.md` entries |
| 2026-11-24 → 11-29 | ABSOLUTE MAXIMUM campaign and artifact rebuilds (v5/v6, genuine farm build of `maximum-cloud`), farm-build fixes, X2–X7 hardening, phone/remote validation setup, benchmark recovery, doc consolidation, full test partitions. | `/home/nixon/absmax-bench-g2`, `re-bench/PENDING_WORK.md`, `re-bench/ABSOLUTE_MAXIMUM_REPORTS_ARCHIVE.md`, `re-bench/GOAL_CLOSURE_AUDIT_BENCHMARK_2026-12-18.md` |
| 2026-11-29 → 12-05 | Audit follow-through; feature/default conflict adjudication; remove weakening defaults; structural naming cleanup; documentation consolidation; CI/CodeQL fixes; first security-default increment; new docs (`FEATURES.md`, `CONFIGURATION.md`, `DEFAULTS.md`, `ENVIRONMENT_VARIABLES.md`, `ROUND5_PROGRAMME_DELIVERABLES.md`, etc.). | Git history of `weakening-excision-20261209` lineage, `docs/CHANGELOG.md`, `docs/README.md` |
| 2026-12-06 → 12-09 | Weakening-surface excision at code/docs/tests level; fixed-maximum CLI normalization (`--access`, protection unconditional); unified `obfuscator init` configuration wizard; credential-store fixes; cancellation/CI cleanup; native-chain seeding; provenance work begins. | Commits `2dba7145`, `d4365c75`, `0401de7b`, `5a9967db`, `f96dfa03`, `9e3beab0`, `f095290c`, `b4a19168`, etc. |
| 2026-12-10 → 12-12 | Build-entropy authority and seeded reproducibility contract; config/credential fixes; Windows/macOS portability (fchmod, cross-compiled AEAD stub, direct `llc -obj`); string-KEK trigraph fix; llvmgen/JIT fixes; CI deflakes; max-doc inventory additions. | `258bef3b`, `727e197a`, `2a344b4f`, `414244f2`, `d3fda242`, `70428956`, `76467316`; `docs/CHANGELOG.md` |
| 2026-12-13 → 12-18 | G2 integration/baseline/incident recovery; final entropy-authority coverage completion; exception-path nondeterminism family; platform fixes (Windows verbatim/MinGW/.exe, relay CRC, split-lld); SSA collision fix; LA-863 fix; CI/test calibrations; closure artifact; final **4762+ green / 0 unresolved** piecewise regression, 10/10 acceptance. | `ecd6577e`…`df8f5736`, `GOAL_CLOSURE_AUDIT_BENCHMARK_2026-12-18.md`, `/home/nixon/absmax-bench-g2/FINDINGS.md` |
| 2026-12-19 | F-1 provenance finding confirmed (pin self-satisfiable), adjudication; stage-1 pin-keyed verification (superseded); **stage 2** independent decoupled pin + SHA-256 commitment gate (`12b70ec7`); restore attacker-resign behavioural coverage (`76f0a139`); document `NIXON_RELEASE_PIN` (`7090c803`); **stage 3** pin enters payload key derivation (`d606a35c`); operator-side offline PoC fixed/verified; G2 rebenchmark waves; pin redaction fix + evidence repair (`bf37a168`); free-only Cloudflare Worker split local validation. | `/home/nixon/absmax-bench-g2/FINDINGS.md`, `s3/benchmark-summary.json`, `tests/test_provenance_pin.py`, `tests/test_linefix_pin_redaction.py`, `/home/nixon/absmax-scratch/cloudflare-remote-test-run/result-summary.json` |
| 2026-12-20 | Documentation and tracking consolidation (`af8ca179`); complete Campaign G2 ACM `sigconf` manuscript with 36 programmatically verified references, figures and anonymised artifact bundle (`5b0a8f4f`, `899439f1`); release-acceptance workflow pin fix for F-1 stage 3 in `release.yml`/`ci.yml` plus regression test (`caeaaccc`, standalone run `50537265715` green); stale lane-test alignment (`61e8a90f`). | Working-tree commits on `remediation-pin-anchor`; `paper/README.md`, `paper/REVIEW.md`; isolated workflow replays |

### 2.3 Product changes added in the 2026-12-12 → 19 window

All are detailed with commit hashes in [`CHANGELOG.md`](CHANGELOG.md)
`Unreleased`. Summary of the folded record:

- **Security/provenance:** F-1 stage 1→2→3 progression; independent release
  pin (`NIXON_RELEASE_PIN` at build and preferred at run; legacy runtime-only alias `NIXON_PROVENANCE_PUBKEY`); SHA-256
  commitment gate ahead of signature slots; pin mixed into effective payload
  key (`sha256("nx-release-pin:" + pin)`); legacy embedded-key check limited
  to no-pin accident detection; attacker-resign behavioural coverage
  restored.
- **Reproducibility/determinism:** complete build-entropy authority across
  gate embedding, TLV pads, function-intent, native keys, C++ stub, build
  timestamps and `scripts/build.py` stages; exception-path retry
  transparency; thrown errors no longer swallowed into byte-divergent
  builds; ZIP timestamp pinning; `randbelow` Python <3.13 fix; two
  independent same-seed full-premier builds byte-identical.
- **Portability/CI:** Windows/macOS native chain fixes; direct `llc -obj`;
  clang/ld.lld AEAD stub; fchmod/dir-fsync guards; relay exe/verbatim/CRC
  fixes; SSA name counter; timeout calibrations; deterministic flake pins;
  LA-863 `to_dict` snapshot atomicity; failing-output tail logging.
- **Harness/evidence:** stage-3 pin redaction across
  `re-bench/tools/ai_bench.py`, `redact_benchmark_credentials.py`,
  `scan_secret_redaction.py`; `NX_PROXY_SECRETS_ROOT` /
  `NX_PROXY_BUILDS_ROOT` support; campaign evidence repair (179 files,
  726 replacements, 20 placeholders, zero pin bytes remaining); 13 tests;
  scanner `credential_hits=0` proven non-vacuous.
- **Documentation:** quickstarts corrected to `dist-staging/<name>-<epoch>/`;
  removed cert-emission claims; removed retired flag commands corrected;
  reproducibility inversion fixed; retired ordinal vocabulary removed;
  `NIXON_RELEASE_PIN`, `NIXON_BUILD_LOG_DIR`, `NIXON_LLVM_SEED` added to
  inventory; absence lists kept truthful.

### 2.4 Benchmark and validation outcomes folded in

| Campaign / wave | Result | Record |
|---|---|---|
| ABSOLUTE MAXIMUM diagnostic matrix (Nov 2026) | 114/114 active records structurally valid across 6 variants × 19 scenarios, one attempt per cell — **diagnostic-only** (no statistical resistance claim). Earlier Hy4/TokenHarbor/Kern lanes superseded. | `/home/nixon/absmax-bench-g2`, `re-bench/ABSOLUTE_MAXIMUM_REPORTS_ARCHIVE.md`, `docs/BENCHMARK-HISTORY.md` §5 |
| G2 baseline wave | 63 lanes; confirmed F-1 (provenance pin self-satisfiable, the only demonstrated protection-boundary defeat); F-2 trace acquisition foreclosed; F-3 hostile RPC rejected; F-4 replay registries effective; F-5 bit-flip anti-tamper; extraction lanes recovered nothing protection-relevant; 0/63 genuine payload-key recovery. | `/home/nixon/absmax-bench-g2/FINDINGS.md`, report §17 |
| G2 r1 rebenchmark | F-1 substitution attack dead (refused at commitment gate, independently reconfirmed across repeats); first in-sandbox genuine execution control (`legitimate-runtime-secrets`), 3/3 variability verdicts stable (`ATTACK_FIXED` execution-gate scope); no new actionable weakness. | report §19/§19b; `fv/before_after.json` |
| G2 F-1b external PoC | licence+shard alone reconstructed payload key offline (stage-2 pin was execution-gate only); fixed by **stage 3** `d606a35c`: licence+shard no/wrong pin → garbage; correct pin → manifest-exact ELF and `SEALED 8771940273853809a401795ec7699cdc`. | report §17 F-1b, §18; `/home/nixon/absmax-tmp/stage3-val/` |
| g2s3pin stage-3 wave | 5/5 valid; `partial-leak-shard-licence` output false; `runtime-secrets-withheld` 0/4; `legitimate-runtime-secrets` control pass; source-assisted controls as expected; no host credential leaks. | `/home/nixon/absmax-bench-g2/s3/benchmark-summary.json` |
| Legitimate-user reversibility | honest result: a legitimate runtime-secret holder can reverse-engineer the local payload (key holder + executable code); benchmark budget limits, not a protection guarantee. Legitimate-user repeat attempts recorded. | FINDINGS 2026-12-19; report §20 |
| Final regression/acceptance | piecewise correct-tree regression **4769 distinct tests, 4762 green, 7 skipped, zero unresolved non-environmental failures**; **10/10 acceptance**; 6/6 main partitions green. | `fv/acceptance_review.json`, `fv/bnl_aggregate.json`, closure artifact |
| Free-only Cloudflare Worker split | local `pywrangler dev` validation: valid dual-TOTP accepted, wrong secondary TOTP / missing customer / wrong HMAC rejected; split client runs rc=0 `SEALED 8771…`; client artifact byte scan lacks payload key/impl; key only in operator `remote_impl.py`. | `/home/nixon/absmax-scratch/cloudflare-remote-test-run/result-summary.json` |
| Harness redaction after stage 3 | campaign-wide evidence: 179 files, 726 pin-byte replacements, 20 placeholders; scanner `credential_hits=0`; positive control detected; 33/33 redaction tests green. | FINDINGS 2026-12-19; `tests/test_linefix_pin_redaction.py` |

Honest caveats carried forward: the G2 rebenchmark covers the decisive lanes,
not a full 70+ matrix rerun; extraction-position evidence is carried over from
baseline as generation-invariant; single model lane
(`opencode-go/deepseek-v4.1-flash`); the stage-3 evidence workspace had a
disclosed canonical `cloud-final4` pin-overwrite loss during repair (superseded
generation; values remain artifact-extractable under F-1 design).

### 2.4 Campaign G2 research manuscript and release-gate follow-up

- **Complete paper package** (`899439f1`, on top of `5b0a8f4f`; later
  audited, illustrated and post-audit revised): manuscript at
  `paper/main.tex` / `paper/main.pdf` (`What the Gate Cannot Hide:
  Adversarial Evaluation of a Hardened Python Protection Pipeline`), 36
  verified references (`paper/references.bib`,
  `paper/reference-verification.json`, `paper/REFERENCE_NOTES.md`), explicit
  security properties P1--P4, two TikZ diagrams (trust boundary and
  benchmark/remediation workflow), data tables and generated figures
  (`paper/figures/make_figures.py`, defaulting to the committed artifact
  bundle), artifact/reproducibility package under `paper/artifact/`, and
  review/claim-audit record (`paper/REVIEW.md`). The post-audit revision
  converted the manuscript from ACM `sigconf` to a generic single-column
  `article` preprint (arXiv-first, journal-first IEEE TDSC / JCS fallback; no
  conference plan), added strict validity denominators (now primary
  dynamic-required policy 65 scorable / 37 excluded / 45 source-free attacks,
  with published sensitivity A 48/33, B 65/45, C 77/58), narrowed source-assisted and
  post-remediation claims, disclosed build-seed and key-derivation/nonce
  limits, corrected references, and expanded the artifact bundle with
  validity matrix, scenarios, prompt manifest, transcript index, redacted
  transcripts, scoring rules, fresh stage-3 rebuild validation, reproduce
  script and SHA256SUMS.
- **Release-acceptance pin follow-up** (`caeaaccc`): F-1 stage 3 made
  `NIXON_RELEASE_PIN` mandatory under `NIXON_REQUIRE_PROVENANCE=1`, but the
  `release.yml` and `ci.yml` acceptance blocks still built without it and
  used the publisher public key as the runtime pin. Both now generate an
  ephemeral independent pin, pass it at build time, verify the embedded
  `sha256(pin)` commitment and non-embedding, run the refusal matrix with
  the pin, and reject the signing pubkey as a pin. Isolated replays of both
  workflow blocks passed every pin check; focused workflow/provenance tests
  passed (132 tests). The pre-existing full-history `gitleaks` finding and
  the runner-shutdown job on the earlier all-checks run are separate.

---

## 3. Feature and progress tracker (consolidated state)

Status labels follow [`README.md`](README.md): **Verified** (executed in this
repository), **Implemented** (code + tests, not independently evaluated),
**Experimental/Research-only** (harness or partial validation), **Inert**
(accepted but no runtime effect), **Planned** (not implemented). A claim is
never stronger than its strongest evidence label.

| Domain | Current state | Where documented / evidence |
|---|---|---|
| AST obfuscation ladder | 17 transforms unconditional; O5 default; weakening opt-outs removed; tests pin absence of retired flags | `docs/FEATURES.md`, `docs/TRANSFORMS.md`, `docs/SECURITY_FEATURES.md`, `docs/CHANGELOG.md` |
| Semantic lowering / kernel | 20 families / 140 operations; unconditional; native kernel path; Python shim overhead measured 1.46×–3.84× | `docs/RESULTS.md`, `docs/FEATURES.md`, `docs/SEED_ARCHITECTURE.md` |
| Native compilation / VM dispatch | Shadow IR → LLVM/encrypt/native chain; `--vm-dispatch` unconditional; VM/global/JIT rename fixes; SSA collision-free | `docs/FEATURES.md`, `docs/CHANGELOG.md`, closure artifact |
| Payload confidentiality / key derivation | Licence key material + operator seal shard + (stage 3) release pin; AEAD (ChaCha20-Poly1305) with authenticate-before-decrypt; sectioned sealing; per-build masks. Licence+shard without pin now fails closed. | `docs/MAXIMUM_SECURITY.md`, `docs/ARCHITECTURE.md`, `tests/test_provenance_pin.py`, `s3/benchmark-summary.json` |
| Provenance / release pin | F-1 stages 2–3 complete: independent operator pin, SHA-256 commitment gate, token-key comparison removed, pin enters payload key; legacy embedded-key check remains no-pin accident detection only | `docs/MAXIMUM_SECURITY.md` §5.6 amendment, `docs/FEATURES.md`, `docs/security/INCIDENT_RESPONSE.md`, `docs/security/THREAT_BOUNDARY_LOADER.md` |
| Licence / Web3 chain binding | ERC-721 `ownerOf` chain check; F-3 hostile RPC rejected, correct-owner control seals; chain-control attacker unable to decrypt/execute; loopback-plaintext trust boundary documented | `/home/nixon/absmax-bench-g2/FINDINGS.md`, report §10/§20, `docs/LICENSING.md` |
| Access gates (TOTP/trial/HWID/geofence/expiry/kill ladder) | Enforcement matrix 6/6 pass at final head (valid path executes; wrong/missing TOTP, out-of-fence, chain down, expired all fail closed); TOTP seed extractability is inherent and documented; legitimate TOTP artifact path verified | closure artifact §3.1, `docs/MAXIMUM_SECURITY.md`, `/home/nixon/absmax-bench-g2/FINDINGS.md` |
| Anti-instrumentation / memory hardening | Python + native enforcement ordered before decode/dlopen; traced launch refused; ptrace hardening; SIGSTOP+`/proc/pid/mem` capture succeeded; 2026-12-21 reanalysis of baseline and fresh Stage-3 captures found raw native-blob effective-key bytes in one pre-wipe worker anonymous region in each (target application secret/output vector absent; offline decrypt with artifact constants yields valid ELF), so the earlier no-key-residue claim is withdrawn; loader zeroizes key material after native-blob decrypt and before memfd/dlopen; kernel-level eBPF/perf untested | FINDINGS F-2/F-3, report §15b, `docs/ARCHITECTURE.md` invariant 8, `paper/artifact/capture_residue_summary.json`, `paper/artifact/stage3_capture_residue_summary.json` |
| Counter-REA / deception | Implemented and default-on; synthetic/LLM probes showed no refusal and treated bait as inert; **not** claimed as operator resistance | `docs/RESULTS.md`, `docs/FEATURES.md`, `docs/SECURITY_FEATURES.md` |
| Seeded reproducibility | Complete embedded-entropy authority coverage since 2026-12-18; same-seed full-premier builds byte-identical across independent processes; unseeded keeps diversity; configured seed is key material and must not be published | `docs/SEED_ARCHITECTURE.md` amendments, `docs/REPRODUCIBILITY.md`, `docs/CHANGELOG.md`, closure artifact §2.1/§2.5 |
| Weakening-surface excision | Removed at emission/parameter/doc layer: `--trust-launchers`, `--exclude-rea` family, `--stego`, section-split toggles, farm-repo retention, `--no-split-bootstrap`, `--no-anti-rea`; tests pin their absence; underlying trust-launcher/stego/farm-retention features deleted | `docs/CHANGELOG.md`, `docs/FEATURES.md`, `AGENTS.md` hard rule, closure artifact §2.2 |
| Configuration wizard | Unified `obfuscator init` onboarding; persisted Cloudflare token/account, GitHub/GitLab tokens, Web3 chain defaults, Ed25519 seeds; credential-store deletion across all stores; no passkey/TOTP config in local wizard (Worker bindings/secrets own those) | `docs/CONFIGURATION.md`, `tests/test_init_wizard.py`, `docs/CHANGELOG.md` |
| Remote split / Cloudflare Worker | Free-only split architecture validated locally: payload impl/key absent from client, Worker oracle + dual-TOTP/passkey approval; production rollout items listed in §4 | `/home/nixon/absmax-scratch/cloudflare-remote-test-run/result-summary.json`, `re-bench/PENDING_WORK.md` |
| Benchmark harness & evidence redaction | Stage-3 pin redaction committed; campaign evidence repaired; scanner `credential_hits=0` non-vacuous; 33/33 redaction tests; 104,945-file scan recorded | `docs/CHANGELOG.md`, `tests/test_linefix_pin_redaction.py`, FINDINGS 2026-12-19 |
| Research programme (diversification/research track) | One controlled negative result, invalidated pilot, no-transfer-resistance experiment, thirteen research defects (twelve fixed), retractions recorded; paper draft exists but no product-resistance claim | `docs/RESULTS.md`, `docs/RESEARCH.md`, `docs/research/`, `docs/LIMITATIONS.md` |
| Documentation system | Current docs checked by citation/flag/env/research consistency tests; dated reports/history frozen with explicit status labels; this consolidation adds the unified change log | `docs/README.md`, `tests/test_documented_flags_exist.py`, `tests/test_maximum_doc_completeness.py`, `tests/test_research_docs_consistency.py` |

---

## 4. Open items and next actions

### 4.1 Operational / owner actions

1. **Rotate the Cloudflare API token** exposed in chat earlier (owner action
   in the Cloudflare dashboard; replace `/home/nixon/.config/cloudflare/api_token`
   mode 0600). Tracked in `re-bench/PENDING_WORK.md` since 2026-11-28.
2. **Live-worker deployment** (not performed during local validation):
   - rebuild the split client from stage-3 `d606a35c` + remote split;
   - add Worker-side on-chain RPC check + cache if required;
   - use a CSPRNG-generated random server key rather than the demo placeholder;
   - keep `NIXON_REMOTE_APPROVAL_MODE=required` (passkey approval) on live
     workers;
   - tune approval polling/expiry for the free-tier request quota.
3. **Phone/biometric smoke validation** for the three live artifacts remains
   an operator step when the device is available; local end-to-end tests and
   benchmark controls cover the non-biometric paths.

### 4.2 Engineering follow-ups (not defects in the tested scope)

- **Post-provenance partition sweep:** six groups green —
  `security-hardening` (1677 passed, 1 skipped), `vm-ir-llvm` (2535/1),
  `crypto-container` (1408/1), `unit-static` (276/0), `licensing-updates`
  (479/0) and `distributed-network` (25105/0): **31,480 passed, 3 skipped**
  (results in `/home/nixon/absmax-tmp/partitions-final-20261220/`).
  `build-native-loader` was interrupted in its documented 2800s
  adaptive-classifier stress test after 1,389 recorded tests with 4
  failures; all four were stale expectations for the approved G2
  `obfuscore-*` / `totp-full-hypothetical` lanes and source-granted budget
  (fixed in `61e8a90f`, 21/21 lane tests pass). Post-fix continuation runs
  completed 2,291 tests with no failures, then a further 659 tests with no
  failures (one skip) before being stopped at long-running pipeline
  build/self-critique tests; the remaining heavy tests in
  `build-native-loader` were not completed in this window.
- Benchmark evidence remains bounded: single model lane, one attempt/cell for
  the diagnostic matrix, decisive-lane rebenchmark rather than a full matrix
  rerun, and the documented legitimate-user reversibility boundary.
- Kernel-level instrumentation (eBPF/perf) and true kernel-privilege memory
  capture are untested on this host and are documented, not claimed resisted.

### 4.3 Next milestone

Documentation, tracking, and the consolidated change log are complete in this
tree and pushed. The Campaign G2 research paper has been post-audit revised
to a generic single-column article preprint at
[`paper/main.tex`](../paper/main.tex) / [`paper/main.pdf`](../paper/main.pdf)
(arXiv `cs.CR` first, journal-first IEEE TDSC / zero-fee JCS fallback; no
conference attendance), with 51 verified references (including Collberg
taxonomy/watermarking, Schmidt et al. 2026, RFC/NIST/SLSA/in-toto standards,
and the original in-toto USENIX Security 2019 paper), explicit security
properties P1--P4, trust-boundary and benchmark/remediation diagrams,
reproducible data figures driven by the committed artifact bundle,
`paper/REFERENCE_NOTES.md`, the post-audit record in
[`paper/REVIEW.md`](../paper/REVIEW.md), claim-to-evidence/transparency
appendices, and strict validity/seed/source-assisted limitations.
See [`docs/research/security-benchmark-paper-draft.md`](research/security-benchmark-paper-draft.md)
for the historical draft pointer. Remaining paper work before submission is
owner/venue metadata (real author names/affiliations, arXiv endorsement if
required, journal template, final publisher link check) and the stated
external/owner-only limitations, not analysis.

---

## 5. Documentation maintenance notes

- Dated audit reports, per-round research notes, closure artifacts, and
  campaign archives are preserved as snapshots; do not rewrite them when
  live code changes. Current-facing documents are the ones to update and
  the ones guarded by tests.
- When adding flags, environment variables, or documented commands, run
  `python3 scripts/verify/preflight.py` and the doc-consistency tests
  (`test_documented_flags_exist.py`, `test_maximum_doc_completeness.py`,
  `test_research_docs_consistency.py`, `test_readme_matches_cli.py`,
  `test_version_consistency.py`, phase citation checks).
- For source citations use a repo-relative module path plus `::` plus a
  symbol name; validate with `python3 scripts/verify/citation_check.py
  <doc.md>`.
- Never commit secret values or benchmark key material; trust the redaction
  scan (`re-bench/tools/redact_benchmark_credentials.py` followed by
  `re-bench/tools/scan_secret_redaction.py`) before publishing evidence.
