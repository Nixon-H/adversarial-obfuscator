# Verification, Negative-Test, and Interoperability Report — `nx-crypto-v2`

**Status:** local first-party verification; independent review NOT performed.
Historical Campaign G2 evidence was not modified. All commands below are
reproducible in the repository; evidence files live under
`docs/evidence/crypto_profile_v2/`.

## 1. New-profile test suite

Command (repository root, fast local pytest, writable `TMPDIR` outside the
packed `/tmp`):

```bash
TMPDIR=<writable-tmp> python3 -m pytest -q \
  tests/test_crypto_profile_v2.py --tb=short -p no:cacheprovider
```

Result: **56 passed** at the 2026-12-22 audit revision (54 at the original implementation checkout; two multiprocess/fork nonce tests were added).

Coverage:

1. **Known-answer tests**
   - RFC 5869 HKDF-SHA256 Test Cases 1, 2, 3: PRK and OKM match published
     vectors; cross-checked with `cryptography` `HKDF`.
   - RFC 8439 ChaCha20-Poly1305 test vector matches published ciphertext/tag,
     cross-checked with the separate first-party in-tree
     `encrypt.chacha20poly1305` implementation (differential check, not
     independent cryptographic validation).
   - Deterministic NXAE2 envelope vector (header, ciphertext, tag, full
     envelope hex/SHA-256) and deterministic key-schedule/metadata-MAC vector
     in `tests/fixtures/crypto_profile_v2_vectors.json`.
2. **Interoperability**
   - Build-side `cryptography` seal opens with pure-Python runtime, and
     pure-Python/cryptography opens agree.
   - Separate first-party `encrypt/chacha20poly1305.py` seals/opens NXAE2
     header/AAD and ciphertext/tag bytes identically (interoperability check,
     not independent review; the runtime shares `artifact_aead.py` source
     verbatim).
   - `PURE_PYTHON_V2_RUNTIME_SOURCE` starts with the canonical
     `PURE_PYTHON_AEAD_SOURCE` verbatim (no forked primitive implementation).
3. **Key schedule**
   - Known root PRK/purpose key/metadata MAC match.
   - Build id, licence material, seal shard, table shard, release pin each
     change derivation; purpose and context produce distinct keys; unsafe
     context delimiters/oversize rejected; public customer salt only affects
     through SHA-256 digest in context.
4. **Envelope format and nonce policy**
   - Exact byte layout/version/KDF/AEAD/flags/lengths/context/tag offset.
   - Round-trip across block boundaries (0, 1, 15, 16, 17, 63, 64, 65, 4097
     bytes) with pure and cryptography backends.
   - 128 repeated seals same key/plaintext/context produce 128 distinct
     nonces/envelopes; 32 root-helper seals distinct; 24 concurrent thread
     seals distinct; production helper has no nonce parameter.
   - Explicit nonce determinism confined to low-level test API.
5. **Negative/tamper matrix (fail closed)**
   - Wrong key, wrong expected context, context substitution, header-only
     same-length context rewrite, cross-platform/cross-profile rejection.
   - Parametrized tampering of magic, version, KDF id, AEAD id, reserved
     flags, nonce, context length, ciphertext length, context byte,
     ciphertext byte, tag byte, trailing byte, truncation.
   - Truncation at lengths 0/1/4/29/30/45, zero/oversize context length,
     ciphertext length above counter limit, wrong key/nonce lengths, invalid
     context at sealing.
6. **Emitted-loader integration**
   - v2 loader contains `FALLBACK_BLOB = "DISABLED"`, profile constant,
     `_nx_v2_open_native` call, no legacy `_plain = _xor_decrypt` native call,
     no legacy NXS1 decoder body (fail-closed stub), embedded NXAE2 blob.
   - Loader reconstructs root, opens valid envelope to mutable `bytearray`
     plaintext equal to ELF; tampered tag and wrong context raise before
     plaintext.
   - Legacy NXS1 envelope rejected by v2 loader; v1 loader default remains
     NXS1 and opens legacy blobs; cross-profile confusion fails.
   - Release pin: correct preferred/alias accepted, wrong pin derives wrong
     root and fails auth, missing/malformed fails key schedule; pin text not
     in loader.
   - Operator shards: seal/table bound, uppercase canonicalized, missing
     shard auth failure, weak shard rejected; shard values not in loader.
   - Customer salt changes context/key; split-bootstrap combines R before
     HKDF and opens.
   - Purpose key wipe `finally` and root key wipe before `_ct_loader.CDLL`
     present in emitted source; no full plaintext immutable-return formula in
     v2 pure open.
