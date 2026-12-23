# Final Audit Report — `nx-crypto-v2` Profile

**Branch:** `crypto-profile-v2` (off historical `remediation-pin-anchor`; not
pushed to main). **Status:** implementation, local verification, docs/paper
evidence complete; an AI-assisted cryptographic source review was performed and
its actionable findings remediated (§5f), but independent human cryptographic
review and AI-attacker evaluation are NOT performed. Historical G2
evidence/artifacts untouched.

**Post-baseline addendum:** the original branch/status line describes the
crypto-profile implementation handoff. The memory-context scanner and VM
snapshot/migration evidence described in §5e were added later on the
`ai-publishability` branch; they are bounded AI-assisted/first-party evidence
and do not close the independent-human-review or cross-host blockers.

## 1. Production execution path trace (Phase G)

Traced from build-time key derivation to runtime authentication/decryption in
the actual emitted example artifact:

1. **CLI**: no new flag was added. `build_project` calls
   `default_crypto_profile_for_args(args)`: `--package native` and
   `--package native-only` select `nx-crypto-v2` automatically; other
   packaging modes keep their existing path. Historical G2 artifacts remain
   NXS1/self-contained.
2. **Raw key**: `build_project` compiles native blob via `build_local_cython`;
   `blob_key = _build_bytes("pipeline.hybrid.blob-key", 32)`;
   `blob_key_hex` passed to `generate_hybrid_loader_script`.
3. **Generator**: resolves `_crypto_profile_id = nx-crypto-v2`; native-only
   keeps fallback disabled (CI bypass off, fatal exit on failed load), while
   native package retains its section/fallback layer with v2 root PRK and
   NXAE2 fallback envelope (no NXS1 decoder). Computes operator/pin factor
   validation, raw key, build id;
   `_v2_root_prk = crypto_profile_v2.root_prk(...)`; builds per-platform
   canonical contexts. Packs each native blob via
   `crypto_profile_v2.seal_with_root_random(_v2_root_prk, "native-payload",
   context, _nb_seal)`, which derives purpose key with HKDF-Expand, generates
   fresh 96-bit random nonce, seals with `cryptography.ChaCha20Poly1305`,
   returns envelope + metadata, wipes mutable purpose key. Embeds base64
   NXAE2 envelope in `NATIVE_BLOBS`, public contexts in
   `_NX_CRYPTO_CONTEXTS`, profile/version constants, and verbatim pure runtime
   source (`PURE_PYTHON_V2_RUNTIME_SOURCE`).
4. **Loader emission**: template replaces v2 runtime source/helpers/branch and
   native open line; v2 branch of `_nx_key_reconstruct` reconstructs root PRK
   via `_nx_v2_reconstruct_root` from XOR shares + split-bootstrap R + factors;
   legacy `_xor_decrypt` body replaced with fail-closed stub; v2 metadata sink
   -> manifest `crypto`.
5. **Runtime load**: `_load_native` chooses platform `blob_key`, base64
   decodes candidate envelope, calls `_nx_v2_open_native(_cand,
   _NX_EFF_KEY, _NX_CRYPTO_CONTEXTS.get(blob_key, ""))`.
6. **Authentication/decryption**: `_nx_v2_open_native` ->
   `_nx_v2_open_envelope`: HKDF-Expand purpose key (mutable bytearray) ->
   `_nx_v2_open_with_key` parses header, checks expected context with
   `compare_digest`, computes Poly1305 tag over header AAD+ciphertext, checks
   `compare_digest` before decrypting in-place to mutable `bytearray`;
   `finally` zeros purpose key. `_nx_v2_reconstruct_root` wipes mutable
   factor/root buffers in finally; outer branch wipes shares/raw.
7. **Handoff**: successful ELF plaintext memory locked best-effort; strict
   branch calls `_nx_zeroize_key_material()` (ctypes.memset zeroes
   `BLOB_KEY`/`_NX_EFF_KEY`) before Linux memfd write and `CDLL`/dlopen;
   outer finally wipes blob_data/unlocks/closes. Failure exits 78 with no
   fallback/payload.
8. **Evidence**: actual build/run log + manifest + artifact hash in
   `docs/evidence/crypto_profile_v2/example_build.json`; tests inspect source
   and exercise loader functions; real artifact executed output matches.

## 2. Deliverables status

