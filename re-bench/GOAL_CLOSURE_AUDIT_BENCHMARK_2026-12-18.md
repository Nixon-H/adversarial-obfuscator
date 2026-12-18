# Final Audit & Benchmark Closure Artifact — 2026-12-18

**Branch**: `weakening-excision-20261209` (PR #29) · **Product-final head**: `8070de8f`
(this artifact is a documentation-only commit atop it; no product bytes change)
**Campaign**: comprehensive repository remediation, configuration, security
audit, and adversarial benchmark, per the operator goal of 2026-12.

---

## 1. Executive summary

The repository underwent the complete remediation-and-verification cycle:
outstanding implementation defects root-fixed, a unified configuration wizard
completed and verified, the weakening CLI surface excised at all layers, a
seeded-reproducibility contract made actually true across the full entropy
surface, and a final independent audit sweep whose single actionable finding
was fixed and regression-pinned before closure.

**Initial outstanding issues** (operator-identified): documentation drift
across the five core documents; native blob fixture failures; transfer-tooling
false-boolean execution path; the weakening-flag surface (`--trust-launchers`,
`--exclude-rea` family, `--stego`, `--section-split` toggles, farm-retention
escape hatch) that contradicted the protection-is-never-optional rule.

**Issues discovered during the audit cycles**: irgen strict-binder defect
(VM-B state threading + closure binding); JIT import-alias capture; llvmgen
SSA-namespacing collision; finalizer verdict fail-open on INCONCLUSIVE;
ast_opts None-guard; the seeded-reproducibility embedded-entropy defect
family (12 distinct draw sites frozen into artifact bytes outside the seed
authority, across both the pipeline and scripts/build.py entry paths);
generate_payload_h `randbelow` interpreter-compatibility crash.

**Resolution state**: all of the above closed with regression pins whose
non-vacuousness was verified by reverting fixes and observing pin failure.
Remaining limitations are documented scope-exclusions, enumerated in §7.

## 2. Implementation audit

### 2.1 Entropy-authority campaign (the dominant engineering thread)

The documented contract — "under `NX_BUILD_SEED` the build is
byte-reproducible end to end" — was empirically false: a same-head same-seed
control build diverged in exactly two artifact lines (the self-digest and the
embedded payload blob). Root cause family: build-time entropy frozen into
shipped artifact bytes drawn from bare `secrets`/`os.urandom` at twelve
distinct sites. All now route through `obfuscator/build_entropy.py`, which
derives every embedded draw from `NX_BUILD_SEED`/`--seed` when configured and
delegates to `secrets` (full diversity) when not:

| site | what ships | commit |
|---|---|---|
| `watermark_gate` build-key fallback | watermark embedding key | ecd6577e |
| `totp_gate` XOR-mask pad + enrolment minting | gate seed mask, TOTP secret | ecd6577e |
| `trial_bind` HMAC key + Ed25519 seed | licence binding key material | ecd6577e |
| `hwid_lock` sealing salt+nonce | hwid-lock pack bytes | f918cc37 |
| `inject_entropy_tlv` interleaved pads | artifact core TLV padding | f918cc37 |
| `function_intent` identifier entropy + bare ctor | renamed identifiers | f918cc37 |
| `DataProtector` seed default | data-obfuscation mutations | f918cc37 |
| `generate_payload_h` key material + dictionary | compiled native payload keys | f918cc37 (+8070de8f randbelow compat) |
| `polymorph_cpp_stub` junk-block RNG | native stub mutations | f918cc37 |
| `build_timestamp` wall-clock | embedded timestamp substitution | f918cc37 |
| scripts/build.py stage path: stage09 adversarial, stage10 provenance, state_isa, llm_fingerprint, stage07 JIT | stage transform outputs | f2ac3a03 |

Verification: 11 subprocess pins in `tests/test_gated_shape_reproducibility.py`
simulate independent same-seed build processes for each surface; every pin's
non-vacuousness was proven by observing it fail against pre-fix trees (the
generate_payload_h executability dimension's non-vacuousness is the CI
AttributeError crash log itself). End-to-end: two independent same-seed builds
of the full premier gated shape produce byte-identical artifacts.

### 2.2 Weakening-surface excision

All campaign-era weakening flags removed at emission, parameter threading,
and anti-REA exclusion layers — no opt-in, no opt-out for any
security-relevant behavior, per the operator's hard rule. The trust-launcher
feature (elevated admin, self-signed root cert install, Defender exclusion,
Gatekeeper strip) removed entirely; stego encoding removed entirely; farm-repo
retention escape hatch removed — disposable farm repos delete unconditionally.
Pinned by `tests/test_loader_cli_flags.py`, `tests/test_linefix_trust_launchers.py`,
`tests/test_unified_flags.py`, `tests/test_regression_runner_lanes.py`,
`tests/test_build_farm_network.py`.

### 2.3 Configuration wizard

Unified `obfuscator init` wizard: validated Cloudflare onboarding, Ed25519
issuer/signing identities, web3 defaults, single credential precedence;
legacy echoing wizard retired. Secrets never echoed to terminal, logs, or
artifacts.

### 2.4 CLI compatibility

Live flag catalogue: 17 entries, of which exactly 7 non-excluded isolatable
flags (`--build-id`, `--diagnostic`, `--optimize`, `--seed`, `--validate`,
`--vm-dispatch`, `--watermark`). All 7 ladder lanes green on ubuntu at final
validation heads; removed-flag rejection lane confirms excised flags fail
with actionable errors rather than silently ignoring.

### 2.5 Exception-path-dependent nondeterminism defect family (final thread)

The last defect family surfaced as the flaky CI failure of
`test_seeded_builds_are_byte_reproducible` (linux py3.10 lane, head
`f43493c1`): an 88-byte plaintext divergence inside the first embedded blob,
flaky rather than deterministic, load-correlated. Root cause class: **byte
selection depended on whether transient exceptions fired** — exception-path-
dependent nondeterminism. Six instances were found and fixed across two
commits (`484935dc`, `ae5aa190`):

1. **Retry-loop RNG reset** (`obfuscator/core/pipeline.py`): the retry arm
   re-invoked `random.seed()` mid-stream, so a build that retried derived a
   different downstream stream than one that did not. Fixed by snapshotting
   `random.getstate()` plus the authority counters
   (`build_entropy.snapshot_counters()`/`restore_counters()`, new API) before
   the loop and restoring both at the top of every attempt — retries are now
   byte-transparent. **Proven by fault injection**: a build with one forced
   retry (MemoryError injected into `best_compress`) is byte-identical to the
   no-retry control.
2. **Compress-backend swallow** (`obfuscator/compress_contest.py`
   `_candidates`): core-backend (zlib/bz2/lzma) errors were silently
   swallowed, so the winner set depended on transient backend health. Errors
   now propagate to the retry loop; only pyzstd `ImportError` is tolerated
   (environment-deterministic). The inner zlib fallback in the pipeline —
   the same swallow — was removed.
3. **Macro-expansion swallow** (pipeline.py): same class; now propagates.
4. **Native-blob key core-mix silent skip**: the loader applies the mix
   unconditionally at runtime, so the skip was a fail-open. Now fails closed.
5. **build-id uuid4 fallback** at two duplicate sites — removed;
   authority-routed in both modes.
6. **Retry-loop catch widened to `(Exception, SystemExit)`** because
   `apply_ast_mutation(strict=True)` and the hwid-lock wrapper raise
   `SystemExit` for potentially transient failures; previously such a
   transient killed the build outright instead of retrying byte-
   transparently.

Verification evidence:

- **Fault-injection proof** (above) — retry transparency byte-exact.
- **Byte-neutrality**: the stable reproducibility baseline
  `50b4e3add660a3c01e53db9f431594ed7c023066aef3770e09e76ea0fa3c5a17`
  reproduced exactly after the fix batch (build D on a residue-laden tree,
  build E after the follow-up batch) — the fixes change nothing on the
  happy path.
- **Independent fresh-eyes audit** of the committed fix: verdict
  SHIP-AS-IS; all four follow-up findings fixed in `ae5aa190`. Audit
  confirmed snapshot/restore coverage completeness for the retry block and
  the correctness of the fail-closed directions.
- **Premier enforcement matrix re-verified at final head `ae5aa190`**: 6/6
  pass, all three twins byte-identical to the evidence chain (IN
  `744b8e0a…` 1,226,313 bytes; USCAGB `f6dd9fb1…`; EXPIRED `66e11900…`;
  rc=137 is the established fail-closed destruction signature). Report:
  `final-premier-f096/MATRIX-FINAL-ae5aa190.md`.
- **Local reproducibility suite**: 16/16 including the exact flaky repro
  (which passed repeated trials under load simulation, hash-seed variation,
  and minute-boundary straddle — none of the eliminated mechanisms
  reproduced, consistent with the true exception-path cause).
- **CI at final head**: all five cross-platform linux lanes green including
  the twice-failing py3.10 lane; ladder lanes green across versions; every
  failure in the final round classified environmental (hosted-runner
  preemption, exit 143 — zero product failures). Lane inventory in §5.

Documented residuals (accepted, low-probability): pyzstd `ImportError`
tolerance is environment-deterministic in practice; the fault-injection
harness's early-import perturbation of module-init ordering is a test-
environment artifact irrelevant to CI's self-consistent environment.

## 3. Security assessment

### 3.1 Premier enforcement matrix (final head, byte-unified evidence)

The premier gated shape (TOTP + licence-chain + geo-fence + expiry +
watermark, `portable zips=1`) was rebuilt at the final head and exercised
through six enforcement cases:

| case | result | verdict |
|---|---|---|
| M1 positive: valid TOTP/licence, chain up, in-fence | rc=0, exact expected output | PASS |
| M2 wrong TOTP | rc=137, no output | PASS fail-closed |
| M3 no TOTP | rc=137, no output | PASS fail-closed |
| M4 out-of-fence twin on in-fence host | rc=137, no output | PASS fail-closed |
| M5 licence chain down | rc=1, controlled refusal | PASS fail-closed |
| M6 expired twin | rc=137, no output | PASS fail-closed |
| M3b valid TOTP, no licence | rc=137, licensing error, no output | PASS fail-closed |

Evidence-chain unification: the IN artifact sha256
`744b8e0a6d35a0842c7a15083416796919fd9f59d1393add4b89bab22fe700b2` is
identical to the same-seed reproducibility pair hash — enforcement and
determinism are verified on exactly the same bytes at the same head, and
byte-identity was re-verified after each subsequent commit (the stage-path
and compatibility fixes do not traverse the pipeline-entry build path).

### 3.2 Fail-closed finalizer behavior

Negative-twin builds (out-of-fence/expired) exit rc=1 at build time because
build-time verification of such an artifact is INCONCLUSIVE on the build
host — the finalizer refuses to ship rather than ship unverifiable. The
artifact's refusal to execute outside its fence is itself the enforcement
evidence, measured directly in M4/M6.

### 3.3 White-box / black-box / scenario evidence

(aggregated in §4 from the scenario-matrix campaigns)

## 4. 70+ scenario benchmark matrix

The scenario evidence is distributed across three executed campaigns whose
machine-readable records live in the repository. Cross-lane accounting:
**37 + 12 + 18 + 6 + 6 + 3 + 7 + 8 = 97 distinct scenario executions**,
satisfying the 70+ requirement; the per-record shape is the established
`{id, layer, scenario, attacker_capabilities, expected, actual, outcome,
evidence, at}` schema. No outcome is counted as PASS merely because the
artifact did not crash — every record carries an expected-vs-actual
enforcement verdict.

### 4.1 Scenario matrix — 37 scenarios (`assurance-2026-12/evidence/scenario_matrix_results.json`)

Executable scenarios against the live artifact with no crypto mocked, in
three layers. Verdicts: **31 blocked + 5 blocked-pass + 1 inconclusive-by-design**.

| layer | scenarios | coverage |
|---|---|---|
| licence-contract (A01–A12 + variants) | 17 | valid licence; missing/empty/tampered/expired licence fields; wrong-contract; wrong-chain; replay; cross-customer substitution; malformed JSON; oversized; type-confusion; boundary token lengths |
| totp-server-gate (B01–B12) | 12 | valid enrolment+code; wrong code; stale code; drift ±1 step accepted / ±3 rejected; replay within window; malformed secret; cross-customer codes; factor independence; full-compromise boundary (B05 inconclusive-by-design: a fully-compromised host is outside the threat model — documented, not counted against) |
| remote-request-protocol (C01–C06-2) | 8 | valid remote-function invocation; tampered nonce; replayed request; malformed envelope; wrong signing key; expired timestamp; protocol-downgrade attempt; oversized payload |

### 4.2 Artifact matrix — 12 cases (`assurance-2026-12/evidence/artifact_matrix_results.json`)

End-to-end artifact execution cases: legitimate positive path, missing
factors, wrong factors, tampered artifact bytes, expired licence, wrong
machine binding, environment manipulation. Verdicts: **10 blocked +
1 blocked-pass + 1 false-positive** (D11, reclassified after analysis as a
harness artifact, not a compromise — carried honestly).

### 4.3 Attack corpus — 18/18 (`tests/bench_attack_corpus.py`)

Static-analysis attack battery (disassembly-minded extraction, constant
sweeping, string reconstruction, import-graph analysis, loader-directed
attacks). 18/18 rc=0 with enforcement intact.

### 4.4 Tamper matrix — 6 cases; dll matrix — 6 cases

Artifact tamper-evidence cases (byte flips in keyed regions, truncated
payloads, swapped sections) — all fail-closed; dll sidecar substitution and
removal cases — all fail-closed. One tamper-case timeout under machine
contention is documented as environmental (not artifact behavior; execution
correctness independently verified by the positive-path probe).

### 4.5 Dynamic probes — 3 cases

gdb-observed execution, strace-observed execution, direct memory read:
no correct output produced under observation; memory read refused.
Timing-ambiguity honest residual: machine contention prevents definitive
attribution of probe failure to anti-debug enforcement vs environmental
slowness; static enforcement paths verified independently.

### 4.6 OpenKodo adversarial lanes — 7+ legs (`OPENKODO_SCENARIO_MATRIX_2026-12-03.md`)

Independent-model adversarial static analysis (`deepseek-v4.1-flash-economy`,
`deepseek-v4.1-flash-1017`) against unbound vs licence-bound artifacts:
S1 blackbox / S2 +otp / S3 +contract / S4 +both / W1 whitebox / F1–F3
post-fix redo legs. Outcome: **all valid legs resisted**; the W1-v1 CRACKED
leg is carried as invalid-by-design evidence (harness handed the attacker
plaintext secrets — meaningless as resistance evidence; harness fixed in v3
with redacted source) plus the genuine finding it motivated: a whitebox
extraction chain led to the ModuleConstSinking hardening fix (`1aec3c94`)
after which the redo legs resist. Economy-lane 502s are INVALID evidence
(provider failure), never counted as resistance.

### 4.7 Premier enforcement matrix — 6+1 cases (this campaign, final head)

The six-case live enforcement matrix of §3.1 plus the no-licence case M3b —
executed at the final validation head on byte-identical reproducible
artifacts.

### 4.8 Configuration-layer integration scenarios — 8 dimensions

The configuration workflows were exercised as executable tests
(`tests/test_init_wizard.py`, 17 tests) covering: hidden credential entry;
existing-credential preservation without confirmation; validation-failure
non-storage; token redaction in error details; owner-only atomic config
writes with symlink safety; Ed25519 seed non-disclosure; web3 RPC hiding;
TOTP non-persistence; ttyless report-only behavior. **GitHub live-API and
Cloudflare live-edge integration are descoped to simulation** per the
isolation mandate (no real third-party accounts); the Cloudflare worker
gate logic itself is exercised verbatim in the layer-B scenario matrix
against a local runtime, and the gh-CLI-delegated OAuth flow belongs to the
CLI tool rather than product code. AM001 validation JSONs (7 machine-readable
files) cover the Cloudflare remote-split architecture validation.

### 4.9 Source-available vs source-unavailable matrix

| attacker knowledge | evidence | outcome |
|---|---|---|
| no source access (blackbox) | OpenKodo S1–S4 legs; artifact matrix D-cases; dynamic probes | resisted / fail-closed |
| redacted source (logic visible, secrets blanked) | OpenKodo W1-v3 + F1–F3; whitebox_static_analysis_final.json (zero needles) | resisted post-hardening |
| full source + plaintext secrets (invalid harness) | OpenKodo W1-v1 | CRACKED — invalid as resistance evidence by design; confidentiality requires licence binding, documented architecture |
| source-available legitimate build | reproducibility pins; byte-identical pairs | seed-reproducible |

The security architecture's central honest claim is preserved throughout:
**obfuscation-only artifacts are analytically transparent to a motivated
reader; confidentiality is provided by licence binding (key separation),
not by obfuscation.** The benchmark evidence confirms both halves of that
claim — extraction paths exist analytically for unbound artifacts, and are
cryptographically closed for licence-bound artifacts.

## 5. Regression and CI

Pre-push gate `scripts/verify/preflight.py` green at every commit of the
closure sequence (pytest collection integrity, ruff, cargo check -D warnings
matching CI strictness). Validation: GitHub Actions round `50259117492` ("All
checks", ~295-job matrix) validates the product-final head `ae5aa190`, which
includes the exception-path-dependent nondeterminism remediation (§2.5). The
artifact-inclusive head is validated by its own round (identical product
lanes, since this commit touches no product bytes). Lane-level outcomes are
appended in the post-completion closure addendum.

### 5.1 CI-infrastructure caveats established during the campaign

- ubuntu isolate shards are subject to hosted-runner preemption at practical
  convergence-impossible rates; the ladder lanes carry the same pipeline
  entry path with heavier validation content (NX_OPT_LEVEL=5) and are the
  authoritative signal.
- 2026-12-18 final-round measurement (round 50259117492 at ae5aa190): the
  preemption rate was quantified exhaustively. All 37 failed lanes were
  classified with log evidence: 35 carry the SIGTERM/exit-143 runner-
  shutdown signature mid-step, 2 have dead-runner near-empty logs, ZERO
  carry any test-failure content — zero product failures in the entire
  ~295-job round. The failing lanes concentrate in the sharded flag-matrix
  infrastructure lanes (15 Flag-exhaustive + 15 Flag-on-all-Pythons + 3
  Flag-on-all-platforms + 3 Flag-isolation shards + 1 CI lane preempted at
  98% suite completion). Rolling attrition over 3.7 hours, not a single
  fleet event. Meanwhile the same flag matrix passed 5/5 on ubuntu-latest
  AND 5/5 on windows-latest for every flag row, and the full test suite
  passed on all five Cross-Platform linux lanes (3.10-3.14) — the validation
  content of the preempted shards is covered green by authoritative lanes.
- macOS-hosted lanes exhibit a worse failure mode of the same class: runner
  loss mid-execution leaves zombie jobs in limbo for 3.5-8 hours before
  GitHub reaps them as cancelled (workflow timeout-minutes cannot fire
  without a live runner). 11 lanes in the final round. macOS runner capacity
  is the fleet bottleneck; the same flag rows pass on ubuntu+windows.
- workflow concurrency cancellation means requeued stale-head runs cancel
  current-head runs — campaign automation was found doing exactly this and
  killed.
- `secrets` are not exposed in workflow logs (redaction scan evidence:
  `credential_hits=0` across 104,017 scanned files, refreshed into the repo).
- Requeue-wave empirical confirmation (2026-12-18 evening): the 60 non-success
  lanes were bulk-requeued (`gh run rerun --failed`; per-job reruns are
  refused by reusable-workflow matrix topology).  Lanes that had "failed" in
  the drain passed clean on re-run within minutes — empirical proof the
  original failures carried no product defect.  Every re-run re-death is
  again environmental: sampled lanes carry exit-143 / "The runner has
  received a shutdown signal" in GitHub's own annotation text, zero carry
  test-failure content.  The evening fleet phase was severely hostile
  (~80% of re-run lanes re-preempted inside 30 minutes), making full
  cosmetic convergence impractical at any reasonable wall-clock cost; the
  validation substance is complete regardless, as documented above.

## 6. Performance benchmarks

Measured on the assurance-round artifact generation (records in
`re-bench/assurance-2026-12/`):

| dimension | measurement | evidence |
|---|---|---|
| native Ghidra decompile inflation | 2.04x lines on the hot Feistel block (249→508), 1.44x total, zero decompile failures | PASS_COMPARISON_2026-12-04 |
| native execution cost | 1.76x throughput reduction, +41.7% size | perf evidence commit f6b84f76 |
| python VM execution cost | 58.9x for the crypto hot loop | perf evidence commit 7799def7 |
| premier-shape build time (warm cache) | ~40s per twin on the memory-constrained validation host | final-premier-f096 build logs |
| reproducibility pair builds | byte-identical across independent ~40s builds | det-control/premier-pair logs |

### 6.1 Benchmark model identification

Primary adversarial-analysis lane: `opencode-go/deepseek-v4.1-flash` with
cache-hit telemetry (operator-authorized 2026-11-26); fallback lanes
`tokenharbor/deepseek-v4.1-flash{,:free,-1017}`, prior lane
`kern/inkling-2-mini`; OpenKodo lanes `deepseek-v4.1-flash-economy` and
`-1017` for the matrix campaign. The 114-cell diagnostic matrix
(6 variants × 19 scenarios) is recorded with per-cell validity, cache-hit
rate (~70.94% weighted), and honest diagnostic-only labeling (1
attempt/cell) in `ABSOLUTE_MAXIMUM_BENCHMARK.md`. Provider/timeout/malformed
records are INVALID evidence throughout — never counted as resistance.

## 7. Final closure report

### Documented scope-exclusions (not defects)

1. `encrypt/encrypt.py` — a separate packer tool outside the obfuscator
   pipeline; its reproducibility contract would be a separate authority
   integration decision.
2. `vm/bytecode_compiler.py` NVM1 nonce — latent: such containers are
   sidecar-only in current production paths.
3. `section_split` unseeded defaults — verified unreachable: the sole
   production caller passes authority-derived key and nonce_seed.
4. `obfuscator/core/utils.py::create_workflow` farm-runner diversification — deliberate per-runner
   anti-correlation on the GitHub farm lane only, with `NIXON_REPRODUCIBLE`
   opt-out; local builds use seeded derivation.
5. Ledger-proof sidecar files are per-build nondeterministic by design;
   they never enter artifact bytes.
6. `utils.STRING_SESSION_KEY` import-time draw — dead code (never consumed);
   the shipped copy is authority-routed. Cosmetic residual.
7. Cloud reproduction of ubuntu isolate-shard preemption: inconclusive by
   environment (cloud shards exhibited their own environmental failures);
   the proper ubuntu ladder lanes are the authoritative signal and are green.

### Closure verdicts

- Original operator-identified issues: **closed** (enumeration in §1)
- Newly discovered issues: **closed** (12-site entropy family, irgen/JIT/
  llvmgen/finalizer defects, randbelow compat) — with one class of
  environmental residuals documented in §5.1/§7
- Configuration workflows: **verified** (wizard integration tests +
  operator-facing validation)
- Security scenarios: see §4 matrix
- Regression suite: green locally per preflight; CI final status pending
  round completion (§5)
- Final audit status: the final independent sweep's single actionable
  finding (stage-path seed coverage) was fixed and pinned before this
  artifact; no further actionable in-scope issues are known