7. **Manifest**
   - v2 `crypto` metadata includes profile/format/KDF/AEAD/contexts/platform
     nonce/envelope metadata and `metadata_mac`; `write_manifest` carries it
     in the manifest body.
8. **Historical compatibility / default selection**
   - Internal generator legacy profile `nx-g2-nxs1-v1` keeps NXS1 envelope and
     legacy effective-key derivation; no `--crypto-profile` CLI flag exists;
     `default_crypto_profile_for_args` selects v2 for `--package native` and
     `--package native-only`, and legacy for non-native builds; unsupported
     aliases are rejected by `resolve_profile_id`.

## 2. Existing/historical regression suites

Focused historical crypto/loader suites run unchanged:

```bash
TMPDIR=<writable-tmp> python3 -m pytest -q \
  tests/test_key_emit.py tests/test_memory_lifetime.py \
  tests/test_native_path_live.py tests/test_operator_blob_key.py \
  tests/test_stream_xor_nxs1.py tests/test_native_only_no_fallback.py \
  tests/test_manifest_native_blob.py tests/test_build_manifest.py \
  --tb=short -p no:cacheprovider
```

Result at implementation checkout: **95 passed, 1 skipped** (the skipped test
is the existing opt-in full native E2E test requiring `NIXON_E2E_NATIVE=1`; real
native builds were run separately below).

New-profile + paper/artifact consistency + manifest + CLI-reference suite:

```bash
TMPDIR=<writable-tmp> python3 -m pytest -q \
  tests/test_crypto_profile_v2.py tests/test_paper_artifact_consistency.py \
  tests/test_build_manifest.py tests/test_manifest_native_blob.py \
  tests/test_readme_matches_cli.py --tb=short -p no:cacheprovider
```

Result: **124 passed**. `scripts/verify/preflight.py --quick` reported all
gates pass (collection, ruff, undefined globals, core facade currency, CLI
drift, workflow YAML, cargo runtime/relay). `paper/artifact/reproduce.py`
reported PASS over the 54-file bundle with updated `SHA256SUMS`.

## 3. Actual integration builds and execution

### v2 example build

```bash
python3 scripts/build_crypto_v2_example.py \
  --out-dir <out-dir> \
  --summary docs/evidence/crypto_profile_v2/example_build.json
```

Result (recorded in `docs/evidence/crypto_profile_v2/example_build.json`):

- Build return code 0, build wall time **23.504 s** (single recorded run).
- Artifact: `crypto_v2_demo_protected.py`, **1,254,964 bytes**, SHA-256
  `59c36fcc2430e53c9f451d2c420fc099a2c62f52b073501584192afed73e91f1`.
- Manifest SHA-256
  `9ca83c2a2fb86b7022267c480d51a4dea70b67b454c66cd793fc7f1a25b8b294`;
  build id `ac4ffb6d9b79fdbd`; metadata MAC
  `b8747249bf87440b751a87632c3e1614fff21f683c70ff52c8b0194cc9438a37`.
- Checks all true: artifact contains NXAE/profile id; manifest profile
  `nx-crypto-v2`/format `NXAE2`/KDF `hkdf-sha256`/AEAD `chacha20-poly1305`;
  metadata MAC present; fallback disabled sentinel present.
- Execution: return code 0, stdout `CRYPTO_V2_DEMO_OK`.
- Environment: Linux x86-64, CPython 3.13.5, Cython 3.3.2, gcc 14.2.0.
- Note: fresh random nonce means repeated builds are not byte-identical.

### Historical v1 default-profile control build

Historical compatibility was checked by exercising the internal legacy
generator path/tests; the new default build path uses `--package native-only`
without any extra flag (the prior example build command was updated to remove
the deleted flag). A separate default legacy control artifact was built with
the prior code before the flag removal and executed rc=0; its recorded hash is
kept as historical compatibility evidence.

- Artifact: `crypto_v2_demo_protected.py`, **1,218,609 bytes**, SHA-256
  `629fdda07071ac9722d6d839a568398f9be6bb37ccf7d29debca7afc47c537cc`.
- Manifest `crypto.profile == "nx-g2-nxs1-v1"`, envelope `NXS1`; loader
  contains `NXS1` and no `NXAE`.
- Execution return code 0, stdout `CRYPTO_V2_DEMO_OK`.
- Confirms default historical profile behavior remains available and
  functional after v2 integration.

### Tamper observation on real v2 artifact