| Required deliverable | Location / status |
|---|---|
| 1. Architecture and design rationale | `docs/CRYPTO_ARCHITECTURE_V2.md` |
| 2. Historical AES-GCM/ChaCha/HKDF/NXS1 decisions | `docs/CRYPTO_MIGRATION_HISTORY.md` |
| 3. Formal threat model and claims | `docs/CRYPTO_THREAT_MODEL_V2.md` |
| 4. Exact envelope specification | `docs/CRYPTO_ENVELOPE_V2.md` |
| 5. Key lifecycle and zeroisation | `docs/CRYPTO_KEY_LIFECYCLE_V2.md` |
| 6. Production implementation in native pipeline | `obfuscator/core/crypto_profile_v2.py`, `obfuscator/core/pipeline.py`, `obfuscator/build_manifest.py`; default for native builds with no new CLI flag |
| 7. Comprehensive unit/integration tests | `tests/test_crypto_profile_v2.py` (62 tests) plus `tests/test_crypto_v2_section_boundary.py` (22 boundary/integration tests) |
| 8. KAT/interoperability vectors | `tests/fixtures/crypto_profile_v2_vectors.json` |
| 9. Negative/tamper test report | `docs/CRYPTO_V2_TEST_REPORT.md` |
| 10. Memory forensics results | `docs/CRYPTO_V2_MEMORY_FORENSICS.md`, `docs/evidence/crypto_profile_v2/memory_capture_summary.json`, `docs/evidence/crypto_profile_v2/memory_capture_context_scan.json` |
| 11. Performance benchmark report | `docs/CRYPTO_V2_PERF_REPORT.md`, `docs/evidence/crypto_profile_v2/performance.json` |
| 12. Updated architecture/feature docs | `docs/ARCHITECTURE.md`, `docs/CRYPTO_REVIEW.md`, `obfuscator/lowering_DESIGN.md`, `README.md`, `docs/CHANGELOG.md`, `docs/FEATURES.md`, `docs/LIMITATIONS.md`, `docs/MAXIMUM_SECURITY.md`, `THREAT_MODEL.md` etc. |
| 13. Updated paper sections/figures/tables | `paper/main.tex` new v2 section + Appendix C C14 row; recompiled PDF; see paper README/REVIEW |
| 14. Updated machine-readable evidence/claim records | `paper/artifact/claim_evidence_matrix.json` claim C14; docs evidence JSON |
| 15. Reproducible new-profile example build | `examples/crypto_v2_demo.py`, `scripts/build_crypto_v2_example.py`, `docs/evidence/crypto_profile_v2/example_build.json` |
| 16. Migration and compatibility guide | `docs/CRYPTO_V2_MIGRATION_GUIDE.md` |
| 17. Complete audit report | this file plus `docs/CRYPTO_V2_DESIGN_REVIEW.md` |
| Internal design review (Phase C) | `docs/CRYPTO_V2_DESIGN_REVIEW.md` |

## 3. Exact files/functions modified/added

Added:

- `obfuscator/core/crypto_profile_v2.py` — `hkdf_extract`, `hkdf_expand`,
  `root_prk`, `derive_purpose_key`, `derive_metadata_mac`,
  `canonical_context`, `manifest_context`, `generate_nonce`,
  `seal_envelope`, `seal_envelope_random`, `seal_with_root_random`,
  `open_envelope_with_key`, `open_envelope_pure`,
  `open_envelope_cryptography`, `parse_envelope`, `envelope_metadata`,
  `resolve_profile_id`, `PURE_PYTHON_V2_RUNTIME_SOURCE`.
- `tests/test_crypto_profile_v2.py`, `tests/fixtures/crypto_profile_v2_vectors.json`.
- `scripts/build_crypto_v2_example.py`, `examples/crypto_v2_demo.py`.
- `scripts/benchmark/bench_crypto_profile_v2.py`.
- `scripts/crypto_v2_memory_capture.py`,
  `scripts/analyze_crypto_v2_memory_capture.py`,
  `scripts/analyze_crypto_v2_memory_context.py` (post-baseline context scan).
- `tests/test_memory_context_scanner.py` (post-baseline scanner regression
  tests).
- `docs/CRYPTO_ARCHITECTURE_V2.md`, `CRYPTO_MIGRATION_HISTORY.md`,
  `CRYPTO_THREAT_MODEL_V2.md`, `CRYPTO_ENVELOPE_V2.md`,
  `CRYPTO_KEY_LIFECYCLE_V2.md`, `CRYPTO_V2_DESIGN_REVIEW.md`,
  `CRYPTO_V2_MIGRATION_GUIDE.md`, `CRYPTO_V2_TEST_REPORT.md`,
  `CRYPTO_V2_PERF_REPORT.md`, `CRYPTO_V2_MEMORY_FORENSICS.md`,
  `CRYPTO_V2_AUDIT_REPORT.md`.
