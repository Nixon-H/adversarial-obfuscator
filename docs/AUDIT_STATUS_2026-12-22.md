# Local Audit Status — 2026-12-22

**Scope:** local repository/paper/evidence audit at the audit revision following commit `77669320` (subsequent
local-audit fixes committed to both `master` and `crypto-profile-v2`). This is a first-party audit; it is **not** independent
cryptographic review, independent reproduction, or third-party adjudication.

**Post-baseline addendum:** the provenance table and early verification rows
below record the original audit-start snapshot. The memory-context and VM
snapshot/migration bullets in this file are later `ai-publishability` branch
updates at frozen baseline `9a94091688616cdcf9b2198febc31a20c2d82e33`; the
latest verification/PDF values are in §4. They remain AI-assisted/first-party
evidence, not independent human validation.

## 1. Provenance and artifact integrity

| Check | Result |
|---|---|
| Git working tree | Clean at audit start; branch `crypto-profile-v2`, `master` fast-forwarded and pushed |
| Remote refs | `origin/master` = `origin/crypto-profile-v2` = `77669320` |
| Paper PDF | 56 pages, SHA-256 `6f319b0283f3cb14f5c367a95972c6fd0c32e7e8d1a152800cd185616cb6acea` |
| `paper/main.tex` | SHA-256 `3a5b64cb890b8edf784df9b34425805564c59d6534f523c6eb23b5b6d6c5ac6d` |
| LaTeX build | 0 overfull boxes, 0 undefined references/citations, 51 bibliography entries, 14 tables, 4 figures, 199-word abstract |
| Paper bundle | 54 files; `reproduce.py` PASS; `scoring_verifier.py` PASS; `hidden_vector_evaluator.py --demo` PASS (Bubblewrap active) |
| Claim-to-evidence matrix | 14 claims; all evidence paths exist; artifact hashes present |
| Bibliography | 51 BibTeX keys = 51 cited keys; no missing/uncited keys; structural checks pass |
| Desktop bundle | Synced; PDF matches worktree; `SHA256SUMS` OK; zip rebuilt |

## 2. Fixed items (verified locally)

- Campaign G2 provenance, F-1/F-1b evidence separation, validity/scorable
  denominator and remediation scoping are documented and pinned by tests.
- P2 generation scoping table, TOTP non-independence, F-1 public-key/signature
  terminology, NXAE2 AAD/parser inventory, validator 13/15 reconciliation,
  build-seed threat analysis, source-emitter/packed-loader scope.
- v2 benchmark statistics: `ci95_mean_halfwidth_s` with
  `ci95_estimand=mean`, Student's t critical values (exact table df<=30,
  Cornish-Fisher approximation df>30), separate percentile-bootstrap 95%
  median intervals, descriptive p95/p99 caveats, within-process correlation
  note; independently recomputed 21/21 benchmark records from stored samples.
- Nonce/seed operational guards: independent-process (8x4) and forked-child
  (8) nonce tests; seed-use ledger file-locked and rejects same-artifact /
  same-seed rebuild unless `NIXON_REPRODUCIBLE=1`; bounded q(q-1)/2^97 claims.
- Section-layer boundary: separate security analysis and matrix; 22 tests
  including six direct negative cases and sixteen emitted-loader integration
  tests (valid control, omission, duplication, reordering, same-key
  substitution, cross-build transplantation, missing-nonce/v2-downgrade,
  production self-check control/mutation, and re-stamped production-integrity-
  valid section-authentication cases with runtime path marker), with exact
  expected failure classes (137 silent structural kill ladder; 6 + auth
  diagnostic for v2 downgrade).
- Manuscript structure: detailed authenticated-envelope material moved to
  Appendix `app:v2`; main Discussion has only a short scope-setting paragraph
  stating it was not part of G2 and lacks independent review.
- Memory/performance/review pending records:
  `docs/EXTERNAL_SECURITY_REVIEW.md`, `docs/INDEPENDENT_REPRODUCTION.md`,
  `docs/CRYPTO_V2_PRODUCTION_BENCHMARK.md`,
  `docs/evidence/external_validation/`; no independent claim fabricated.