Byte-editing the shipped v2 artifact source (ciphertext/header edit without
re-stamping) was rejected by the existing outer Merkle/self-check integrity
gate with return code 137 and no payload output. That gate is separate from
NXS1/AEAD; direct AEAD header/tag/ciphertext/context tampering is verified in
the unit/integration matrix above (where the envelope is handed to the v2
opener and fails with `ValueError("ChaCha20-Poly1305 authentication failed")`
or parse/context errors before plaintext release).

## 4. Build-path evidence that v2 is active

- Build log printed `Crypto profile: nx-crypto-v2 (HKDF-SHA256 +
  ChaCha20-Poly1305 AEAD; no legacy fallback)` and Phase 3 verification table
  `PASS/VALID/MATCH` for Debug and Silent variants.
- Generated source contains `_NX_CRYPTO_PROFILE = "nx-crypto-v2"`,
  `_NX_CRYPTO_CONTEXTS`, NXAE2 envelope bytes, `_nx_v2_open_native` at the
  native decode site, and `FALLBACK_BLOB = "DISABLED"`.
- Manifest `crypto.profile == "nx-crypto-v2"` and per-platform envelope
  metadata (nonce hex, ciphertext bytes, envelope hash) recorded.
- The built artifact executed and printed its expected output.
- The v2 loader source contains a fail-closed `_xor_decrypt` stub and no
  legacy NXS1 magic/decoder code in the native path.

## 5. What these tests do NOT establish

- No independent cryptographic review; all tests are first-party.
- No AI-attacker resistance benchmark for v2 (historical G2 measured NXS1).
- No exhaustive fuzzing of the pure-Python parser with arbitrary random
  bytes beyond the bounded negative matrix; no formal proof of
  ChaCha20/Poly1305/HKDF implementations.
- No claim of constant-time execution or guaranteed memory zeroisation; see
  `docs/CRYPTO_V2_MEMORY_FORENSICS.md` and threat model.
- No full-matrix/provider rerun; no third-party reproduction.

## 9. External-audit remediation measurements (2026-12-22)

- **Performance protocol:** `scripts/benchmark/bench_crypto_profile_v2.py
  --repeats 30` now runs one unrecorded warm-up per cell, records median,
  nearest-rank p95/p99 (descriptive at small n), sample standard deviation,
  two-sided 95% Student's t CI half-width (`ci95_method=student_t_two_sided_95_mean`,
  normal approximation retained only for comparison), repeat counts and
  environment identity. Results are in
  `docs/evidence/crypto_profile_v2/performance.json` and
  `docs/CRYPTO_V2_PERF_REPORT.md` (e.g. 64 KiB pure open median 77.5 ms,
  p95 83.7 ms, stdev 2.2 ms, mean 95% t-CI half-width 0.82 ms, bootstrap
  median interval 77.1--78.5 ms over 30 repeats; 1 MiB median 1.23 s over 15
  repeats; HKDF median 13.4 us over 600 samples; 128/128 unique nonces across
  8 workers). `ci95_mean_halfwidth_s` is a CI for the mean (`ci95_estimand`
  = mean), not the median; median bootstrap intervals are separate; t lookup
  is exact-table for df<=30 and Cornish-Fisher approximation for df>30. Three independent process sessions
  (`--repeats 10`) are recorded in `performance_sessions.json` (median-of-
  session-medians 80.3 ms at 64 KiB and 1.274 s at 1 MiB); three sessions is
  still a small single-host sample, not independent-session statistical
  validation.
- **Multiprocess/fork nonce tests:** `tests/test_crypto_profile_v2.py` now has
  62 tests after the AI-review remediation additions (56 at the baseline snapshot), including 8 independent subprocesses x 4 seals (32 unique nonces)
  and 8 forked children (8 unique nonces). The seed-use ledger is file-locked
  and refuses same-artifact/same-seed rebuild unless `NIXON_REPRODUCIBLE=1`;
  `tests/test_crypto_v2_section_boundary.py` adds 22 section-boundary tests:
  six direct negative cases plus sixteen integration-level emitted-loader tests
  (valid execution, omission, duplication, reordering, same-key substitution,
  cross-build transplantation, missing-nonce/v2 downgrade, production
  self-check control/mutation, and re-stamped production-integrity-valid
  section-authentication cases).