- `docs/evidence/crypto_profile_v2/{example_build,performance,memory_capture_summary}.json`;
  post-baseline `{memory_capture_context_scan,memory_capture_production_context_scan}.json`.

Modified:

- `obfuscator/core/pipeline.py`: import crypto v2 module; build parser
  new CLI flag; `default_crypto_profile_for_args`; `build_project`
  default selection/metadata sink/manifest crypto; generator signature
  `crypto_profile`, `crypto_metadata_sink`; strict mode for v2; v2 root
  derivation/contexts/envelope packing/metadata MAC; template constants/
  runtime source/helpers/branch/open line; legacy XOR decoder fail-closed stub
  in v2.
- `obfuscator/build_manifest.py`: optional `crypto` manifest field.
- Docs/README/architecture/crypto review/lowering design/changelog/feature/
  limitations/security docs and paper/claim matrix/paper text/PDF.

## 4. Audit findings and unresolved issues

1. **Independent human cryptographic review not performed** (an AI-assisted source review is recorded in §5c and is not a substitute). All cryptography,
   HKDF schedule, envelope design, runtime parity and threat model are
   first-party. External reviewer must cover checklist in
   `docs/CRYPTO_THREAT_MODEL_V2.md` §7 before production certification.
2. **AI-attacker evaluation not run for v2.** Historical G2 results measure
   NXS1 only; no new benchmark lanes/matrix were run. Paper must keep v2
   claims separate as implementation/local validation.
3. **Pre-wipe memory exposure remains (measured lifecycle window).** A
   15-capture single-host sweep (delays 0.10--0.60 s plus repeats and
   marker-triggered captures) found raw root PRK/purpose key bytes at
   0.10--0.50 s and no exact-byte hits at 0.55/0.60 s or post-marker in that
   sweep; CPython immutable copies/allocator retention/hostile hosts cannot be
   wiped. Positive-controlled rescanning found no partial-only overlapping raw
   fragments or scoped encoded fragments and no copies in the scanned
   transformed forms. Controlled CPython experiments showed freed
   immutable-`bytes` exact
   residue in 6/6 minimal/GC controls, eliminated by one intentional reuse
   workload, with zero hits after controlled `bytearray` wiping; remaining
   representations/key-schedule state and multi-host replication are still
   untested. This is an observed exposure window, not a guaranteed zeroisation
   timestamp.
4. **Pure-Python runtime side-channel limitation.** No constant-time claim;
   runtime is ~23x slower than NXS1 open for non-empty payloads in measured
   one-host samples (e.g. median 77 ms vs 3.4 ms at 64 KiB; 1.27 s vs 55 ms
   at 1 MiB). Consider vetted native crypto runtime for future
   deployment/profile version.
5. **Client-side key ceiling.** Artifact alone still contains shares/fragments
   enough to reconstruct raw key when unbound; bound factors add capability
   checks but legitimate client can decrypt. Not server-side secrecy.
6. **Random nonce breaks bit-reproducible builds.** Deliberate security
   trade-off; deterministic test vectors provided. Random 96-bit nonces give a
   q(q-1)/2^97 collision bound per derived key, not deterministic uniqueness;
   seeded builds still have deterministic key material and fresh nonces; seed
   reuse remains operator risk and q must be bounded or keys rotated.
7. **Replay/rollback not part of envelope.** Existing separate gates; no
   false anti-replay claim.
8. **Manifest metadata MAC verifiability.** Keyed metadata MAC requires build
   secret to verify; public verification relies on existing manifest
   signature/trust anchor. Documented rather than overclaimed.
9. **Native-with-fallback packaging.** `--package native` keeps its existing
   fallback/section layer: native payload is NXAE2 v2; section pack is keyed
   from the v2 root PRK; non-section fallback gets an NXAE2 envelope; no NXS1
   decoder is emitted. Native-only remains strict with no fallback. Both
   packaging modes were built and executed successfully after removing the
   extra flag/restriction.
10. **Full repository test tree/large matrix not run** in this session; focused
    tests + focused paper/artifact tests were run. CI status not claimed green.

## 5. Independent review readiness package