- Memory context scan: `scripts/analyze_crypto_v2_memory_context.py` and
  `tests/test_memory_context_scanner.py` implement positive-controlled
  overlapping raw/encoded-fragment, transformed-copy and allocation-context
  scanning. Across the existing unbound and pin+shard spot-check captures it
  found no partial-only overlapping raw fragments or scoped encoded fragments
  and no scanned transformed secret copies; exact secret copies remained
  confined to the observed pre-wipe windows. A controlled CPython
  allocator experiment
  (`tests/test_cpython_allocator_residue.py`) found exact synthetic-key
  residue after immutable `bytes` objects were freed in 6/6 minimal/GC
  controls, eliminated by one intentional reuse workload, with zero hits in
  wiped-`bytearray` controls. This is bounded pattern/lifecycle evidence, not
  artifact-hit classification or multi-host replication.
- Minor path cleanup: `paper/artifact/make_build_seed_audit.py` no longer
  contains the operator-local `absmax-tmp` default path.

## 3. Still open / not performed (not claimed)

1. Independent **human** cryptographic review of HKDF composition,
   ChaCha20/Poly1305 runtime, parser, side channels, key lifecycle, manifest
   MAC and section layer. An AI-assisted independent-context source review
   was completed and its actionable findings remediated, but no human
   sign-off exists.
2. Independent reproduction and independent lane/validity adjudication
   (pending template exists; no external results).
3. Full `nx-crypto-v2` AI-attacker matrix; second model/provider lane;
   matched unprotected control; complete post-remediation rerun.
4. Production-provisioned multi-host performance and memory-lifecycle
   experiments, plus TOTP-enabled/public-chain/complete production lifecycle
   configurations; remaining unexamined encoded/partial or nested/compressed
   memory representations, non-exact/parsed licence-token representations and
   key-schedule state. The overlapping raw/encoded-fragment, scanned
   transformed-copy, pin/seal provisioning-input,
   signed/licence/local-chain/pin+seal+table provisioning-input (including
   exact serialized licence-token copies) and bounded allocator-liveness
   controls are complete
   only for the existing single-host/local captures.
5. Cross-host/heterogeneous migration nonce and seed reuse testing;
   shared-filesystem locking semantics beyond tested local workloads. Bounded
   same-host QEMU/TCG memory-state restore reuse has now been observed without
   VM generation ID, with vmgenid-enabled controls negative. Same-host
   loopback live-network migration/fork controls repeated randomness without
   vmgenid or with a fixed same GUID but not with fresh auto destination
   GUIDs; cross-host coverage remains open.
6. Complete claim-level source verification against full texts for
   metadata/abstract-only references; venue-specific formatting/template and
   submission actions.

## 4. Verification commands run

- Focused suite at the baseline snapshot: 164 passed (v2 56, section boundary 15, seed policy 16,
  paper/artifact consistency 41, manifest/CLI remainder).
- Current AI-review tree: **170 passed** (same 7-file focused suite; v2 is
  now 62 tests), **449 passed** (27-file crypto/section/manifest/paper suite),
  **493 passed** (that suite plus the build-id, failure-mode and hybrid-loader
  fixes), and **530 passed** in the latest 34-file suite adding
  memory-context-scanner, allocator-residue and VM evidence consistency tests.
- Targeted partition runs: `crypto-container` (185 files) **1497 passed, 1
  skipped**, rc=0; `licensing-updates` (65 files) **499 passed**, rc=0. The
  495-file `build-native-loader` partition was not completed in full: an
  isolated run hit the 1800 s partition bound (rc=124, timed out, not green).
  Partial isolated runs fixed three pre-existing harness/assertion failures
  (`test_build_id`, `test_failure_modes`, `test_hybrid_loader`), and the
  extended 30-file focused suite passes.
- Historical/section/research suite (earlier run at this revision family):
  141 passed, 1 skipped (verified historical count; not rerun after doc-only edits).
- `scripts/verify/preflight.py --quick`: all gates pass.
- `paper/artifact/reproduce.py`: PASS (54 files); `scoring_verifier.py`: PASS;
  `hidden_vector_evaluator.py --demo`: PASS.
- Latest rebuilt PDF: 58 pages, 0 overfull boxes, 0 undefined
  references/citations, SHA-256
  `77a584b4eeb3aa053d8a368c960e5b0585af7ebe40f9210b4cfdce95501c3a69`;
  `main.tex` SHA-256
  `8dec196e1efb93f98e0fc090d21e1311bcd3be2e6ae09daa9c2b6fa56c30dc17`.

## 5. Audit limitations

This audit inspected local source/evidence and ran first-party checks; it did
not commission external reviewers, execute new AI attack lanes, rebuild from
an external clean room, or verify every cited claim against full publisher
texts. Those remain external/publication work.