- **Memory lifecycle sweep:** 15 captures of the same v2 native-only artifact
  (0.10--0.60 s in 0.05 s steps, two repeats at 0.35 s and 0.45 s, two
  marker-triggered captures) found raw root PRK at 0.10--0.50 s, purpose key
  at 0.15--0.50 s, no exact raw combined-key hits, and no exact root/purpose
  key hits at 0.55/0.60 s or post-marker in that single-host run. A
  positive-controlled context-aware rescan
  (`scripts/analyze_crypto_v2_memory_context.py`; 25 regression/evidence
  consistency tests in `tests/test_memory_context_scanner.py`) examined
  1,651,920,896 bytes and
  found zero partial-only overlapping raw 8-byte fragments, zero canonical
  hex16/base64-12 overlapping encoded fragments or independent padded
  base64/base64url raw-fragment encodings, and zero scanned transformed
  key-material copies (reversed raw/hex/base64/base64url, spaced/colon hex,
  and UTF-16/UTF-32 LE/BE hex/base64 forms); overlapping raw fragments were
  exactly the windows contained in pre-wipe full copies. A three-point
  pin+shard production-provisioned schema-v2 scan found the same bounded
  key-material pattern over 331,374,592 bytes and additionally measured
  provisioning-input residue: one exact raw release-pin copy per capture
  including post-marker, 23 canonical lowercase pin hex-text copies and 20
  canonical lowercase shard hex-text copies across the three captures, all
  encoded fragments exactly contained in those full hex copies, zero exact
  raw seal-shard copies, and zero partial-only raw/encoded input fragments.
  A separate signed/licence/local-chain/pin+seal+table fuller-production scan
  (local py-evm/eth-tester over loopback JSON-RPC; no TOTP or public-chain
  RPC) scanned 345,591,808 bytes across three captures. Correct provisioning
  succeeded in 10/10 startup/run samples and missing/incorrect-pin and
  missing-licence controls failed closed. It found the same bounded
  key-material pattern (four pre-marker exact root/purpose copies; none
  post-marker) while licence material, token and pin residue persisted
  post-marker: three exact licence-material input copies per capture, one
  exact serialized licence-token copy per capture, one exact raw pin copy per
  capture, and canonical lowercase pin/seal/table hex text in every capture,
  with zero partial-only raw/encoded input fragments. Detail
  serialization was capped and truncated redundant overlapping-fragment
  records in that scan; aggregate/per-label counts are complete. A controlled
  CPython allocator-liveness probe
  (`tests/test_cpython_allocator_residue.py`) scanned 491,356,160 bytes over
  24 captures: negative controls zero, live controls positive, freed immutable
  `bytes` exact residue in 6/6 minimal/GC captures with zero-refcount/type/
  length shape, intentional same-size reuse zero in 3/3, and wiped
  `bytearray` arms zero in 6/6. Full counts and caveats are in
  `docs/evidence/crypto_profile_v2/memory_capture_summary.json`,
  `docs/evidence/crypto_profile_v2/memory_capture_context_scan.json`,
  `docs/evidence/crypto_profile_v2/memory_capture_production_context_scan.json`,
  `docs/evidence/crypto_profile_v2/full_production_spot_check.json`,
  `docs/evidence/crypto_profile_v2/memory_capture_full_production_context_scan.json`,
  `docs/evidence/crypto_profile_v2/cpython_allocator_residue.json`,
  and `docs/CRYPTO_V2_MEMORY_FORENSICS.md`; this is an observed exposure
  window, not a zeroisation guarantee or artifact-hit liveness
  classification. Scan targets are raw combined/root/purpose keys plus
  non-empty supplied provisioning inputs; pin/seal residue was measured in
  the pin+shard scan; licence/table-shard residue and exact serialized
  licence-token copies were measured in the fuller-production scan. The schema-v3
  re-scan additionally measured parsed licence-token representations (payload
  canonical/compact JSON, signature hex/raw, key-material text/raw) and
  intermediate-PRK schedule stages; a TOTP-enabled scan
  (`memory_capture_full_production_totp_context_scan.json`; 617,213,952 bytes
  across seven lifecycle captures) measured TOTP-seed raw and base32 enrolment
  representations with zero hits in every capture, zero intermediate-PRK hits,
  and the same pre-marker-only key-material pattern, and the fullest
  configuration including the artifact-local TOTP gate was replicated on three
  cloud hosts (`MULTIHOST_PRODUCTION_MEASUREMENT.md`). Supplementary
  extended-representation, base32, and HMAC-pad scans of the TOTP-enabled
  captures found zero hits in every scanned class (compressed
  zlib/gzip/raw-deflate, mixed-case hex, base32/base32hex full copies;
  UTF-16LE/BE overlapping hex and hex-of-raw key-material fragments; HMAC
  ipad/opad pad forms). A key-schedule-state scan
  (`tests/test_memory_keystream_state_scanner.py`, 12 tests) covers the
  derived-material scanner used for the keystream/Poly1305/state-block/
  HOTP and provisioning-input extended-fragment sweep, including the
  ciphertext-coincidence filter: 80 of the envelope's 4,836 ciphertext
  blocks are byte-identical to keystream where plaintext is zero, so
  coincident needles are excluded and a surviving hit can only be
  genuine residue. The corrected scan found one Poly1305 one-time-key
  copy per pre capture (remediated via a wiped caller-owned keystream
  buffer; a re-captured verification scan found zero hits in every
  derived-material class). Representations beyond the scanned forms (nested
  encodings, compression codecs beyond zlib/gzip/raw-deflate, arbitrary
  wrapping, hash-internal compression state) remain unmeasured.