Provided: architecture/design rationale, data-flow diagram, key hierarchy/KDF
labels, envelope spec, nonce strategy, key lifecycle/wipe table, threat model,
RFC/vector fixtures, negative/tamper test report, interoperability results,
performance measurements, memory capture findings, migration guide, and this
audit report. Independent review must still be performed and recorded by an
external reviewer; until then status remains **NOT REVIEWED**.

## 5a. Local verification results at handoff

- `tests/test_crypto_profile_v2.py`: **56 passed at the baseline snapshot** (54 original plus 2 multiprocess/fork nonce tests); 62 after the AI-review remediation tests were added; `tests/test_crypto_v2_section_boundary.py`: 22 passed; combined focused v2 + section-boundary + seed-policy + paper/artifact + manifest + CLI suite: **164 passed**.
- New-profile + section-boundary + seed-policy + paper/artifact consistency +
  manifest + CLI-reference suite: **164 passed**.
- **141 passed, 1 skipped** in the verified historical crypto/loader/artifact suite and research-numbers/section suite. Coverage included NXS1, key_emit, operator
  shard, memory lifetime, native path, ChaCha20-Poly1305, AEAD migration,
  artifact tamper, and section split.
- `scripts/verify/preflight.py --quick`: **all gates pass** (collection, ruff,
  undefined globals, core facade currency, CLI reference drift, workflow YAML,
  cargo runtime/relay).
- `paper/artifact/reproduce.py`: **PASS** over the 54-file bundle with updated
  `SHA256SUMS`.
- `paper/artifact/scoring_verifier.py`: PASS (separately implemented internal
  verifier; not third-party validation).
- Example v2 artifact (`59c36fcc...3e91f1`, 1,254,964 bytes) executed rc=0
  with expected output; legacy-profile v1 control artifact
  (`629fdda0...c537cc`, 1,218,609 bytes) executed rc=0.
- v2 performance evidence refreshed with one warm-up plus 30 repeats
  (15 for 1 MiB open), median/p95/p99/stdev/mean-CI half-width, separate
  bootstrap median intervals, environment identity, peak memory and 128/128
  parallel nonce uniqueness; three independent process sessions also recorded.
- v2 memory sweep: 15 captures (0.10--0.60 s in 0.05 s steps, repeats at
  0.35/0.45 s, two marker-triggered); raw root/purpose key bytes at
  0.10--0.50 s, none at 0.55/0.60 s or post-marker in that single-host sweep.
- Rebuilt PDF: 55 pages, 51 bibliography entries, 14 numbered tables, 0
  overfull/undefined references/citations, 199-word abstract, SHA-256
  `23b3608c0202a75e745dce4d47899b729fcf70959905425282bebab16fed97f1`;
  `main.tex` SHA-256
  `0493485f9e8042605c4a2192e263373d371e25319b8edda052aed7ed2e84196c`.

## 5b. Second audit (2026-12-22) resolution status

| Finding | Status | Local action |
|---|---|---|
| A — benchmark CI uses normal 1.96 instead of Student's t; p95/p99 over-interpreted at small n | Fixed (local) | `bench_crypto_profile_v2.py` now uses two-sided 95% Student's t critical values (`ci95_method=student_t_two_sided_95_mean`, t critical stored), retains normal approximation only for comparison, labels p95/p99 as descriptive nearest-rank statistics, and notes within-process timings are not independent sessions. Rerun with 30 repeats (15 for 1 MiB): 64 KiB median 77.5 ms, p95 83.7 ms, stdev 2.2 ms, mean 95% t-CI half-width 0.82 ms, bootstrap median interval 77.1--78.5 ms; 1 MiB median 1.23 s, p95 1.31 s, mean t-CI 12.1 ms. `ci95_mean_halfwidth_s` is for the mean (`ci95_estimand=mean`), not the median; bootstrap median intervals are separate; t lookup exact-table df<=30/Cornish-Fisher df>30. |
| B — nonce operational boundaries / production enforcement / multiprocess+fork tests | Improved (local) | Added independent-process (8x4) and forked-child (8) nonce-uniqueness tests; seed-use ledger now locks concurrent builders, rejects cross-artifact reuse and same-artifact/same-seed rebuild unless `NIXON_REPRODUCIBLE=1`; docs keep q(q-1)/2^97 bound, no global ledger/snapshot guarantee. |
| C — memory scan blind spots / production config | Improved (bounded local scan) | Added explicit limitations and `docs/CRYPTO_V2_PRODUCTION_BENCHMARK.md`; later implemented positive-controlled overlapping-fragment/transformed-copy/allocation-context scans over single-host unbound, pin+shard, and signed/licence/local-chain/pin+seal+table spot-check captures. No partial-only overlapping raw/canonical encoded key-material fragments and no scanned transformed key-material copies were found. The schema-v2 pin+shard rescan measured release-pin/seal-shard residue; the fuller-production scan additionally measured licence-material/table-shard residue and exact serialized licence-token copies. Exact raw pin copies and canonical pin/shard hex text persisted post-marker in both production scans, and exact licence-material and serialized-licence-token copies persisted post-marker in the fuller scan; all encoded/input fragments were contained in full copies and no partial-only input fragments were found. A controlled CPython allocator experiment showed freed immutable-bytes exact residue in 6/6 minimal/GC controls, eliminated by one intentional reuse workload, and zero hits after controlled bytearray wiping. TOTP-enabled/public-chain production configuration, non-exact/parsed licence-token representations, remaining representations/key-schedule state and multi-host replication remain open. |
| D — independent primitive/AEAD review | Open (external) | `docs/EXTERNAL_SECURITY_REVIEW.md` records pending status, scope and required report; no reviewer/sign-off claimed. |
| E — HKDF factor entropy assumptions | Improved (local) | Added factor entropy/assumption table in paper (`tab:v2factors`) and docs; independent composition review remains pending. |
| F — section-layer security boundary | Improved (local) | Added `docs/CRYPTO_V2_SECTION_SECURITY.md`, paper boundary matrix (`tab:v2boundaries`), and `tests/test_crypto_v2_section_boundary.py` (22 tests: six direct negative cases plus sixteen integration-level emitted-loader tests covering valid execution, omission, duplication, reordering/relabelling, substitution, cross-build transplantation and no silent v2 downgrade). |
| Additional | Improved (local) | Added evidence-independence/assurance table (`tab:assurance`); non-constant-time caveat in conclusion; NXS1 labelled unauthenticated comparison; production/independent reproduction/review pending records; external validation staging directory separate from historical 54-file bundle. |

Still open/unperformed (explicitly not claimed): independent cryptographic
review, independent reproduction, independent adjudication, full v2
AI-attacker matrix, second model/provider lane, matched unprotected control,
complete post-remediation rerun, production-provisioned multi-host
performance/memory benchmark, remaining memory representations/key-schedule
state and multi-host replication. Positive-controlled overlapping-fragment
and scanned transformed-copy checks are complete for the existing single-host
captures only.

## 6. Commit and branch details

- Branch: `crypto-profile-v2` created from `remediation-pin-anchor`
  (`36405b20`); historical commits/artifacts untouched; branch pushed to the
  origin repository for external audit access and fast-forward merged into
  `master` at commit `77669320` (both remote refs at `77669320`).
- New commits are clean, reviewable, and contain no tool/agent attribution or
  co-author trailers. Final commit hashes are reported in the completion
  report response.


## 5c. Third audit (2026-12-22) resolution status

- **Statistics:** renamed interval field to `ci95_mean_halfwidth_s` with
  `ci95_estimand=mean`; added separate deterministic bootstrap 95% median
  intervals; documented exact t lookup for df<=30 and Cornish-Fisher
  approximation for df>30; noted within-process correlation; rerun with 30
  repeats (15 for 1 MiB). Paper wording separates median, p95 and mean-CI.
- **Editorial scope:** implementation section retitled and reframed as
  supplementary engineering evidence not evaluated in G2; neutral
  authenticated-envelope terminology used in prose; related-work duplicate
  citation/spacing fixed; product-feature catalogue shortened; "premier"
  wording replaced.
- **Section integration:** `tests/test_crypto_v2_section_boundary.py` expanded
  to 22 tests including sixteen emitted-loader integration tests (valid,
  same-key substitution, cross-build splice, mutation cases, production
  self-check control/mutation, and re-stamped production-integrity-valid
  section-authentication cases).
- **Still pending/open:** cross-host/heterogeneous migration nonce uniqueness
  after bounded same-host memory-state and live-network migration evidence,
  production-provisioned memory and performance experiments,
  remaining memory representations/key-schedule state and multi-host memory
  replication (overlapping encoded/raw fragment, scanned-transform and bounded
  allocator-liveness controls now done on single-host/local captures),
  independent human cryptographic review,
  independent reproduction/adjudication, full v2 AI campaign, second model
  lane, matched unprotected control and complete post-remediation rerun. No
  external/independent claim is made.