- **VM snapshot/migration evidence consistency:** four tests in
  `tests/test_vm_snapshot_nonce_extended.py`, four in
  `tests/test_vm_live_migration_evidence.py`, and four in
  `tests/test_vm_xhost_migration_evidence.py` validate the machine-readable
  summaries, per-trial timing/hash shape, artifact-hash record counts, and
  mandatory safety caveats for the bounded same-host QEMU/TCG evidence and
  the cross-host KVM migration experiment. They
  cover the reported 5/5 unmitigated memory-state restore reuse trials, 4/4
  vmgenid migration-file controls, 9/9 normal live-migration no-overlap
  trials, 3/3 versus 0/3 deliberate-fork fixed/fresh-GUID contrasts, and the
  cross-host single-variable comparison (five consecutive identical
  cross-host nonce pairs without vmgenid versus zero overlap with fresh-auto
  GUIDs under identical emission geometry).
  These tests validate evidence consistency only; they do not rerun VMs and
  do not supply heterogeneous-hardware, other-hypervisor, or human reproduction
  evidence.

- **Validator reconciliation:** `paper/artifact/validator_revalidation_summary.json`
  now records the 15 corrected-validator passes as 13 primary-aggregate
  passes plus 2 separately reported source-assisted stage-3 wave passes, with
  no classification/headline change; the manuscript adds Table
  `tab:revalidation`.


## 10. AI-assisted cryptographic review remediation (2026-12-22)

**Scope:** an independent-context AI subagent reviewed frozen baseline
`9a940916`; this is AI-assisted evidence, not an independent human review.
Report: `docs/evidence/ai_assurance/crypto_review_ai.md`. No Critical/High
defect was confirmed in the NXAE2 core; the filed findings and their
regression coverage are:

| Finding | Regression coverage |
|---|---|
| F-1 seeded section nonce/pack-id reuse | `tests/test_seed_reuse_finding.py` (same key+seed+payload reproducible; changed payload/key changes nonces and pack identity; cross-payload splice refused); worked vector in `tests/test_crypto_test_vectors.py` |
| F-2 emitted loaders accepted spliceable v2/v1 | `tests/test_section_split.py::test_emitted_loaders_refuse_spliceable_v2_by_default_and_honor_opt_in`; `tests/test_crypto_v2_section_boundary.py`; `tests/test_section_substitution_finding.py` |
| F-3 unsigned crypto manifest accepted | `tests/test_crypto_profile_v2.py::test_unsigned_crypto_manifest_is_not_accepted_as_verified` |
| F-4 Poly1305 partial block | `tests/test_crypto_profile_v2.py::test_poly1305_rfc8439_known_answer_partial_block`; finding withdrawn: RFC 7539 §2.5.2 vector matches the original encoding |
| F-5 key lifecycle | `tests/test_crypto_profile_v2.py::test_v2_loader_wipes_root_before_dlopen_and_purpose_key_in_finally` |
| F-6 v2 rollback lineage root | `tests/test_crypto_profile_v2.py::test_v2_rollback_lineage_root_uses_customer_salt`; `tests/test_rollback.py` |
| F-7 explicit nonce without test-only flag | `tests/test_crypto_profile_v2.py::test_explicit_nonce_requires_test_only_flag` |
| F-8 purpose token validation | `tests/test_crypto_profile_v2.py::test_purpose_key_rejects_delimiters_and_spaces` |
| F-9 seeded artifact-core nonce reuse | `tests/test_crypto_profile_v2.py::test_f9_core_nonce_changes_with_plaintext_under_same_seed`; `tests/test_x7_unified_aead.py`; `tests/test_build_seed_policy.py` |

Local verification on the remediated tree: focused 7-file suite **170 passed**;
27-file crypto/section/manifest/paper suite **449 passed**; latest 34-file
suite adding memory-context-scanner, allocator-residue and VM evidence
consistency tests **530 passed**;
`preflight.py --quick` all gates; `reproduce.py` PASS (54 files);
`scoring_verifier.py` PASS; hidden-vector demo PASS. Independent human
cryptographic review remains outstanding.