## 5d. Fourth audit (2026-12-22) resolution status

- **Manuscript structure:** detailed authenticated-envelope material moved from
  Results II into Appendix `app:v2`; main Discussion retains only a short
  scope-setting paragraph. This keeps Campaign G2 as the singular empirical
  study and treats the redesign as supplementary engineering evidence.
- **Section integration coverage:** 22 tests now include emitted-loader
  same-key substitution, exact expected failure assertions (137 silent for
  structural pack failures; 6 + authentication diagnostic for v2 downgrade),
  a production self-check control/mutation test with normal integrity checks
  enabled (no CI/version-skip env), and re-stamped production-integrity-valid
  cases proving the section-stream path rejects each mutation after the outer
  integrity gate passes.
- **Wording/table legend:** awkward flag-overlap phrase removed; +/-/yes
  legend added to related-work table.
- **Still open:** all external assurance/experiment/publication items remain
  explicitly unperformed (see `docs/EXTERNAL_SECURITY_REVIEW.md`,
  `docs/INDEPENDENT_REPRODUCTION.md`, `docs/CRYPTO_V2_PRODUCTION_BENCHMARK.md`).


## 5e. AI-assisted assurance progress (2026-12-22, not human independent)

- **Clean-worktree reproduction (AI-assisted):** an independent-context AI
  subagent in a detached worktree under `<operator-local>` at commit
  `9a940916` reproduced `reproduce.py` PASS (54 files), `scoring_verifier.py`
  PASS, hidden-vector
  demo PASS (10/10 Bubblewrap), and 164 focused tests passed; report at
  `docs/evidence/ai_assurance/independent_reproduction_ai.md`.
- **Blinded adjudication (AI-assisted):** independent-context AI subagent
  working only from blinded inputs matched Policy A/B aggregate counts and 14
  per-lane fields with 0 disagreements; documented differences were 3 timeout
  exclusion-reason wordings, 2 depth overrides absent from blinded input, and
  Policy C's operator-recorded `observed_execution_attempt` flag; reports at
  `docs/evidence/ai_assurance/independent_adjudication_ai.{md,json}`.
- **Production/memory spot checks:** single-host production-provisioned
  pin+shard artifact benchmark (10/10 rc=0, median 1.171 s), a fuller
  signed/licence/local-chain/pin+seal+table benchmark (10/10 rc=0, median
  0.5779 s), three-point production-provisioned memory captures, positive-controlled context-aware
  overlapping-fragment/transformed-copy scans, and a controlled CPython
  allocator-liveness/residue experiment. Across 15 unbound captures
  (1,651,920,896 bytes) the scan found 21 pre-wipe key-material exact full
  copies, 525 overlapping raw fragments exactly contained in those copies,
  zero partial-only raw/encoded fragments and zero scanned transformed
  key-material copies; across three pin+shard captures (331,374,592 bytes) it
  found four pre-wipe key-material exact full copies, 100 contained raw
  fragments, zero partial-only raw/encoded key-material fragments and zero
  scanned transformed key-material copies. The schema-v2 pin+shard scan also
  measured supplied provisioning inputs: one exact raw release-pin copy per
  capture including post-marker, 23 canonical lowercase pin hex-text copies
  and 20 canonical lowercase shard hex-text copies across the three captures,
  zero exact raw seal-shard copies, and zero partial-only raw/encoded input
  fragments (all encoded fragments were contained in the full hex copies).
  A fuller-production signed/licence/local-chain/pin+seal+table scan
  (local py-evm/eth-tester over loopback JSON-RPC; no TOTP or public-chain
  RPC) scanned 345,591,808 bytes across three captures. Correct provisioning
  succeeded in 10/10 startup/run samples (median 0.5779 s), negative pin/
  licence controls failed closed, and manifest hash/signature verification
  passed. It found four pre-marker key-material exact copies and none
  post-marker, while three exact licence-material input copies per capture,
  one exact serialized licence-token copy per capture, one exact raw pin copy
  per capture, and canonical pin/seal/table lowercase
  hex text persisted through post-marker. All overlapping raw/encoded input
  fragments were contained in full copies and no partial-only input fragments
  were found; detail serialization truncated redundant fragment records under
  the 1,024-hit-per-capture cap but aggregate/per-label counts are complete. The
  encoded scan covers canonical hex16/base64-12 overlapping
  fragments plus independent padded base64/base64url encodings of overlapping
  raw 8-byte fragments; the transformed scan covers reversed
  raw/hex/base64/base64url, spaced/colon hex, and UTF-16/UTF-32 LE/BE
  hex/base64 full copies; shorter encoded fragments, UTF-16/UTF-32
  overlapping encoded fragments,
  independent raw-fragment encodings outside the scoped padded
  base64/base64url 8-byte forms, arbitrary/nested representations,
  and hash-internal compression state remain unexamined. TOTP seed
  residue in scanned raw/base32 enrolment representations is measured in the
  TOTP-enabled scan with zero hits; supplementary extended-representation,
  base32, and HMAC-pad scans of the TOTP-enabled captures (positive controls
  passing) found zero zlib/gzip/raw-deflate compressed, mixed-case hex, and
  base32/base32hex full copies, zero UTF-16LE/BE overlapping hex and
  hex-of-raw key-material fragments, and zero HMAC ipad/opad pad forms. A
  key-schedule-state scan (keystream needles proven correct by envelope
  Poly1305 verification, ciphertext-coincident needles excluded — 80 of
  4,836 envelope blocks are byte-identical to keystream where plaintext is
  zero, so unfiltered matches are indistinguishable from legitimate
  in-memory ciphertext copies) found one genuine derived-material residue
  class: one Poly1305 one-time-key copy per pre capture (counter-0 output
  cannot coincide with ciphertext). That residue was remediated —
  keystream blocks now pack into a wiped caller-owned `bytearray` so no
  immutable temporary exists — and a seven-capture verification scan on
  the rebuilt artifact found zero Poly1305-OTK copies, zero keystream,
  zero full RFC 8439 state blocks, and zero HOTP digests; all input
  extended-fragment hits are substrings of the documented canonical
  hex-text residue. The
  allocator experiment scanned 491,356,160 bytes across 24 controlled
  captures: negative controls zero, live controls positive, freed
  immutable `bytes` exact residue present in 6/6 minimal/GC captures with
  zero-refcount/type/length shape, intentional same-size reuse zero in 3/3,
  and wiped `bytearray` arms zero in 6/6. Allocation-shape context is still
  heuristic, and the controlled experiment does not classify artifact hits.
  Multi-host and complete production-configuration replication remains
  pending.
- **VM snapshot/migration nonce evidence (AI-assisted):** the initial single
  internal-qcow2 snapshot negative is historical only and must not be read as
  safety evidence. In five of five same-host QEMU/TCG external memory-state
  migration-file restore trials without VM generation ID, source and restored
  VMs repeated the first three to four 32-byte `getrandom` outputs before
  divergence. Four vmgenid-enabled control trials showed no repetition; three
  instrumented repeats confirmed a fresh restore GUID. A follow-up same-host
  loopback live-network migration study used a real concurrent `-incoming`
  destination. Normal completed migration had no overlapping sequence/random
  output in nine of nine trials while the source remained paused (expected
  exact-state behavior, not clone-safety evidence). In deliberate
  post-migration execution forks, outputs repeated in three of three trials
  without vmgenid and three of three fixed-same-GUID trials, versus zero of
  three with fresh auto-generated destination GUIDs. This is bounded
  probe-level evidence, not cross-host coverage or an NXAE2 end-to-end
  collision. Reports: `docs/evidence/ai_assurance/vm_snapshot_nonce_extended.md`,
  `vm_snapshot_nonce_extended_summary.json`, `vm_live_migration_nonce.md` and
  `vm_live_migration_nonce_summary.json`; cross-host/heterogeneous migration
  remains open.

- **Explicit limitation:** these are AI-assisted checks, not independent human
  cryptographic review, human reproduction, or human adjudication; the paper
  and ledger keep human external items open.


## 5f. AI-assisted cryptographic source review and remediation (2026-12-22)

**This is AI-assisted review, not an independent human cryptographic review.**
An independent-context AI subagent reviewed the frozen baseline
`9a940916` and wrote `docs/evidence/ai_assurance/crypto_review_ai.md`. It
verified the review-package manifest hashes and emitted-runtime parity, and
assessed the NXAE2 core as substantially sound under the stated threat model
with **no Critical/High defect confirmed in the core**. It filed nine
findings; the dispositions are:

| Finding | Disposition |
|---|---|
| F-1 section v3 seeded nonce/pack-id reuse | Fixed: deterministic nonce material now binds the key and payload digest (`nonce_base`), so changed payloads/keys cannot reuse section keystreams or pack identity; same inputs stay reproducible. `tests/test_seed_reuse_finding.py`, `tests/test_crypto_test_vectors.py`, bundle vector updated. |
| F-2 emitted loader accepted spliceable v2/v1 | Fixed: all emitted loaders (and `stream_join`) refuse pre-v3 packs by default; legacy compatibility is explicit (`allow_legacy_v2=True`) and `require_v2=True` overrides it. `tests/test_section_split.py`, `tests/test_crypto_v2_section_boundary.py`. |
| F-3 `metadata_mac` unverified; unsigned manifest accepted | Fixed for public-verifier posture: `verify_manifest` refuses `crypto` metadata unless the manifest is signed and verified against a trusted anchor; unsigned crypto metadata reports `ok: False, metadata_mac_verified: False`. Legacy non-crypto unsigned manifests keep their documented hash-only behavior. `tests/test_crypto_profile_v2.py`. |
| F-4 Poly1305 partial final block | **Withdrawn after RFC adjudication**: the RFC 7539 §2.5.2 known-answer vector (`a8061dc1305136c6c22b8baf0c0127a9`) matches the original little-endian `block + b"\x01"` encoding. Zero-padding before `0x01` fails the RFC vector. Regression KAT added; no code change. |
| F-5 root PRK lifecycle | Fixed: key material is zeroized after unmarshal/before payload execution on fallback/section paths and before memfd/dlopen on the native path for every profile; the outer `finally` still clears on exit. |
| F-6 v2 rollback lineage root | Fixed: `_nx_v2_reconstruct_root` sets `_NX_ROLLBACK_ROOT` from the stable customer-salt/licence lineage before returning, matching legacy semantics where a lineage exists. `tests/test_crypto_profile_v2.py`, `tests/test_rollback.py`. |
| F-7 explicit nonce without test-only flag | Fixed: `seal_envelope` refuses an explicit nonce unless `_test_only_nonce=True`; tests updated. |
| F-8 purpose not token-validated | Fixed by validation: purposes must be printable non-space ASCII without `|;=,`; negative tests added. Length framing remains possible future hardening. |
| F-9 seeded artifact-core nonce determinism | Fixed: the artifact-core nonce is now `HMAC-SHA256(encryption_key, "nixon-artifact-core-nonce-v1|" || compressed_plaintext)[:12]`, eliminating key+nonce reuse across changed payloads under one seeded key while preserving same-input reproducibility. `tests/test_x7_unified_aead.py`, `tests/test_build_seed_policy.py`, `tests/test_crypto_profile_v2.py`. |

Residual status: AI-assisted review is supplementary evidence. An independent
human cryptographic review (B05) remains required and unperformed.
Post-remediation local verification: 170 passed (7-file focused suite), 449
passed (27-file crypto/section/manifest/paper suite), 493 passed (extended
30-file suite including build-id/failure-mode/hybrid-loader fixes), and 530
passed in the latest 34-file suite adding memory-context-scanner,
allocator-residue and VM evidence consistency tests; the
`crypto-container` partition (185 files) reported 1497 passed, 1 skipped, and
the `licensing-updates` partition (65 files) reported 499 passed. Both
partitions returned rc=0; the 495-file `build-native-loader` partition was
not completed in full -- an isolated run hit the 1800 s bound (rc=124,
timed out, not green), after partial runs fixed three pre-existing test
harness/assertion failures.

## 5g. AI-only matched-control pilot (bounded signal)

A small AI-only matched-control pilot is recorded in
`docs/evidence/ai_assurance/matched_control_pilot.md`. The unprotected source
lane recovered the secret. A first protected artifact was unbound and was
also recovered, which is the documented client-side ceiling and therefore an
**invalid comparison**. A pin+shard-bound rebuild executed correctly with the
secrets and failed closed without them; its AI lane returned `null`/`null`
(confidence 0.8) after identifying the pin/shard binding and failing
Poly1305 authentication with artifact-only material. This is a bounded
one-lane signal on one synthetic target, not the Campaign G2 matched-control
protocol or a statistical result. Ledger B08 is RESOLVED: the frozen-protocol
matched campaign ran 2026-12-23 (60/60 valid, 36/60 exact, 60/60 verified
vs protected 0/60/0/60; `docs/evidence/ai_assurance/matched_control_campaign.md`).
