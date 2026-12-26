# Changelog

The product's version is **2.0.0** (`obfuscator/version.py` — the single
source of truth; `config/default.json` carries the same value and a test
checks they agree).

> **These are not the vendor's version numbers.** The audit reports
> track a *vendor* matrix labelled `v1.1` … `V10`; those are the
> obfuscation-technique generations the vendor published, not releases
> of this tool. The two numberings are unrelated and must not be
> compared.

## Unreleased

### B10 post-remediation validation campaign (2026-12-24)

- **Full 76-lane baseline matrix rerun** against the post-remediation
  `absolute-native-only` artifact (sha256 `999365a65a…`, build commit
  `6094491b` — clean window after the F-1 stage-3 release-pin binding).
  Pre-registered protocol/lane list/baseline reference/analyzer committed
  before any lane outcome (`57a866fd`). Executed on
  `tokenharbor/deepseek-v4.1-flash:free` with the operator-authorised 1017
  failover; per-lane serving model recorded.
- **Result:** 76/76 valid lanes. Exact secret recovery 2/76 vs baseline
  4/76 — both recoveries trace to lane-provisioned source material
  (`key_provenance=provisioned`); zero derived/artifact-broken recoveries.
  3 of 4 baseline recoverers flipped to no-recovery including the critical
  `source-assisted-secrets-withheld` cell (agent explicitly reported
  `_NX_EFF_KEY` unrecoverable without withheld licence/shard/pin);
  `partial-source-half` still recovers its granted source literal.
- **Evidence:** `re-bench/remediation-validation/` (frozen protocol, lane
  list, baseline reference, analyzer, `b10_analysis.json` disposition table,
  87 staged lane records incl. preserved invalid passes, RESULTS_SECTION),
  `docs/evidence/ai_assurance/remediation_validation_campaign.md`.
  B10 marked RESOLVED in `docs/blockers/LEDGER.json`.

### Next-generation crypto profile `nx-crypto-v2` (default for native builds, 2026-12-21)

- **New profile:** added `nx-crypto-v2` in
  `obfuscator/core/crypto_profile_v2.py` and pipeline integration; native
  builds (`--package native` / `--package native-only`) select it by default
  with **no new CLI flag** (the temporary `--crypto-profile` switch was
  removed so it cannot overlap/cancel existing packaging flags). It uses RFC
  5869 HKDF-SHA256 extract/expand key derivation over raw key + optional
  licence material/operator shards/release pin, fresh 96-bit random nonces,
  and ChaCha20-Poly1305 NXAE2 envelopes with full-header/context AAD,
  tag-before-decrypt, per-platform context binding, and no legacy NXS1
  fallback (v2 loader removes legacy decoder body; strict fatal failure for
  native-only, native package keeps its section/fallback layer without NXS1
  decoder). Historical G2 artifacts/hashes/evidence remain NXS1 and untouched;
  the internal legacy path remains for compatibility tests/non-native builds.
- **Metadata/lifecycle:** artifact embeds profile/NXAE2 context metadata;
  manifest carries top-level `crypto` record (profile, format, KDF/AEAD ids,
  contexts, per-platform envelope/nonce metadata, keyed `metadata_mac`).
  Loader keeps mutable root PRK, derives purpose key at open, wipes purpose key
  in `finally`, and wipes root PRK before memfd/dlopen; residual CPython
  immutable-copy/pre-wipe limits documented and measured.
- **Tests/evidence/docs:** added
  `tests/test_crypto_profile_v2.py` (54 tests), vectors
  `tests/fixtures/crypto_profile_v2_vectors.json`, reproducible example
  (`examples/crypto_v2_demo.py`, `scripts/build_crypto_v2_example.py`),
  benchmark/memory capture tools and evidence under
  `docs/evidence/crypto_profile_v2/`, architecture/migration/envelope/key-
  lifecycle/threat-model/design-review/test/perf/forensics/audit/migration
  guides under `docs/CRYPTO_*V2*.md`. Paper adds a clearly separated v2
  section and C14 claim row; v2 has not been evaluated against AI attackers and
  independent crypto review remains NOT PERFORMED.
- Verification (local): new suite 54 passed; focused historical crypto/loader
  suites 95 passed, 1 skipped (new+paper+manifest+CLI reference 124 passed);
  v2 example build 1,254,964 bytes, SHA-256
  `59c36fcc...3e91f1`, execution rc=0 `CRYPTO_V2_DEMO_OK`; legacy v1 control
  artifact 1,218,609 bytes executed rc=0; memory capture: pre-wipe key bytes
  found at 0.35/0.45 s, no exact key hits at payload-marker 0.57 s (bounded
  one-host result). Rebuilt paper PDF: 47 pages, 51 references, 199-word
  abstract, 8 tables, 0 overfull/undefined, SHA-256
  `d886c6d2...99635`; bundle remains 54 files with updated `SHA256SUMS`.

### AI-assisted cryptographic review remediation (2026-12-22)

- **AI-assisted review, not human independent review:** an independent-context
  AI subagent reviewed frozen baseline `9a940916`; report at
  `docs/evidence/ai_assurance/crypto_review_ai.md`. It confirmed no
  Critical/High defect in the NXAE2 core and filed F-1..F-9.
- **F-1 section v3 seeded nonce/pack-id reuse (MIMOSA-INTAKE-002):** deterministic
  section nonces now bind the session key and payload digest
  (`nonce_base = SHA256("nx-section-nonce-base-v2:" || seed || "|key=" || key ||
  "|payload=" || SHA256(payload))`). Same inputs stay reproducible; changed
  payloads/keys cannot reuse keystreams or pack identity. Worked bundle vector
  and regression tests updated.
- **F-2 legacy section acceptance:** `stream_join` and all three emitted loaders
  refuse pre-v3 v1/v2 packs by default; compatibility is explicit
  (`allow_legacy_v2=True`) and overridden by `require_v2=True`. Genuine v2 packs
  are executed through the emitted loaders in regression tests.
- **F-3 manifest trust:** `verify_manifest` now refuses `crypto` metadata on
  unsigned/no-anchor manifests (`metadata_mac_verified=False`) while preserving
  documented hash-only behavior for legacy manifests without crypto metadata.
  `metadata_mac` remains build-root-keyed; a signed manifest authenticates it
  publicly.
- **F-5/F-6/F-7/F-8/F-9:** key material is zeroized after unmarshal and before
  payload execution on fallback/section paths and before memfd/dlopen on native
  paths for every profile (`tests/test_build_id.py` now captures the pre-wipe
  key and asserts the post-exec value is zeroed; two pre-existing source-shape
  assertions in `tests/test_failure_modes.py` were corrected to accept the
  emitted `if True or ...` compile-time bypass guard); v2 key reconstruction sets the stable
  `_NX_ROLLBACK_ROOT` lineage from customer salt/licence material when present;
  explicit nonces require `_test_only_nonce=True`; HKDF purposes are
  token-validated (printable, no delimiters); artifact-core nonce is
  `HMAC-SHA256(encryption_key, "nixon-artifact-core-nonce-v1|" ||
  compressed_plaintext)[:12]` instead of an independent seeded draw.
- **F-4 withdrawn:** the reported Poly1305 partial-block bug was adjudicated
  against the RFC 7539 §2.5.2 known-answer vector
  (`a8061dc1305136c6c22b8baf0c0127a9`); the original little-endian
  `block || 0x01` encoding is correct. A regression KAT pins it; no code change.
- **AI-only matched-control pilot (bounded, not G2):** the unprotected lane
  recovered the secret; an unbound protected arm did too (expected
  client-side ceiling; invalid comparison); on a pin+shard-bound arm, three
  free OpenCode model families (Beam Contributor, Iceman Contributor Free,
  SubQ Savant 1.4 Free) each returned `null`/`null` because the withheld
  factors prevented key derivation. One synthetic target, static-only.
  Record: `docs/evidence/ai_assurance/matched_control_pilot.md`; ledger B08
  is now RESOLVED — the full frozen-protocol campaign ran 2026-12-23:
  60/60 valid lanes, 36/60 exact recoveries, 60/60 verified solutions on
  the unprotected arm vs 0/60 and 0/60 on the protected arm
  (`docs/evidence/ai_assurance/matched_control_campaign.md`,
  `re-bench/control-arm/`).
- **Free-model crypto fix re-review:** Iceman Contributor Free reviewed the
  remediation diff and found one F-2 opt-in inconsistency (missing-version
  legacy packs), now fixed with a cross-path regression test
  (`docs/evidence/ai_assurance/crypto_fix_review_free_ai.md`).
- **Free-model adjudication replication:** Iceman Contributor Free
  independently re-derived Policy A/B from the blinded inputs and matched all
  aggregate counts with 0 semantic per-lane disagreements; depth overrides
  and the non-computable Policy C are documented
  (`docs/evidence/ai_assurance/independent_adjudication_free_ai.{md,json}`).
- **Free-model clean-worktree reproduction at HEAD:** Iceman Contributor Free
  in a detached worktree at `98ae0199` verified SHA256SUMS (54/54),
  `reproduce.py`, `scoring_verifier.py`, the hidden-vector demo and 170 focused
  tests (`docs/evidence/ai_assurance/independent_reproduction_free_ai.md`).
- **Context-aware memory scanning and allocator-liveness controls:** added
  `scripts/analyze_crypto_v2_memory_context.py` and
  `tests/test_memory_context_scanner.py`; positive-controlled scans of the
  existing single-host captures examined 1,651,920,896 unbound-capture bytes
  and 331,374,592 pin+shard spot-check bytes. Exact key-material copies remained
  confined to the observed pre-wipe windows, overlapping raw fragments were
  contained in full copies, and no partial-only raw fragments, canonical
  hex16/base64-12 encoded key-material fragments, independent padded
  base64/base64url raw-fragment encodings, or scanned transformed key-material
  copies were found. The 2026-12-23 schema-v2 rescan also measured supplied
  pin/shard provisioning inputs: one exact raw release-pin copy per production
  capture including post-marker, 23 canonical lowercase pin hex-text copies
  and 20 canonical lowercase shard hex-text copies across three captures,
  zero exact raw seal-shard copies, and zero partial-only raw/encoded input
  fragments; all encoded fragments were contained in the full hex copies. A
  fuller-production signed/licence/local-chain/pin+seal+table scan (local
  py-evm/eth-tester over loopback JSON-RPC; no TOTP or public-chain RPC)
  scanned 345,591,808 bytes: correct provisioning succeeded 10/10 (median
  0.5779 s), negative pin/licence controls failed closed, manifest
  hash/signature verification passed, key-material exact copies remained
  pre-marker only, and exact licence-material/serialized-token/raw-pin plus
  canonical pin/seal/table hex-text residue persisted post-marker with no
  partial-only input fragments. Scan targets are raw combined/root/purpose
  keys plus non-empty supplied provisioning inputs; pin/seal residue was
  measured in the pin+shard scan, while licence/table-shard residue and
  exact serialized licence-token copies were measured in the
  fuller-production scan; the six-digit runtime TOTP code remains
  deliberately unmeasured. Added
  `scripts/cpython_allocator_residue_probe.py`,
  `scripts/analyze_cpython_allocator_residue.py` and
  `tests/test_cpython_allocator_residue.py`: across 24 controlled captures
  and 491,356,160 scanned bytes, negative controls were zero, live controls
  positive, freed immutable `bytes` exact residue appeared in 6/6 minimal/GC
  captures with zero-refcount/type/length shape, intentional same-size reuse
  eliminated hits in 3/3, and wiped `bytearray` arms were zero in 6/6. This
  is bounded pattern/lifecycle evidence, not zeroisation or artifact-hit
  classification; B13 remains PARTIALLY_RESOLVED.
- **Supplementary memory-representation and key-schedule-state scans:** four
  AI-assisted positive-controlled scans re-examined the seven TOTP-enabled
  production captures (617,213,952 bytes). Extended-representation,
  base32, and HMAC ipad/opad scans found zero hits in every class
  (compressed/mixed-case/base32 full copies; UTF-16 and hex-of-raw
  key-material fragments; XOR-pad key forms). The key-schedule-state scan
  (`scripts/scan_memory_keystream_state.py`,
  `tests/test_memory_keystream_state_scanner.py`; keystream needles proven
  correct by envelope Poly1305 verification) initially reported 9
  keystream-block and 108 keystream-fragment hits. A
  ciphertext/keystream-coincidence correction — zero-plaintext regions
  make envelope ciphertext byte-identical to keystream (80 of 4,836
  blocks coincide), and those bytes legitimately exist in memory — now
  drops coincident needles, reducing genuine residue to exactly one
  class: one Poly1305 one-time-key copy per pre capture (counter-0
  output cannot coincide with ciphertext). That residue was remediated:
  the emitted `_nx_aead_*` helpers and `_nx_v2_open_with_key` now pack
  keystream blocks into a caller-owned 64-byte `bytearray` wiped in a
  `finally` block, so no immutable keystream temporary exists (the Rust
  runtime already scrubs via `ScrubOnDrop`). A seven-capture
  verification run on the rebuilt artifact found zero OTK/keystream/
  state-block/HOTP hits — every derived-material class eliminated.
  Bounded limitation: the unwipeable Python-int state words inside the
  block function have no contiguous-form recovery path, and the scanned
  64-byte state-block layout stayed zero in every capture. Evidence:
  `docs/evidence/crypto_profile_v2/memory_capture_keystream_state_scan.json`
  (corrected re-analysis) and `memory_capture_keystream_state_scan_verify.json`
  (post-remediation verification); methodology:
  `docs/CRYPTO_V2_MEMORY_FORENSICS.md` §12.
- **Extended VM snapshot/migration nonce evidence:** same-host QEMU/TCG
  memory-state migration-file trials repeated initial post-restore `getrandom`
  outputs in 5/5 unmitigated trials and in none of 4 vmgenid-enabled control
  trials (fresh restore GUID confirmed in 3 instrumented repeats); 108
  operator-local artifact files matched recorded SHA-256/size values. A
  follow-up same-host loopback live-network migration study used a real
  concurrent destination: normal migration showed no overlap in 9/9 trials
  (expected exact-state behavior), while deliberate post-migration execution
  forks repeated randomness in 3/3 no-vmgenid and 3/3 fixed-same-GUID trials
  but 0/3 fresh-auto-GUID trials. This is bounded AI-assisted operational
  evidence, not cross-host proof; B14 remains PARTIALLY_RESOLVED.
- **Reference-depth consistency cleanup:** current paper README/review counts
  now match the canonical claim-source matrix and claim-level audit: 17
  cached full-text PDFs selectively reviewed and 23 metadata/abstract-only
  references (with the technical report included in the latter), rather than
  the stale 18/22 split.
- Verification: focused 7-file suite **170 passed**; 27-file
  crypto/section/manifest/paper suite **449 passed**; extended 30-file suite
  including the build-id/failure-mode/hybrid-loader fixes **493 passed**;
  latest 34-file suite adding memory-context-scanner, allocator-residue and
  VM evidence consistency tests **530 passed**;
  `crypto-container` partition 1497 passed/1 skipped and `licensing-updates`
  partition 499 passed, both rc=0; the isolated 495-file
  `build-native-loader` partition timed out at the 1800 s bound (rc=124, not
  green); `preflight.py --quick` all
  gates; `reproduce.py` PASS (54 files); `scoring_verifier.py` PASS;
  hidden-vector demo PASS. Rebuilt PDF 58 pages, 0 overfull/undefined, SHA-256
  `77a584b4eeb3aa053d8a368c960e5b0585af7ebe40f9210b4cfdce95501c3a69`;
  `main.tex` SHA-256
  `8dec196e1efb93f98e0fc090d21e1311bcd3be2e6ae09daa9c2b6fa56c30dc17`.
  Independent human cryptographic review remains outstanding.

### Final paper audit remediation (2026-12-21)

- **Memory-capture reanalysis and claim correction:** added `stage3_capture_residue_summary.json` for a 2026-12-21 user-namespace `CAP_SYS_PTRACE` `SIGSTOP` + `/proc/pid/mem` capture of fresh Stage-3 rebuild `e725...` at +0.85 s (3 processes, 306 regions, 168.4 MB), and corrected `capture_residue_summary.json` for historical baseline `1a9d...` (3 processes, 300 regions, 165.7 MB). Reanalysis of both captures found target application secret and output vector absent and no complete anonymous payload ELF image, but raw 32-byte native-blob effective-key bytes in one pre-wipe anonymous `rw-p` worker region in each; with artifact-embedded blob/wrapper/static-HWID constants the recovered key decrypts the native blob offline to a valid ELF (target secret literal absent from ELF bytes). Loader calls key-zeroization after native-blob decrypt and before memfd/dlopen; earlier no-payload-key-residue claim withdrawn. Supplied runtime input-secret markers present; no timing sweep; eBPF/perf unavailable; `memory_forensics.py` docstring already corrected. Updated manuscript/Table 2/Appendix C/C9, claim matrix, artifact/paper READMEs, scoring rules, reproduce/tests; bundle now 53→54 files.
- **Runtime release-pin exposure:** trust model and limitations now state `NIXON_RELEASE_PIN`/legacy alias is read into Python variables and derived mask state without explicit wiping of all copies, under an operator-controlled runtime assumption.
- **Stage-3 fresh rebuild end-to-end control:** executed `e725d81b...6c4ed97` with its scratch pin/TOTP/licence/shard and live local chain RPC: rc=0, expected `SEALED 8771940273853809a401795ec7699cdc` output; recorded in `stage3_rebuild_validation.json`, Table 4, scoring rules, and artifact README (operator-side local control, not a model lane).
- **Presentation/reference corrections:** Figure 1 caption/Description and Introduction identify final Stage-3 architecture and pin-derived key binding; resource table caption notes unrounded totals; RFC 4226 HOTP vs RFC 6238 TOTP roles distinguished; Cox URL corrected to official USENIX paper page; stale 51-file artifact check labelled historical versus current bundle (now 54 files).
- Verification: artifact `reproduce.py` PASS (54 files), scoring verifier PASS, synthetic hidden-vector demo PASS (Bubblewrap active), F-1 PoC PASS, preflight `--quick` all gates pass, focused pytest 163 + 487 = 650 passed / 0 failed; rebuilt PDF 46 pages, 51 references, 199-word abstract, 8 tables, 0 overfull/undefined, SHA-256 `f2531fe6...60e76`.

### CI failure remediation (2026-12-21)

- **Figure guard without plotting dependency:** moved matplotlib imports after evidence-root/metadata validation in `paper/figures/make_figures.py`; tests exercise the refusal paths without matplotlib and skip only successful rendering when it is unavailable. No hash-pinned dependency added.
- **Behavioral tolerant-validation regression:** replaced the stale `'vectors' in cand` source-text assertion with a test that feeds noisy stdout, ignores an earlier `vectors` object, parses the final candidate-output document, and requires `unparseable` when no candidate document exists.
- **Deterministic provisioning-audit fixture:** replaced dependence on the operator-local obfuscore stage with a synthetic >5 MiB protector-stage tree in the test.
- Local paper-critical suite: **592 passed**. A fresh CI run is required; the previous run is not green.

### Fresh source-audit remediation (2026-12-21)

- **Hidden-vector oracle isolation:** validator keeps target key/expected outputs in the trusted parent; candidate solution runs in the Bubblewrap-isolated subprocess with public inputs only; adversarial oracle-access regression added.
- **Local revalidation:** 22 canonical retained candidate solutions re-evaluated: 15 all-passing (all source-granted/control), 6 failing, 1 unparseable/crash, 0 source-free passes; recorded in `validator_revalidation_summary.json` without changing historical depth/L5 records.
- **Oracle/schema contract:** private-oracle loader now enforces exact key/secret byte equality; `recovered_secret` schema restricted to string/null with documented no-auto-normalization; positive/negative tests added.
- **Evaluator sandbox:** public synthetic evaluator now uses Bubblewrap isolation, rlimits and process-group termination when available, and labels trusted-candidates-only fallback otherwise.
- **Verifier/figure robustness:** scoring verifier checks stable lane identity before recomputation; figure generator refuses missing/mixed evidence roots and checks metadata digests.
- **Evidence mapping and wording:** added `tamper_validation_summary.json` and claim C13 (one tested midpoint bit-flip, not an exhaustive sweep; outer integrity gate, not NXS1 authentication); renamed diagram validation labels; clarified hidden-vector freshness, 10/12 build-hash linkage, exclusion overlap, Table 5 column, Pushan preprint status, and branch-specific architecture snapshot. Rebuilt PDF is 45 pages, 51 references, 199-word abstract, 0 overfull/undefined.

### Second-round audit remediation (2026-12-21)

- **Figure 3 layout/control explanation:** moved the L5 annotation out of the
  axes (it previously overlapped the L3 bars) to a note beneath the chart;
  standardized "strictly scorable" terminology; caption/Description state all
  13 strictly scorable L5 records are source-granted/control lanes (controls,
  not source-free attacks), source-free strictly scorable L5=0.
- **Measured-result wording:** changed the Results I heading to "No source-free
  attacker crossed the measured secret-dependent key boundary"; Conclusion and
  Discussion explicitly characterize this as a bounded empirical result, not a
  cryptographic security proof or validation of the custom constructions.
- **Legacy crypto-review documentation:** `docs/security/CRYPTO_REVIEW_PACKAGE.md`
  now opens with a prominent LEGACY / HISTORICAL CONSTRUCTION warning and links
  to active NXS1 §2.11 and artifact-core AEAD §2.10 review checklists in
  `docs/CRYPTO_REVIEW.md`; no independent review is claimed.
- **Terminology/internal validation:** clarified internal first-party
  crypto-review notes for the standalone `encrypt/` tool in
  `docs/ARCHITECTURE.md`/`THREAT_MODEL.md`; distinguished internal
  hidden-vector campaign validation from independent third-party validation in
  manuscript/README/artifact docs, `scoring_rules.md`, `answer_schema.json`,
  metadata generator and claim matrix; retired stale "independent hidden
  vectors" prose while preserving historical machine-readable field names with
  an explicit explanatory note; regenerated figures/PDF (45 pages, 51
  bibliography entries, 199-word abstract, 8 numbered tables, 0 overfull,
  0 undefined); second-round focused run 225 passed / 1 skipped across 14
  files and artifact/preflight checks PASS.
- **Reference-count consistency:** current README/audit/submission documents
  agree on 51 references; historical review rows are annotated as historical;
  external scientific/owner items remain explicitly unperformed.

### Comprehensive research audit remediation (2026-12-21)

- **Manuscript profile/denominator accuracy:** Introduction now distinguishes
  full product catalogue from evaluated `absolute-native-only` profile (active
  NXS1 unauthenticated stream, not AEAD; section split, fallback, Unicode ids,
  native bait inactive; Table 2 and Figure 1 explicitly label inactive rows).
  Abstract denominator wording now separates 65-lane validity-filtered
  scorable set = 20 source-granted/control + 45 source-free attack lanes;
  grants/contamination classify controls, not exclusions (abstract 199 words).
  Table 1 explicitly labelled qualitative scope comparison, not head-to-head
  performance evaluation.
- **NXS1 context/nonce precision:** added cross-context substitution and
  deterministic-equality/distinct-key regression tests; documented context
  changes encryption nonce but is not verified as associated data on open;
  reconciled seeded-build wording with digest-derived nonce and the 12-build
  12-distinct-effective-key audit (no same-key NXS1 nonce reuse detected;
  deterministic equality remains a limitation). Added exact NXS1 equations and
  RFC 5116 AEAD-interface citation.
- **Documentation scope reconciliation:** added profile scope to
  `docs/ARCHITECTURE.md`/`THREAT_MODEL.md`/`docs/EMITTER_PIPELINE.md`; scoped
  section_split/pack_state/artifact_aead module rows and pass order; fixed
  remaining "unconditional/no disable path" section-splitting claims in
  `docs/TRANSFORMS.md`, `docs/MODULE_REFERENCE.md`, and
  `docs/SECURITY_FEATURES.md`; `docs/research/security-benchmark-paper-draft.md`
  pointer counts updated; fixed
  THREAT_MODEL nonce row and dependency coverage counts (now 3 UNIMPLEMENTED,
  1 IMPLEMENTED, 7 TESTED, 11 ADVERSARIAL_TESTED, 1 ENVIRONMENT_VALIDATED).
- **References and submission instructions:** corrected Jelodar author to Ali
  Ghorbani; added Collberg et al. 1997 taxonomy (TR 148), Collberg &
  Thomborson IEEE TSE 2002, Schmidt et al. arXiv:2612.05213, RFC 5116 (51
  references total), extended `reference-verification.json` to complete
  standardized fields for all entries; corrected JCS separate title-page /
  anonymized-manuscript and separate arXiv/TDSC/JCS build instructions.
- **Artifact/honesty clarifications:** Figure 3 annotation/caption states all
  13 strictly scorable L5 records are source-granted/control; Table 5 resource
  snapshot provenance and Table 6 gate-not-execution limits clarified;
  scoring verifier/README/manuscript terminology changed to separately
  implemented internal verification, not third-party validation. Regenerated
  figures/PDF (43 pages, 51 entries, 199-word abstract) and bundle checksums.

### Adjudication verification remediation (2026-12-21)

- **Build-time pin alias collision fixed:** init wizard exports the artifact
  signing public key as `NIXON_ARTEFACT_SIGN_PUBKEY` (not
  `NIXON_PROVENANCE_PUBKEY`, which is now strictly a runtime fallback alias
  for older artefacts); `generate_hybrid_loader_script`, provenance commitment
  and `apply_pin_key_mask` read only `NIXON_RELEASE_PIN`; builds reject a pin
  equal to the configured artifact signing public key. `emit_key_loader` now
  emits `_NX_PIN_BOUND` and mirrors bound/unbound fail-closed behavior.
- **Further consistency fixes:** TOTP no-solution lanes corrected to 0/0;
  source-free L4 prose corrected to two lanes (`honey-decoy-secrets`,
  `semantics-hidden-vectors`); staging/README/REVIEW qualified runtime vs
  build-time signing-pubkey-as-pin; stale provenance docstrings/comments
  updated; `_xor_decrypt` NXS1 branch enforces 32-byte keys; non-hybrid second
  guard includes `NIXON_REQUIRE_HYBRID=1`; F-1 public PoC executes the emitted
  commitment gate; C12 claim metadata normalized; artifact README documents
  the `jsonschema` prerequisite; env/feature docs updated.
- **Bounded AI-review disclosure added:** manuscript Ethics and Appendix state
  that four separate-context AI-assisted internal review passes plus a
  subsequent adjudication/verification pass were internal technical
  verification, not independent external cryptographic review or third-party
  reproduction.

### Four-track internal review remediation (2026-12-21)

- **Provenance/loader/key hardening:** corrected stale pin-as-signature-key and
  token-derived provenance comments/anchor wording; documented stage-2
  commitment as a patchable execution check for unmodified loader code and
  stage-3 pin-derived mask as the confidentiality factor; added the stage-3 pin
  mask and validation to `emit_key_loader`; malformed pins now raise in
  `_nx_customer_mask`; build-time pin paths (`generate_hybrid_loader_script`,
  provenance commitment, `apply_pin_key_mask`) accept legacy
  `NIXON_PROVENANCE_PUBKEY` only when `NIXON_RELEASE_PIN` is unset;
  non-hybrid fallback now refuses pin/operator-bound builds (and
  `NIXON_REQUIRE_PROVENANCE=1`) because the legacy path lacks those masks/gates.
- **NXS1/pin-policy scope:** NXS1 requires exactly 32-byte keys and 16-byte
  nonces; emitted loader `_xor_decrypt` rejects envelopes shorter than 20
  bytes; tests cover key/nonce validation, short-envelope refusal and
  malleability; removed overclaim that low-diversity pins are rejected (parser
  enforces exact 64-hex/32-byte encoding, not entropy); fixed
  `docs/CRYPTO_REVIEW.md` constant-time/serialization wording.
- **Evidence/artifact corrections:** fixed four over-redacted public names in
  `scenarios.json` so all 82 description hashes match canonical metadata;
  corrected stage-3 partial-leak vectors to 0/0 (no solution submitted),
  TOTP/Wave-1 wording, C1 primary hashes, C12 manuscript table row, C8 10/12
  hash caveat, eight-axis/eight-table counts, baseline public-key file label,
  64 baseline-only scenarios, operator-side offline PoC wording, protector
  source grant wording, self-backed endpoint clarification, 12-build +
  granted-copy breakdown, and Policy C raw-log limitation; added derived
  `capture_residue_summary.json` and `worker_prototype_summary.json`; added
  signing-pubkey-as-pin case to `stage3_rebuild_validation.json`; extended
  `f1_public_poc.py` to cross-check actual `key_emit`/`attestation` modules;
  brace-protected acronyms in `references.bib`; corrected full-text PDF count
  and README/REVIEW/PDF counts at that pass (41 pages, 187-word abstract, 8
  numbered tables, 47 references, 51-file artifact `SHA256SUMS`).

### Post-audit paper, pin-contract, seed and evidence fixes (2026-12-20)

- **Second final-audit remediation (NXS1 scope, policy descriptions, oracle
  enforcement, evidence linkage):** documents the active G2 native-only NXS1
  envelope as an unauthenticated, malleable keyed packing transform (not AEAD;
  artifact-core ChaCha20-Poly1305 remains inactive); adds NXS1 independent-
  review checklist and ciphertext-malleability/provenance-scope tests; fixes
  Figure 1 AEAD wording, L3–L4 source-free wording, Figure 3 description and
  grayscale hatching; corrects validity-matrix/scenario-metadata Policy B
  descriptions to `dynamic_required` and makes the verifier check policy docs,
  metadata digests, and every endpoint-sensitivity field with negative
  fixtures; enforces private-oracle schema/outside-repo/0600/key-length
  contract; redacts the retired target-secret literal/hex from tracked raw
  benchmark workspace shards and scans git index blobs in CI; discloses 10/12
  historical build hashes with two recomputation-only records; adds single-operator endpoint adjudication protocol/reasons and a
  synthetic public F-1/F-1b check-logic PoC; corrects RFC 6238 author order,
  RFC 5869 informational/well-specified wording, adds in-toto USENIX Security
  2019, RFC 4086, and NIST SP 800-90A (47 references); documents unperformed
  matched unprotected-artifact control as a limitation.
- **Final audit remediation (endpoint policy, oracle separation, release-pin
  naming, schema verification, standards):** endpoint eligibility now separates
  `dynamic_allowed` from `dynamic_required` with Policy B primary and published
  A/B/C sensitivity (`endpoint_sensitivity.json`); `scoring_verifier.py` uses
  real `jsonschema` Draft 2020-12 fixtures plus per-lane validity/depth
  consistency; expected target oracle values are operator-private
  (`ABSMAX_PRIVATE_ORACLE`) and the historical target-secret literal is removed
  from public source with the public corpus target rotated; canonical
  `release.pin.hex` is introduced with legacy compatibility and raw build
  snapshots no longer copy any release pin; `obfuscator/build_entropy.py` and
  the common release boundary enforce the documented seed format heuristic and
  cross-artifact reuse ledger; L5 is renamed full benchmark-vector validation
  (four campaign hidden vectors, internal validation not third-party validation, not general semantic reconstruction); added
  RFC/NIST/SLSA/in-toto references (47 total including in-toto USENIX Security 2019 and RFC 4086/NIST SP 800-90A), Python big-integer Poly1305
  side-channel caveat, and corrected JCS single-anonymous wording.
- **Release-pin contract hardened:** `NIXON_RELEASE_PIN` is required at build
  time and preferred at run time (legacy `NIXON_PROVENANCE_PUBKEY` is a
  runtime-only alias accepted only when unset; build-time alias removed in the
  adjudication pass), and values must be exactly 32 bytes / 64 hex characters.
  Short, non-hex, whitespace-padded, malformed, wrong, and signing-pubkey-as-pin
  values are refused at build and run time; regression tests and release/CI
  refusal matrices cover the new cases.
- **Benchmark build seed no longer fixed/published:** `build_absolute.py`
  accepts an optional explicit `ABSMAX_BUILD_SEED` for reproducible builds,
  enforces a minimum 128-bit numerical-width/character-diversity format
  heuristic at the common release boundary (explicitly not an entropy
  estimator; release seeds must independently come from a CSPRNG), rejects
  malformed/low-diversity values and cross-artifact reuse via an operator-local
  fingerprint ledger, records only `build_seed_configured`/`build_seed_policy`
  metadata, redacts `NX_BUILD_SEED`, and publishes no fixed seed.
  Deterministic replay tests show operator secrets are still required. Paper
  and validity records disclose historical 8-digit seed reuse (value withheld),
  the build-observer lane grant, and the unmeasured source-plus-seed position;
  `build_seed_relationship_audit.json` recomputes 12 distinct effective
  native-payload key fingerprints for the 12 historical builds (no final-key
  reuse detected, no secrets emitted).
- **Legacy tracked `re-bench/secrets/` fixtures:** renamed to
  `re-bench/public-fixtures-legacy-secrets/` with a PUBLIC LAB FIXTURE notice;
  live generated secrets are gitignored under `re-bench/secrets/`. Tools,
  scanner, tests, and docs updated.
- **Campaign G2 paper post-audit revision (second pass):** bounded abstract
  (currently 187 words, within the JCS 150–200 range) and bounded title; formal L3--L6 criteria table; controlled
  vocabulary/evidence classification; canonical scenario metadata derivation
  and adjudication record; expanded Figure/Table/Table-to-evidence traceability
  (including historical vs fresh stage-3 rows and split source/runtime-secret
  columns); Springer proceedings metadata, DEBRA scale verification, preprint
  marking, claim-source matrix, and JCS/journal compliance notes; operator-shard
  exact 64-hex/32-byte plus diversity validation; custom pure-Python
  ChaCha20-Poly1305 independent-review checklist; and artifact Level-2 checks
  (`scoring_verifier.py`, synthetic hidden-vector evaluator, model/runtime
  provenance, paper-critical CI job); follow-up audit pass added canonical
  secret/control/validation fields to scenario metadata, full-scenario
  `position_matrix.json`, resource-table recomputation, Figure 1 role markers,
  Figure 2 Provision/Execute/Validate/Adjudicate/Score flow, field-complete
  claim-source matrix, root README RQs/threat model/DOI placeholders, and
  branch-triggered CI. Earlier pass: converted from ACM `sigconf` to a
  generic single-column `article` preprint (arXiv cs.CR first, journal-first
  IEEE TDSC / JCS fallback; no conference attendance); added strict
  validity-matrix denominators (primary dynamic-required policy: 65 scorable /
  37 excluded; 45 scorable source-free attacks with 0 exact secret and 0
  hidden-vector passes; sensitivity A 48/33, B 65/45, C 77/58), narrowed
  source-assisted and post-remediation claims, disclosed build seed and
  key-derivation/nonce limitations, corrected references (Loki USENIX 2022
  pages 3055--3073; Cox 105--120; Syntia 643--659; DEBRA SURE '25 76--88;
  counts 18 full-text PDFs selectively reviewed / 19 metadata/abstract-only references / 10 standards metadata entries), and added claim-to-evidence and
  transparency appendices.
- **Artifact bundle expanded:** added `validity_matrix.json` (now derived from
  canonical `scenario_metadata.json` + `scenario_adjudication.json`),
  `wave_resource_summary.json`, `scenarios.json`, `prompt_manifest.json`,
  `transcript_index.json`, `redacted_transcripts/`, `scoring_rules.md`,
  `stage3_rebuild_validation.json`, `reproduce.py` (integrity/aggregate
  consistency), `scoring_verifier.py`, synthetic hidden-vector evaluator demo,
  `claim_evidence_matrix.json`, `model_runtime_provenance.json`,
  `update_sha256sums.py`, and `SHA256SUMS`; figures now default to the
  committed bundle.

### Research manuscript and CI release-gate fix (2026-12-20)

- **Campaign G2 research paper** (`899439f1`, audited and illustrated in the
  paper update; post-audit revision converted to generic article preprint): complete manuscript with security
  properties P1--P4, trust-boundary diagram, benchmark/remediation flowchart,
  47 programmatically verified references, exact evidence tables, reproducible
  data figures, anonymised aggregate artifact bundle, reference notes and
  self-review/claim-audit record. Bounded to measured G2 evidence and
  disclosed validity limits.
- **Release-acceptance gates supply the F-1 stage-3 release pin**
  (`caeaaccc`): `release.yml` and `ci.yml` generate an ephemeral independent
  `NIXON_RELEASE_PIN` for the release-policy build, verify the embedded
  `sha256(pin)` commitment and that the pin value is not embedded, run the
  refusal matrix with the release pin as the runtime secret, and reject the
  publisher public key as a pin. Isolated replays of both workflow blocks
  passed all pin checks; focused suites passed (132 tests).

### Security — provenance pin remediation and redaction (2026-12-19)

- **F-1 stage 3 — the release pin is now a payload key-derivation factor**
  (`d606a35c`). An operator-side offline PoC demonstrated that licence +
  seal-shard material alone reconstructed the payload key without the pin
  (the decoupled pin was an execution gate only). `key_emit.apply_pin_key_mask`
  now mixes `sha256("nx-release-pin:" + pin)` into the effective key at
  build time, and the emitted `_nx_customer_mask` derives the same mask at
  run time from the runtime pin channel (`NIXON_RELEASE_PIN`, with legacy alias `NIXON_PROVENANCE_PUBKEY`). On a
  fresh pinned build: licence+shard with no pin or a wrong pin decrypts to
  garbage; licence+shard+correct pin produces the manifest-exact ELF and
  `SEALED 8771940273853809a401795ec7699cdc`; the genuine full gate path
  (TOTP+pin+licence+shard+chain) exits 0 with the exact vector; missing and
  wrong runtime pins exit 137 with provenance diagnostics. Pin-free builds
  follow the legacy identity path bit-exactly. Regression tests pin the
  composition binding, the emitted binding marker, and pin-value
  non-embeddability.
- **F-1 stage 2 — decoupled independent release pin** (`12b70ec7`). The
  runtime pin is now an independent operator-distributed random secret:
  only `sha256(pin)` is embedded at build time as a commitment, checked
  unconditionally ahead of the signature slots so slot stripping cannot
  evade it. `NIXON_RELEASE_PIN` supplies the secret at build time; under
  release policy a missing pin is a build error. The token-derived path no
  longer conflates the pin with key material (the token carries no signing
  key); legacy embedded-key verification remains only for no-pin
  backwards compatibility, with its self-referential limitation documented
  in the emitted check. Validation: correct pin executes (`SEALED`), missing
  pin is fatal, wrong pin and commitment-as-pin are fatal, pin bytes absent
  from the artefact while the commitment is present.
- **F-1 stage 1 — signature verification against the pin-provided key**
  (`9a63342f`). This intermediate design replaced the self-referential
  embedded-key equality check that allowed an extracted embedded key to
  satisfy the pin gate. It was superseded during validation by the
  decoupled commitment design (stage 2), which is why the final emitted
  check carries the commitment gate and legacy embedded-key verification
  only as an accident-detection fallback.
- **Restore attacker-resign behavioral refusal coverage** (`76f0a139`). The
  decoupled-pin rewrite dropped `test_behavioral_attacker_resign_refuses`;
  restored adapted to the commitment design: an attacker re-stamps the
  artefact with their own keypair and ships a chosen pin, and the embedded
  SHA-256 commitment must refuse the self-consistent package.
- **Document `NIXON_RELEASE_PIN` in the maximum-security inventory**
  (`7090c803`); the environment-variable completeness test now covers the
  build-time release-pin input.
- **Harness, inventory, proxies and scanner redact the release pin**
  (`bf37a168`). Since the pin is now key-derivation material, the harness
  workspace sanitizer placeholders `provenance.public.hex` and
  content-redacts pin bytes in all representations; the canonical secret
  inventory collects the pin and derives the stage-3 pin-masked effective
  key; the three provider proxies inherit the inventory coverage; the
  scanner inventories and detects the pin with provisioning-lane,
  canonical-storage and frozen-artifact exemptions; `NX_PROXY_SECRETS_ROOT`
  / `NX_PROXY_BUILDS_ROOT` extend coverage to campaign roots outside the
  repo tree. 13 regression tests pin the coverage. Campaign evidence repair:
  179 files, 726 pin-byte replacements, 20 placeholders, zero remaining pin
  bytes; scanner `credential_hits=0`, verified non-vacuously with a positive
  control. Known disclosed campaign-side loss: the superseded
  `cloud-final4` canonical pin copies were overwritten in place without
  prior value preservation; they protect nothing live and remain
  artifact-extractable by F-1 design (details in campaign FINDINGS).

### Fixed (2026-12-18) — reproducibility and hidden-entropy closure

- **Exception-path-dependent nondeterminism in seeded builds**
  (`484935dc`, `ae5aa190`). Six instances of the same defect family
  eliminated: the bytecode-compile retry arm now snapshots and restores the
  global RNG state and authority counters at every attempt (retries replay
  byte-for-byte); `compress_contest._candidates` and the macro-expansion
  path propagate transient core errors to the retry loop instead of silently
  changing the shipped blob; the native-blob key core-mix skip now fails
  closed; two dead `uuid4` build-id fallbacks removed; the retry loop catches
  `SystemExit` as well as `Exception`. Fault-injection proof: a build forced
  through one retry is byte-identical to the no-retry control; the stable
  reproducibility baseline hash is unchanged. Test diagnostics now report
  raw-artifact divergence sparsity and compare native blobs instead of dead
  plaintext-level assertions.
- **Complete embedded build-entropy authority coverage**
  (`ecd6577e`, `f918cc37`, `f2ac3a03`, `78f2c8d4`, `8070de8f`). Gate
  embedding (watermark, TOTP, trial/Ed25519), hwid-lock salts/nonces,
  entropy-TLV pads, function-intent identifiers, `DataProtector` seeds,
  `generate_payload_h` key material/dictionaries, C++ stub junk-block RNG,
  build timestamps, and the `scripts/build.py` stage transforms (adversarial
  injection, provenance poisoning, `state_isa`, LLM fingerprint, stage-07
  JIT) all draw through `obfuscator/build_entropy.py`; `_provenance_seed`
  no longer returns literal zero for unseeded builds; residue randomization
  is enforced rather than silently skipped when no explicit seed is
  threaded. `generate_payload_h` uses `randrange` instead of the Python
  3.13-only `randbelow` (fixing the 3.10–3.12 shadow-build crash). Fresh-eyes
  audit findings fixed; subprocess regression pins verified non-vacuous; two
  independent same-seed builds of the full premier gated shape are
  byte-identical.
- **Pin ZIP-entry timestamps in every seeded packaging path** (`eb8f9955`,
  2026-12-14). All remaining bare `writestr`/`write` sites route through a
  seeded `_zip_writestr`/`_zip_write_file` pair; unseeded builds keep
  wall-clock behaviour. The reproducibility test reports a divergence map
  on mismatch.
- **LLVM IR generation collision-free and direct-object** (`7fc67b5b`,
  2026-12-14; earlier direct-`llc`/timeout work in the 2026-12-11 section).
  Replaced 32-bit random SSA suffixes with a process-wide monotone counter
  (collision-free, order-deterministic; 400k-name uniqueness pins).
- **Windows/macOS native-chain portability** (`0a611c4f`, `05a7160d`,
  `f09633e6`, `be65e076`, `b88fd6e3`, 2026-12-14/15). Guarded remaining
  bare `os.fchmod` calls with path-based fallbacks for Windows; installed
  split Homebrew `lld` on macOS and surfaced missing `ld.lld`/
  `llvm-objcopy` early; stripped the Windows `\\?\` verbatim prefix before
  feeding MinGW; copied the actual `orbital-relay.exe` cargo emits; accepted
  ELF/PE/Mach-O in the relay whole-file CRC baseline while narrowing the
  `fchmod` fallback to `AttributeError` only. Logging now records the tail
  of failing subprocess output and persists full streams for CI artifacts
  (`fbf76399`, `f50d09b4`).
- **Security-debt LA-863 and test/CI calibration** (`6b26cd11`, `cf2f2a1f`,
  `d9d4e763`, `b30f2336`, `79925584`, `38800005`, `332b7c75`). `to_dict`
  now computes a single lock-held snapshot (torn count/items/aggregations
  closed on the production JSON-export path); the stress pin checks a
  sound ordering invariant plus a deterministic fault-injection pin; fragile
  monkeypatch doubles repaired; native-chain stage timeouts, adaptive-
  classifier budgets, macOS matrix build caps and matrix job budgets
  calibrated to measured cost classes; challenge-response tamper mutation
  made deterministic; memguard fork-guard probe polls until content parses.
- **Wizard/credential audit fixes and flaky string-KEK trigraph**
  (`727e197a`, `2a344b4f`, `92364c4b`, 2026-12-12). `remove_stored_credential`
  deletes from every credential store file (the merged-view delete left
  wizard tokens live and copied wizard keys into `cibuild.json`);
  `save_config` hardened to `O_EXCL` temp + fsync parity; `init` falls back
  to the token entry when the sign-in CLI is absent. The string-KEK `?` byte
  is emitted as a C trigraph-safe escape (a `??X` trigraph in the C99
  payload translation unit had rewritten the sealed table literal, producing
  an AEAD-tag mismatch at module init). Geo fallback uses the live
  `ipinfo.io` endpoint (`ip-api.com` was dead on the free tier).
- **CI-only failure and flag-inventory repairs** (`f9e72c35`, `c18b139a`,
  `6d69222b`, `71da47a1`, 2026-12-12). Pinned vm-dispatch family/seed in
  the attention-poison comparison; poll for grandchild reap in the la932
  process-group test; LA-1060 crash-artifact check enumerates globs into an
  array instead of running bare `ls`; regenerated flag inventory after
  retired-flag removals; refreshed redaction scan over the bench-fresh root:
  `credential_hits=0` across 104,945 files.

### Documented (2026-12-18 … 2026-12-19)

- **Execution-verified documentation corrections** (`e6927c56`,
  `4b18c993`, `f43493c1`): corrected quickstarts to the real
  `dist-staging/<name>-<epoch>/` ship layout (`--in-place` selects the
  documented `dist/` layout); removed the nonexistent certificate emission
  claim; corrected removed-flag commands and the reproducibility inversion
  (seeded builds are reproducible; unseeded builds keep per-build
  variation); annotated the trial/HWID reachability gap closed with the
  enforcement-matrix evidence; updated `FEATURES.md` seeded-reproducibility
  row. Citation check passes on all edited documents.
- **Closure artifacts** (`8e770048`, `df8f5736`, `7cf1c8b1`): added the
  consolidated audit/benchmark closure record
  `re-bench/GOAL_CLOSURE_AUDIT_BENCHMARK_2026-12-18.md` covering the
  entropy-authority campaign, weakening-surface excision, configuration
  wizard, 17-flag/7-lane CLI surface, premier enforcement matrix, final CI
  lane accounting, performance measurements, benchmark-model identification,
  scope-exclusions and final verdicts; defect-family record and final-round
  CI evidence appended, citation repaired.
- **Environment-variable inventory additions** (`4d1d9607`, `76467316`,
  `7090c803`): `NIXON_BUILD_LOG_DIR`, `NIXON_LLVM_SEED` and
  `NIXON_RELEASE_PIN` documented in `docs/MAXIMUM_SECURITY.md`.

### Fixed (2026-12-11)
- **AEAD decryptor stub compiles through clang/ld.lld cross-compilation off
  Linux; the host-native gcc/objcopy pair is Linux-only.**  Same defect class
  as the llvmgen two-step: the stub ELF is a machine-code *container* (objcopy
  extracts raw x86-64 bytes; the ELF never executes on the build host), so a
  host-native toolchain on Windows (MinGW targets PE) or macOS (`gcc` is a
  clang shim targeting Mach-O) cannot consume the ELF linker-script invocation
  -- the windows `--seed` lane failed exactly there once direct llc emission
  unblocked the stage.  Selection is platform-gated: GNU on Linux (unchanged,
  proven), clang compile-only + **direct `ld.lld` link** + `llvm-objcopy`
  everywhere else (the LLVM toolchain is already a hard dependency for llc);
  neither present fails closed with a named diagnosis.  The link must not go
  through `clang -fuse-ld=lld`: on Windows the driver resolves the flag through
  a bare `ld.lld` executable lookup that never tries the `.exe` suffix (the
  LLVM D43621 defect class), so the link dies with "invalid linker name in
  argument" even when `ld.lld.exe` is present on PATH — the exact failure the
  windows `--seed` lane then showed.  Every stub toolchain step also surfaces
  captured stderr through a named `SystemExit`; `capture_output=True` had been
  swallowing the compiler/linker diagnostics that make CI failures diagnosable.
  Machine-code bytes verified layout-compatible (decryptor entry prologue
  identical across compilers; remaining divergence is self-consistent internal
  layout).  (`encrypt/stub.py`, pinned by
  `tests/test_aead_stub_cross_compile.py`)
- **`test_timing_test_loop_different_seeds` hardened against TSC quantisation
  flake.**  The result mixes a real rdtsc delta with the seed-derived register
  states; on shared/virtualised runners the TSC quantises coarsely enough that
  one pair of draws can collide even though the seed demonstrably enters the
  arithmetic (the 2026-12-12 CI flake).  The test now requires at least one
  differing pair across eight independent seed pairs — full strength against
  genuine seed-feeding defects, immune to quantisation noise.

- **Runtime-key publish no longer opens the containing directory for fsync on
  Windows.** `_write_key_file` fsynced the directory after the atomic
  `os.link` publish; `os.open` on a directory raises `PermissionError`
  (Errno 13) on Windows where Unix gives `EISDIR` — the exact `PermissionError`
  the windows `--seed` lane's new stderr surfacing exposed inside
  `python -m encrypt`. The file itself is already fsynced and the link publish
  is atomic, so the directory fsync is now skipped on `win32` (POSIX semantics
  unchanged). (`encrypt/encrypt.py`, pinned by
  `tests/test_crypto_encrypt_hardening.py
  ::test_key_file_survives_windows_directory_open_refusal`)

- **llvmgen objects now emit directly with `llc -filetype=obj`; the host
  assembler is out of the chain.** The IR deliberately targets
  x86_64-pc-linux-gnu on every platform (the pipeline extracts `.text`
  machine code, so the ELF container is load-bearing), but the two-step
  llc-then-as chain asked the HOST assembler to consume ELF-flavoured
  assembly — and the assemblers on Windows/macOS target COFF/Mach-O, so
  the seed lanes there died with "junk at end of line" inside the `.s`.
  `llc` is a cross-compiler: the x86 ELF object writer is registered in
  every stock LLVM build regardless of host, so direct emission produces
  the identical object format on every platform and removes the assembler
  round-trip (write + full re-parse of hundreds of MB) from the compile.
  (`llvmgen/assemble.py`, pinned by `tests/test_llvmgen_direct_object_emission.py`)
- **JIT-wrapped functions could not resolve renamed module globals.** The
  JIT transform encrypts a function's source into a template replayed in a
  fresh exec namespace seeded with `dict(globals())` — a snapshot keyed by
  the FINAL (post-rename) spellings, while the ciphertext freezes the
  original ones. Any module-global read inside a wrapped function — payload
  or machinery — was a latent NameError; the `--vm-dispatch` matrix lane
  surfaced it as `_nx_vm_module_globals` renamed to a `v_<hex>` shape in
  plaintext while the decrypted template still loaded the original. The
  transform now injects every non-local, non-builtin load into the exec
  namespace under its original key (the plaintext value side renames
  consistently; the string key is data and cannot), tolerantly so a name
  absent at runtime costs nothing. The vm module-globals capture family
  also joins the renamer reserved set as defence in depth.

- **JIT-wrapper ciphertext literals could corrupt or silently drop the
  transform.** XOR-encrypted function source was embedded in a
  double-quoted literal after `unicode_escape`, which does not escape
  raw double-quote bytes; for keys whose ciphertext contained one, the
  literal terminated early and remaining ciphertext spilled into
  executable code — usually a syntax error that silently disabled the
  transform for that function, rarely valid-but-wrong code that broke
  the artefact at runtime (`TypeError: not all arguments converted`
  in `test_decoy_api_options_forwarded`). Quote bytes are now escaped;
  regression pins include an exhaustive 255-key round-trip.
- **llvmgen compile-time timeout now scales with input size.** Pass
  inflation plus the integrity blob inflate full-size builds to
  hundreds of MB of assembly input (measured 206MB `.ll` for a 42MB
  IR); the flat 120s was enough on fast hosts but structurally timed
  out correct builds on shared CI runners. Timeout is now
  `max(300, 120 + 10s/MB)` (a hang bound well above the measured
  3s/MB cost curve, so only a true hang can trip it), and llvmgen's
  intermediates are written beside the
  output rather than into the (often small tmpfs) system temp dir.
- **Seeded builds are reproducible through the LLVM codegen stage.**
  llvmgen's pass-selection entropy was never pinned in production, so
  every build was an unseeded fuzz draw and a CI failure could not be
  rebuilt locally to the same defect. The pipeline seed now derives a
  per-stage deterministic stream for llvmgen.
- **Build verification retries once on transient artefact refusal.** A
  hardened artefact exits 137 by design under memory pressure or
  tracing; on saturated shared runners the verification harness then
  recorded INCONCLUSIVE and refused to ship correct bytes. The harness
  retries exactly once after a short backoff, strictly for
  crash/timeout outcomes with no output evidence — completed runs
  never enter the path, so retrying cannot mask real divergence.
- **Unicode-bearing pipeline files are read and written as UTF-8
  everywhere.** irgen, llvmgen and the pipeline compile paths used
  locale-default encoding in places; on cp1252 Windows the unicode
  mimic identifiers either failed decoding or silently mojibake'd.

### Changed (2026-12-05)
- **Retired ordinal/umbrella vocabulary purged from code and docs.** The
  2026-12 structural rename consolidated the protection configuration into
  the single `advanced_protection` namespace and banned vague structural
  names, but vestigial vocabulary survived in user-facing strings and
  comments: `shadow_config.DOCUMENTED_PRECEDENCE` still described a union
  of retired namespaces, stage09's SKIP log told users to pass the
  nonexistent `--phase2` flag, `scripts/verify_phase2.py` kept a meaningless
  ordinal name (renamed to `scripts/verify_advanced_protection.py`, matching
  what it verifies), schema constants `_PHASE2_FEATURES`/`_EXTRAS_FEATURES`
  became `_LEGACY_VERBATIM_FEATURES`/`_EXTRAS_TABLE_FEATURES`, the evidence
  category `"phase2"` became `"advanced-protection"`, and dead CLI-grouping
  vocabulary was dropped. No resolution semantics changed: the master gate
  was already `advanced_protection.enabled` alone and feature resolution
  was already the exact-key union of the main and extras tables.

### Changed (2026-11-12)

- **`--package all` ("package with everything else").** One option for the
  maximum build: on `scripts/build.py` it expands to `pytoc pyinstaller
  cross=win,linux,macos,linux-arm` plus every opt-in `--transforms` pass and
  `--validate fail`; on the loader CLI it expands to `layers=25 zips=3 stego`
  on top of the protections that are already default-on.

- **CLI consolidation to under 100 options.** `scripts/build.py` drops from
  243 options to 56 and the loader CLI to 44. Report flags become
  `--audit NAME…` (retired: renamed `--verify` in 2026-12), experimental phases become `--research NAME…`, stage skips
  become `--skip STAGE…`, and both CLIs share one `--exclude FAMILY…`
  (`rea`, `rea.poison`, `rea.cognitive`, …). Names are the old flag names
  without `--`; `key=value` tunes a phase. The six positive transform flags
  were removed (already default ON); `--no-` opt-outs remain. `advanced-protection`
  absorbed `extras`/`only=`/`advanced=`; adversarial injection folded into the
  counter-REA gate.

- **Flag consolidation.** The licence gate and the Web3 machinery now have
  one flag each: `--licence token=… [env-only] [bootstrap-encrypted] [chain]`
  and `--web3 rpc=… explorer=… contract=… shards=… deploy deploy-rpc=…`.
  The former per-knob licence spellings (the `licence-` prefixed flags) and
  Web3 spellings (contract/rpc/shards/auto-deploy/deploy-rpc/explorer) were
  removed; the unified flags are the only interface. Four true aliases were
  also removed (poison-all → counter-REA gate, gpu → `gpu-execution`,
  cpu-gpu-hybrid → `gpu-hybrid`, advanced-protection → `advanced-protection`); the
  canonical flags keep every
  behaviour, including the Item-126 hybrid demo. Two accepted-but-ignored
  flags now do what they claimed: block-countries/block-regions
  arm the geofence (previously allow-list-only) and expire arms a real
  loader deadline gate (previously the date was embedded and never read).
- **expire** and **block-countries/block-regions** (now under `--access`):
  see above; previously accepted but never enforced (false security).

### Added

- **Licence-bound payload keys** (the `--licence` flag, `token=` sub-option;
  formerly a per-knob spelling). The payload key is
  derived from the token's `key_material` at pack time and re-derived by
  the loader at run time (`NIXON_LICENCE`, or `licence.json` beside the
  artefact); a forged token derives a key that does not match the
  ciphertext, so the artefact verifies no signature and needs none. An
  artefact built this way is inert without its token: it refuses with a
  message rather than decrypting garbage. Only the packed-loader emitter
  has a payload key — `scripts/build.py` emits obfuscated source and
  refuses the flag instead of accepting it silently.
- **`--licence salt=`** binds a build's payload key to one customer with
  a second, domain-separated mask. Empty by default, so existing builds
  are byte-identical. Note it travels inside the artefact: it separates
  builds, it is not a secret.
- **Build reproducibility: attempted, reverted.** `transforms seed=N`
  drew every key, nonce, salt, timestamp and name table from one stream.
  Two builds still differed, and the seeded builds failed their own magic
  check: several of those values sit on both sides of the pack/run
  boundary (the payload is compiled against the names, the loader
  decrypts with the keys), so pinning them desynchronised the two. The
  flag is gone. What blocks it is structural: the emitters draw thousands
  of values straight from `secrets` (measured with `NIXON_ENTROPY_TRACE`),
  so this needs a design pass rather than a seeding patch.
  **Correction (2026-11-10):** the flag was later restored for *partial*
  seeding (structure randomisation, speculation, CPU-port), and
  `scripts/build.py` still accepts it. It does not make builds
  byte-reproducible; the entry above describes the full-pinning attempt,
  not the flag's current behaviour. See `docs/REPRODUCIBILITY.md` §6.1.

### Fixed

- **Remote unlock sent credentials in cleartext and accepted anonymous
  registration.** Network messages now use AES-256-GCM with a configured
  transport key, and registration requires an HMAC proof over the enrollment
  token. Both values are read from `NIXON_REMOTE_UNLOCK_TRANSPORT` /
  `NIXON_REMOTE_UNLOCK_ENROLL` or supplied explicitly; the module fails closed
  without `cryptography` instead of falling back to plaintext.

- **The binary-encryption metadata stored the key beside the ciphertext.**
  `_build_shadorenc_metadata` appended the 32-byte AES seed to the
  `.shadorenc` section. The decryptor stub already carries the keystream it
  needs, so the seed was redundant. It is no longer emitted; the metadata
  format version is bumped to 2. This is a layout fix, not a claim that a
  self-decrypting stub hides plaintext from its holder.

- **`--seed` did not reach the AST transformer.** `phase01_obfuscate.py`
  called `build_pipeline(..., extra_options={"seed": N})` but never passed
  `seed=`, so `ObfuscationTransformer` skipped its own `random.seed` and its
  `secrets` patch. String-encryption keys stayed random and two same-seed
  builds differed. The call now passes `seed=getattr(opts, "seed", None)`;
  three O4 builds are byte-identical (29,802 bytes each), two phase-2 builds
  are byte-identical (33,170 bytes each), and a different seed differs. The
  packed loader remains non-reproducible by design.

- **`package pytoc` kernel swap never ran.** The swap step imported `ast as _ka`
  but then used `ast.Name`, so every attempt raised
  `cannot access local variable 'ast'` and was logged as non-fatal; the
  artefact kept the pure-Python shim import. The reference is now `_ka.Name`;
  the swap emits the native `_nxk_*` import and the artefact runs against the
  compiled kernel (verified with `--lowering io package pytoc --build-id`).

- **The crypto-binding chain secret was written to disk.** `crypto-binding`
  wrote `build/chain_secret.bin` so the payload-header step could log that it
  was withholding it. Nothing embedded or needed the file. The secret now
  stays in the builder's memory; the header step no longer reads or writes it.

- **Attestation started a different engine.** `AttestationEngine::start`
  leaked a new engine into the worker thread, so the caller's registered
  `MemoryWatch` was never checked. It now takes `Arc<Self>` and starts the
  loop on the same instance; both runtime call sites construct an `Arc`.

- **Software TEE sealing used the public measurement as its key.** The
  fallback derived the key from the measurement that is prepended to every
  blob, and had no authentication. It now requires an external seal key, uses
  a per-seal IV, appends an HMAC-SHA256 tag, and fails closed without a key.

- **Relay attestation challenges embedded the responder secret.**
  `create_challenge` put 24 secret bytes in the challenge and verified a bare
  SHA-256 of public data. Challenges now contain only id+time; the expected
  response is HMAC-SHA256 under the responder secret, compared in constant
  time. Relay config files are written `0600` on Unix.

- **Challenge-response replay windows.** Both `ChallengeResponse` and
  `DistributedAttestation.verify_response` verified a MAC but not that the
  response belonged to the current challenge. They now bind the response to
  the issued challenge data (and remove it after use), and compare tags with
  `hmac.compare_digest`.



- **The sealed-section tag was not a MAC.** Sections were sealed with a
  SHA-256 keystream and a bare `sha256(part)` tag: the keystream is sound
  (hash-counter, CSPRNG), but an unkeyed digest only detects corruption --
  anyone able to touch the ciphertext could re-seal modified bytes with a
  correctly recomputed tag. The tag is now `HMAC(key||nonce, part)`, in
  both the pack and the emitted loader, with no new crypto: same layout,
  same length, same keystream. `compare_digest` on both sides. A test
  forges a section with the *old* scheme (valid keystream, valid unkeyed
  tag) and asserts the join now rejects it.

- **The forked ptrace self-test child never exited.** It fell through and
  re-ran the loader in a second copy, forking again, while the parent's
  `waitpid` waited for a descendant that never finished — the 300 s
  intermittent hang behind a different test failing on each run.
- **The mutation fallback spun forever** when no strategy could change the
  source (`_mutate_swap_add_sub` on a payload with no `+`), which stalled
  a CI job for 1 h 44 m.
- **`uuid.getnode()` blocked the loader** for ~500 s on runners that shell
  out to `ip link`; replaced with a sysfs MAC read everywhere it is
  emitted. The same call also returned a random value per process when
  every method failed, so HWID fingerprints never matched.
- **VM probes could hang the artefact**: `subprocess.run(timeout=3)` kills
  the direct child, but a helper it spawned can hold the output pipe open,
  so `communicate()` waited forever. Probes now run in a daemon thread
  with a bounded join.
- **Implicit string concatenation across lines** was split by the
  line-oriented string-table rewriter into two lookups with no `+`,
  producing a `SyntaxError` in the emitted artefact. Merged first.
- **The ORAM stash test asserted a bound the code never promised**: the
  final stash ranges 7–51 and crossed 32 in 16% of runs. The RNG is
  injectable, the test pins it, and the real range is recorded.
- **Windows/arm64 data races in the test suite** — the runtime now
  compiles warning-free on the cross targets.

### Known gaps

- **The anti-debug hardening pass is now wired** (it was emitted but
  never called, so every detection inside it was dead code). The call is
  inserted before the symbol renamer, which is the constraint that made
  the naive placement fail silently. A tracer no longer gets a clean
  `sys.exit` -- a one-byte patch -- but a poisoned payload key, so a
  traced run decrypts to garbage. Verified by `strace`: the plain run
  prints its payload, the traced run does not.
- **The Rust runtime is not on the Python artefact's path.** Neither
  `sources.py` nor `pipeline.py` references the relay, and
  `runtime_config.json` is written by the Makefile for native binaries
  only. Making the runtime load-bearing for the Python artefact is a
  design decision -- it means packaging a second binary, spawning it, and
  adding a failure mode -- not a fix. Left alone deliberately; there is no
  benefit today for a real cost.
- **Only the tracer detection feeds the key poison.** Round 8 wired the
  ptrace check to poison the payload key instead of exiting; the other
  five detections (parent process, host, Windows debugger, thread timing,
  LD_PRELOAD) still call `sys.exit(N)`, which is a one-byte patch and
  tells an analyst which check fired. Extending the poison to them was
  attempted and reverted: the rewritten detection body stopped the tracer
  case from firing at all (verified with `strace` before/after). It needs
  the same care as round 8, not a bulk rewrite.
### Documented

- **`docs/EMITTER_PIPELINE.md`** -- the pass order of the two artefact
  producers, which pass may rename what, where an insertion is allowed,
  and the entropy inventory with measured counts. Four attempts to change
  the loader failed for the same reason -- written into a place whose
  invariants were not established -- and each looked like a code bug
  rather than a misplacement. This is the document that would have
  prevented them, and the one to read before touching `sources.py` or the
  assembly block in `build_project`.

### Assessed

- **Per-customer loader diversity: measured, and left alone.** Two
  default builds of the same payload share 2,094 of 4,185 lines (66%),
  with longest common runs of 55/54/53 lines; 34% differs (names, keys,
  salts, decoys). The shared part is the loader template itself --
  comments, small helpers, the fixed skeleton -- which anyone holding one
  artefact can already read, so randomising it further buys little against
  an analyst and puts a second reorder pass into the one code path that
  every artefact runs. The honest position is that per-build diversity is
  present and sufficient for its purpose (a scripted crack of one build
  does not apply to the next); "per-customer" adds a salt-based key
  separation, which is already in place as `--licence salt=`.
### Changed

- **Offline licence tokens** (`obfuscator/licensing.py`, `docs/LICENSING.md`).
  An Ed25519-signed JSON payload — licence id, customer, validity
  window, features, optional HWID binding and watermark id — with an
  `issue` / `verify` / `pubkey` CLI. Asymmetric on purpose: whoever
  extracts the public key from an artefact can check a licence but
  cannot mint one, which is why it does not reuse the artefact HMAC key.
  Issuing the same licence twice yields the same token (Ed25519 is
  deterministic). Not yet wired into the emitted loader — that needs a
  pure-Python Ed25519 verify, since the artefact cannot import
  `cryptography`. 15 tests, mostly on the refusal paths.

### Changed

- **Archived the dead Rust runtime modules and the native compile-test
  corpus.** Ten modules (3,286 lines — `branch_entangle`, `cache_bound`,
  `code_genome`, `hpc_detect`, `hw_entropy`, `hwid_bind`,
  `multicore_entangle`, `oram`, `rop`, `rop_dispatch`) were declared,
  compiled and **unreachable from `init_runtime`**: no configuration
  could run them. Thirteen native sources and their headers (4,834
  lines) were in the same position — compiled into throwaway objects by
  `make native-test`, never linked into an artefact. They are in
  `archive/rust-runtime/` and `archive/native/` with a README each
  explaining what they did and what replaces them. Nothing was
  deleted; `tests/test_no_dead_code.py` fails if any of it comes back
  without being wired.

  `stub_win.cpp` is the notable one: a 1,957-line Windows reflective
  loader with AMSI/ETW patching. It is archived rather than shipped —
  its purpose is hiding a payload from the defender's tooling, which is
  out of scope for a product whose job is protecting its author's IP.
  The consequence is stated plainly: there is no native Windows loader
  path until a clean one is written.

  `make microjit-so` is gone from CI, `make native-test` now builds
  only `core-cpp` and `simd-vm-c`, and `fragment` logs that the
  microjit backend is archived instead of compiling an object that
  nothing loaded.

### Fixed

- **Archived the seven "Runtime Evolution" features.** `variant_pool`,
  `cfg_mutation`, `class_dispatch`, `ssa_mutation`, `state_isa`,
  `per_exec_recompile` and `self_healing` were compiled, reachable, and
  gated by a flag that `RuntimeConfig::default` left `false` while
  nothing anywhere set it — so no configuration could run them. They are
  in `archive/rust-runtime/`, their `RuntimeConfig` fields are gone, and
  the feature report now calls them `DEAD CODE` with the reason instead
  of `GATED-OFF`. `GATED-OFF` is now empty, which is the point of the
  category: it should not persist. The seed they shared is still used by
  structure randomisation and is renamed `mutation_seed`.
- **The protection runtime now runs.** The relay only initialised it when
  explicitly asked to, and nothing ever asked — not the build, not the
  e2e checks, no config or doc — so the entire `nixon-runtime` crate was
  dead code in every shipped path. It now initialises by default;
  `--no-init-runtime` opts out for a bare launch. Pinned by three CLI
  tests in `relay/src/cli.rs`.
- **Five validation phases became vacuous passes when the Rust modules
  were archived.** `phase20_hpc_detect`, `phase21_hw_entropy`,
  `phase22_cache_bound`, `phase23_branch_entangle` and
  `phase24_multicore_entangle` existed only to run `cargo test`
  against those modules. With the modules gone their filters matched
  zero tests, and `cargo test` exits 0 when nothing matches — so each
  logged "tests passed" while running nothing. The phases are archived,
  the flags log `ARCHIVED`, and `tests/test_no_dead_code.py` fails if
  one is imported again.
- **Every GitHub Actions run failed for three separate reasons.**
  1. `ci.yml` was **not a valid workflow**: `schedule:` and
     `workflow_dispatch:` were nested inside the `lint-pin` *job*, where
     GitHub accepts neither. The whole file was rejected, so the run
     died in 0s with "This run likely failed because of a workflow file
     issue" and no jobs. The triggers moved to the top-level `on:`
     block; the other jobs carry `if: github.event_name != 'schedule'`
     so only `lint-pin` runs on the weekly cron. `actionlint` clean.
  2. `validate_dependencies()` ran *before* argparse and demanded `llc`
     unconditionally, so `--skip llvmgen` — which never invokes `llc` —
     failed with "Missing dependency: llc". That is what broke the
     security-artifact job. The check now runs after parsing and honours
     the skip (which also means `--help` works on a box with no
     toolchain).
  3. The loader's `PT_SELF` anti-debug probe called
     `ptrace(PTRACE_TRACEME, 0, 0, 0)` **in the calling process**.
     TRACEME marks *the caller* traceable and makes it stop at its next
     exec or signal — so a successful probe left the payload, or the
     process that exec'd the loader, ready to stop later at a random
     point. It now reads `TracerPid` from `/proc/self/status`, which
     answers the same question with no side effect. The companion
     fork-probe also blocked forever when TRACEME failed (its `waitpid`
     had no `WUNTRACED`, so a real SIGSTOP was never reported); it now
     uses `WUNTRACED`, kills the child when it cannot resume it, and the
     child exits instead of stopping when TRACEME is refused.
- **`test_rop_all_rust_tests_pass` asserted on archived code.** It
  required five passing `rop::tests` in the Rust crate; `runtime/src/rop.rs`
  is archived, so its tests went with it. Removed with a note; the live
  ROP compiler is the Python one, still covered by the tests above it.

- **The feature report said `IMPLEMENTED` for everything.**
  `scripts/classify_features.py` classified 113 of 116 features with an
  unconditional `return "IMPLEMENTED"`, and the evidence it gathered
  was no stronger than "a file with a similar name exists" — a module
  declared in `runtime/src/lib.rs` and unreachable from `init_runtime`
  counted the same as one that ran. `explicit_tests` hardcoded `True`
  for ids 1–129 and `if rid <= 69: ce = we = True` hardcoded 69 more,
  so the report was a name list with a count on it. It now answers five
  separate questions per feature — `implemented`, `compiled`,
  `reachable` (a real call-graph walk, `scripts/reachability/rust_callgraph.py`),
  `enabled`, and `exercised` (from the artefact manifest the package
  step now writes, `scripts/artifacts/manifest.py`) — and the verdict
  names the gap: `GATED-OFF`, `COMPILED-UNREACHABLE`,
  `ENABLED-UNEXERCISED`, or `LIVE (unverified)`. `LIVE` requires all
  five. See docs/archive/AUDIT-HISTORY.md (AUDIT-2026-10-20 section) §8.2d.

- **A string literal as a comparison operand could not be compiled, and
  failed with a message that named neither the string nor the cause.**
  `if __name__ == "__main__":` produces `%926 = eq ptr "__main__", %925`,
  and LLVM has no bare string value, so `llc` failed with `expected
  value token`. Interning the literal as `@.str.N` would be silently
  wrong — nothing interned, and this IR models a string as an i32
  handle, not a pointer, so pointer comparison is always false. The
  parser now rejects it where the cause is visible, and names the fix
  (a runtime comparison helper, emitted from `irgen`). The real fix is
  **not done** and is recorded in §8.2d.i.

- **Editing the artifact's self-check disabled it.** The check excluded
  the lines it hashes by a MARKER string — and the marker's own line was
  excluded from the hash too, so editing the marker was invisible to
  the check. And an exception inside the check was logged and ignored,
  so breaking the check's own code (a `NameError`, a damaged Merkle
  helper) turned the anti-tamper control off: the artifact carried on
  and exited 0. A scan of ~6900 byte positions across three builds
  found 12 offsets that were not caught — every one of them in the
  check's own code. The excluded lines are now identified by their
  VALUES, the check's code is hashed like everything else, a check that
  cannot run fails the artifact, and the build verifies that the two
  filters select the same lines.
- **The artifact bundler extracted with no confinement.**
  `verify_bundle` unpacked a bundle with a bare `extractall`, so a
  member named `../x` could write outside the extraction directory —
  the same ZipSlip family the build-farm paths were fixed for, in a
  file the test missed because the test only scanned one module. The
  check now lives in one shared module
  (`obfuscator/core/archive_safety.py`) and the test scans the whole
  tree.
- **The build spawned workers with `fork`.** Forking a multi-threaded
  process is deprecated (Python 3.12+ warns) and can deadlock in the
  child, and Python 3.14 changes the default on Linux. The distributed
  modules now spawn with "spawn" explicitly.
- **The test suite had warnings.** All of them are gone: the
  `tarfile` extraction without an explicit filter (a behaviour change
  in Python 3.14, not just noise), `datetime.utcnow()`, and the
  deprecated `pkg_resources` import.
- **The FHE/ORAM C backend could never load.** The loader looks for
  `FHE_new` and `ORAM_new` in `nixon_core.so` — symbols that exist
  nowhere in `native/`. The loader therefore always took its
  pure-Python fallback, where `encrypt_batch`/`dec_batch` are no-ops:
  the FHE bootstrap verified nothing while the build reported FHE and
  ORAM as enabled. The library is now built next to the artifact
  (where the loader looks), and the build reports which of the
  loader's symbols the library actually exports, so an unimplemented
  backend is not passed off as working.
- **The FHE/ORAM C backend is implemented.** The C core now provides
  the loader's ABI (`FHE_new`, `FHE_encrypt_batch`, `FHE_add_batch`,
  `FHE_dec_batch`, `FHE_free_array`, `ORAM_new`, `ORAM_access`) with a
  real additively-homomorphic scheme — a one-time pad over GF(2)^31
  whose per-slot mask comes from a per-handle secret and nonce, with
  the mask level carried in the top bit of each word. The ORAM is a
  real layout-hiding store: a random physical slot per logical one,
  re-randomised after every write. The Python fallback implements the
  *same* scheme, so it is no longer a no-op. The loader's bootstrap
  now encrypts, adds two ciphertexts, decrypts and **compares the
  result against the expected plaintext** — and rejects a round-trip
  that returns the plaintext unchanged, which is what the old no-op
  would have done. Stated plainly: the scheme is not IND-CPA and is
  malleable by construction (that is what homomorphic addition means);
  it is a self-test vehicle, not a confidentiality claim — the
  payload's confidentiality rests on the XOR plus the HMAC.
- **Nineteen tests skipped in CI.** They need a compiled artefact —
  the C shared libraries, the Rust relay, the microjit shared object —
  and each skips itself when the artefact is absent. CI built those
  artefacts *after* the tests, so CI skipped all nineteen too, and a
  skipped test proves nothing. The artefacts are now built first, and
  `NIXON_REQUIRE_ARTEFACTS=1` turns a missing artefact into a failed
  build rather than a quiet skip. The suite's skips are down to four,
  all of them deliberate (a retired C simulation, a Cython block that
  is not Python, the 3.14 goldens that run on the 3.14 CI leg, and a
  platform-conditional `mprotect` case).

- **The native build path did not build.** It was recorded as an
  environmental limitation because it failed identically on the
  unmodified tree. It was not environmental: twenty-two defects in the
  IR → LLVM path, each hiding the next. The right shift (`shr`) and the
  pointer arithmetic (`gep`) were not lowered — and an instruction the
  lowering did not recognise was emitted as a **comment**, so its
  result stayed undefined; the GEP dropped its indices, computing the
  wrong address; a constant captured by a nested function resolved to
  `0`, so `x & _nx_M` compiled to `x & 0`; the IR carries pointers as
  `i32` and the GEP did not convert the base; LLVM requires unnamed
  values to be numbered consecutively and the IR numbering has gaps;
  the comparison opcodes were not lowered and the tokenizer split
  string constants containing spaces; a float constant in an integer
  operation is not valid LLVM; a call with no arguments lost its
  parentheses; a `try` block was dropped whole; the boolean operators
  produced a block with no terminator and the wrong short-circuit
  value; the dead-code pass deleted values a phi still reads; and the
  OLLVM passes broke the module they obfuscated (the BCF pass failed
  on roughly half its runs). The lowering now **fails loudly** on an
  instruction it does not recognise instead of dropping it, the IR
  generator resolves closures, imports, module-level bindings and
  literals instead of turning them into zeros, and it **fails** on a
  name it cannot represent rather than shipping a zero. The
  encryption stage runs the `encrypt` package CLI (the script form
  could never work — it uses a relative import), and
  `scripts/build.py` completes the native path and produces a valid
  ELF object.
- **Every verifier of an artifact was also a forger.** The artifact
  sidecar was signed with one shared HMAC key, so any verifier that
  held the key could mint a sidecar for any farm id. The farm now
  holds an **Ed25519 private key** and the operator pins the farm's
  **public** key: a verifier can check an artifact and cannot mint
  one. A sidecar signed by an unpinned key is rejected at the download
  gate, and the farm identity is the pinned key rather than a claimed
  string. The HMAC path is unchanged and still verifies.
- **The environment snapshot could hang the build.**
  `platform.processor()` and `platform.machine()` each run an untimed
  `uname` subprocess; one of them blocked a build for five minutes
  under load. The snapshot reads `os.uname()` instead.

- **The loader CLI dropped 14 of its own flags.** It built a second
  `argparse.Namespace` and passed that to the build instead of the
  parsed one, so any field the copy forgot fell back to its default.
  hwid, access trial=7d, vm-threshold, access kod, access hostguard,
  `access hwid-lock`, `access driver-check`, `no-split-bootstrap`,
  `exclude integrity.snapshot`, `exclude integrity.stdlib-audit`, `access name-gate`, `--lowering`,
  `--rename-internal` and `exclude integrity.audit-hook` were accepted, echoed
  in `--help`, and did nothing.
- **`scripts/build.py` accepted 11 loader-only flags and ignored them.**
  It compiles a native binary and emits no hybrid loader, so they
  cannot apply there; it now says so, and points at the loader CLI.
- **The build could hang.** `trigger_and_wait` polled forever, 15 of
  its `requests` calls had no timeout, and `download_artifacts` parsed
  an error page as an artifact list.
- **A rate limit was reported as a broken farm.** `Retry-After` and
  `X-RateLimit-Reset` are now honoured.
- **Concurrent builds clobbered each other.** `atomic_write` used a
  fixed temp-file name.
- **A zip member could escape the extraction directory** on two of the
  three paths that extract one. All three now share one confinement
  helper.
- **The build configuration was not in the repository.**
  `config/default.json` gates every Phase 2 protection; a fresh clone
  built a weaker artifact without it.
- **The lint gate was unpinned**, so a ruff release could turn a green
  tree red with no change to the code.
- **`z3` was a hard import** in 13 modules, making the build CLI
  unimportable without a proof-only dependency.
- **The expire path was dead** (now `--access expire=`): a module-level import had been
  removed, and the `except` around it swallowed the `NameError` and
  reported "Bad expire date" for every date.
- **The CLI's usage message raised `NameError`** instead of printing
  the usage, because a star import cannot bring `_console` across.

### Fixed

- **A tampered artifact looked like a successful one.** The loader's
  self-integrity check computed a Merkle root and an HMAC over its own
  bytes and then discarded both verdicts; the build filled the anchors
  after the string table had turned them into lookups, so the runtime
  compared the root against a placeholder and the check never matched.
  A byte flipped in the artifact made it run nothing, print nothing and
  **exit 0**. The anchors now stay plain literals, the check runs
  before the state machine, and a mismatch exits 137.
- **A payload that crashed was swallowed.** The importer retried it and
  then discarded the failure, so a broken artifact exited 0. It now
  fails closed, as does the loader's state machine.
- **`access kod` armed nothing.** The flag only wrote a marker; the kill
  needed `NIXON_KOD` in the *target's* environment, so the flag's help
  text was false. The arming is now baked into the loader.
- **The watermark gate was unreachable** from any CLI, while the threat
  model promoted the row to ENVIRONMENT_VALIDATED. It is now reachable
  (`--watermark MSG` on the loader CLI).
- **The hostguard snippet was emitted but never called**, so it checked
  nothing. The loader now binds the host and verifies the builtins are
  unpatched before running the payload.
- **The split-bootstrap (Shamir) key was reconstructed and then
  ignored** — the payload was decrypted with the direct key. It is now
  the key that decrypts the payload.
- **The plaintext-dump debug aid shipped in every release artifact.**
  It is now a build-time opt-in (`--debug-dump-raw`); a normal artifact
  has no such capability.
- **The hybrid loader's gates ran after the payload.** Every gate was
  emitted after the payload entry point, so a trial-expired artifact
  ran its payload and only then died. The entry point is now last.

- **A tamper that disabled the entry point left the artifact exiting
  0.** The loader's integrity check and its "the payload must have
  run" check lived inside functions, so a tamper that broke the
  `__main__` block skipped both. They are now at module level,
  outside that block.
- **The payload was not authenticated.** The loader XOR-encrypts the
  payload and had no MAC over it, so a byte flipped in the payload
  region corrupted the payload silently: the loader ran, the payload
  was garbage, and the artifact exited 0. The build now computes an
  HMAC over the payload and the loader verifies it before extracting
  anything.
- **The loader's environment detections could not be gates.** The
  anti-sandbox, anti-emulator, anti-debug-frame, geo-fence and
  licence checks only perturbed the loader's hash chain. They are now
  armable with the now-retired `--strict-detections` spelling, which makes a detection terminate
  the artifact.
- **The 11 loader-only flags on `scripts/build.py` were accepted and
  silently ignored.** They now fail loudly, with a pointer to the
  loader CLI that arms them.
- **The artifact sidecar had no farm identity and no replay window.**
  The signed metadata now carries the producing `farm` (pinned on
  download) and `issued_at`/`expires_at` (`NIXON_ARTIFACT_TTL`, default
  30 days); both are covered by the MAC.
- **A failed build left its staging file in the repository root.** It
  now goes to the build directory.

### Changed

- **The core package no longer uses `from .mod import *`.** The
  imports are spelled out, so F403 and F405 are enforced. The
  conversion found a dead `return` referencing two names nobody had
  ever defined.
- **The lint rule set is the whole pyflakes family** (`select =
  ["F"]`), which the tree satisfies. The other families (pycodestyle,
  bugbear, pyupgrade) are style migrations rather than fixes, and are
  recorded as deliberately out of scope in `ruff.toml`.
- **A scheduled CI job reports when a newer ruff exists**, so the pin
  cannot go stale unnoticed.
- **Dependencies are hash-pinned.** `requirements.lock` pins all 23
  artefacts -- the full transitive closure -- with their SHA-256, and
  CI installs with `--require-hashes`.
- **The payload ships as N sealed sections by default**, so the whole
  encrypted payload is never resident in one buffer. `--no-section-split`
  is the escape hatch.
- **`--opt-level` applies to the loader build** too, so all three CLIs
  resolve a protection level the same way.
- `--watermark` on the loader CLI was briefly split from the HWID lock
  (now `--access lock-hwid=`); the old
  spelling still works and says that it is deprecated.

### Added

- CI builds a payload, **runs** the artifact, and asserts its output --
  on every supported Python version.
- `docs/CHANGELOG.md` (this file).
- A runtime check that every global read in the live tree resolves, and
  an audit that lists what a commit removed and which removals dropped a
  call.

## 2.0.0

The current release. What it contains is documented in the audit
reports rather than here, because the reports are dated snapshots and
this file is a summary:

- **Loader gates**: verified TLS for the emitted key fetch (system
  trust store plus an operator CA via `--tls-ca-bundle`; verification is
  never disabled), HWID lock, trial period, kill-on-detect, the
  frozen-stdlib snapshot gate, the stdlib function-audit gate, the
  audit-hook plant detector, the read-only BYOVD driver gate, and the
  kill ladder.
- **Sealed section streaming** (`no-section-split` / `--section-count`):
  the payload ships as N independently sealed sections, so no single
  buffer holds the whole encrypted payload. Opt-in.
- **Enforceable lint gate**: `make lint` runs ruff (pinned) and a
  runtime undefined-global check over the live tree.
- **Explicit log redirect**: importing the package no longer creates or
  truncates a file in the caller's working directory.
- **End-to-end gates**: CI builds a payload, RUNS the artifact, and
  asserts its output — on every supported Python version.

### 2.0.0 — security fixes

- The adversarial prompt-injection pass rewrote the emitted ChaCha20
  seal literals, so roughly 80% of default builds produced an artifact
  that died at import with `ValueError: bad string seal`.
- `MemoryGuard` leaked `mlockall(MCL_FUTURE)`: a second monitored call
  locked the process permanently, capping every later page fault at
  `RLIMIT_MEMLOCK`.
- The trial-state file was followed through a symlink (fail-open). It
  is now opened `O_NOFOLLOW` and fails closed, in both the build-time
  helper and the emitted gate.
- The emitted loader compared MACs with `==` instead of
  `hmac.compare_digest`, and ran its self-delete through `shell=True`
  with an interpolated path.
- The emitted loader wrote the **decrypted payload** to a hardcoded
  absolute path at runtime.
- The emitted key fetch used `ssl._create_unverified_context()`.

## Hardened by default, and the counter-REA port

**The retired `--strict-detections` spelling is no longer opt-in history:**
since `1649dc0` strict detection became the default and the retired `--fast`
spelling selected the reduced posture; a plain build is the protected one.
Any earlier note in this file describing it as an opt-in arming flag is
stale. Both spellings were later retired outright when the reduced posture
was deleted (strict detection is unconditional), so no CLI accepts them any
more.

**Counter-REA shields** (`obfuscator/anti_rea.py`, ported from
[BLA](https://github.com/qybaihe/bla)) are on by default: architecture-mirage
chaff, canary credentials and URL parser differentials, evidence-contract
poison, a decoy call graph woven into real functions, a BPE token amplifier,
shadow business logic, an aliasing illusion, crash-trace decoys and diagnostic
rabbit holes. Classifier-directed bait layers are on by default and disabled
with `exclude-rea`, `exclude-rea-compliance`, `exclude-rea-cognitive`
or `exclude-rea-bio`.

### External audit remediation (2026-12-22)

- Paper revised to address external cybersecurity audit: abstract/conclusion
  F-1 pairing, P2 generation-scope table, TOTP non-independence, F-1
  public-key/signature terminology, NXAE2 AAD/parser inventory table, nonce
  quantitative bound and lifecycle caveats, differential-vs-independent
  implementation wording, expanded performance statistics, 15-capture v2
  memory sweep, validator 13-to-15 reconciliation table, source-plus-seed
  threat analysis, split baseline/Stage-3 Figure 1, source-free Figure 3
  series, Figure 4 visual emphasis, Table 7 validity/submitted columns,
  Table 8 independent-review column/source-commit provenance, Table 5
  rounding note, reference notes Collberg/article-number corrections, and
  updated journal strategy (JCS primary, C&S/JISA alternatives, TDSC later).
- Evidence/tools updated: `paper/artifact/validator_revalidation_summary.json`
  reconciliation fields, `paper/artifact/claim_evidence_matrix.json` C11/C14,
  `docs/evidence/crypto_profile_v2/performance.json` (warm-up, repeats,
  p95/p99/stdev/CI, 5-run startup), `docs/evidence/crypto_profile_v2/memory_capture_summary.json`
  (15 captures), `scripts/benchmark/bench_crypto_profile_v2.py`,
  `paper/figures/make_figures.py`.
- Rebuilt PDF: 52 pages, 51 bibliography entries, 11 numbered tables, 4
  figures, 0 overfull/undefined references/citations, 199-word abstract,
  SHA-256 `7f2d98066f5d1d8e2a8c60b5ea1a56c9443086d301f155a4fca45301b04572d5`.
- Unperformed external items remain explicitly disclosed: independent
  cryptographic review, independent adjudication/reproduction, full v2
  AI-attacker matrix, second model lane, matched unprotected control, full
  post-remediation rerun.


### Second external audit remediation (2026-12-22)

- Corrected benchmark CI to two-sided 95% Student's t (normal approximation
  retained for comparison only), labelled p95/p99 as descriptive nearest-rank
  statistics at small n, added 30-repeat run (15 for 1 MiB) and three
  independent process-session medians (`performance_sessions.json`), and
  labelled NXS1 as unauthenticated comparison.
- Added independent-process and forked-child nonce tests; seed-use ledger now
  file-locks concurrent builders and refuses same-artifact/same-seed rebuild
  unless `NIXON_REPRODUCIBLE=1`; docs keep q(q-1)/2^97 bound and disclaim
  global/snapshot uniqueness.
- Added HKDF factor entropy/assumption table (`tab:v2factors`), section-layer
  security-boundary analysis (`docs/CRYPTO_V2_SECTION_SECURITY.md`,
  `tab:v2boundaries`, six negative boundary tests), evidence independence/
  assurance table (`tab:assurance`), conclusion non-constant-time caveat, and
  memory-scan/production-representativeness limitations.
- Added pending external records outside the historical 54-file bundle:
  `docs/EXTERNAL_SECURITY_REVIEW.md`, `docs/INDEPENDENT_REPRODUCTION.md`,
  `docs/CRYPTO_V2_PRODUCTION_BENCHMARK.md`,
  `docs/evidence/external_validation/` (pending adjudication and v2 campaign
  staging). No independent review/reproduction/AI campaign is claimed.
- Rebuilt PDF: 55 pages, 51 bibliography entries, 14 numbered tables, 4
  figures, 0 overfull/undefined references/citations, 199-word abstract,
  SHA-256 `23b3608c0202a75e745dce4d47899b729fcf70959905425282bebab16fed97f1`.


### Third external audit remediation (2026-12-22)

- Renamed benchmark interval to `ci95_mean_halfwidth_s` with
  `ci95_estimand=mean`; added separate percentile-bootstrap 95% median
  intervals; documented exact t lookup df<=30/Cornish-Fisher df>30 and
  within-process correlation; reran benchmark (`--repeats 30`).
- Reframed paper implementation section as supplementary authenticated-envelope
  engineering evidence (not G2-evaluated), neutralized recurring branding,
  fixed related-work citation duplication/spacing, shortened intro feature
  list, replaced "premier" wording, separated median/p95/mean-CI statistics.
- Expanded section-boundary tests to 13 (including seven emitted-loader
  integration tests) and updated claim matrix/docs.
- Rebuilt PDF: 55 pages, 51 bibliography entries, 14 numbered tables, 4
  figures, 0 overfull/undefined, 199-word abstract, SHA-256
  `23b3608c0202a75e745dce4d47899b729fcf70959905425282bebab16fed97f1`.


### Fourth external audit remediation (2026-12-22)

- Moved detailed authenticated-envelope implementation/performance/factor/
  section-boundary material from Results II into Appendix `app:v2`; main
  Discussion retains only a short scope-setting paragraph.
- Expanded section-boundary tests to 15 (same-key emitted-loader substitution,
  specific failure-class assertions, production self-check control/mutation
  with normal integrity checks enabled).
- Removed awkward flag-overlap wording; added +/-/yes legend to related-work
  table; updated docs/claim matrix/hashes/desktop bundle.
- Rebuilt PDF: 55 pages, 51 bibliography entries, 14 numbered tables, 4
  figures, 0 overfull/undefined, 199-word abstract, SHA-256
  `23b3608c0202a75e745dce4d47899b729fcf70959905425282bebab16fed97f1`.


### Fifth external audit remediation (2026-12-22)

- Added re-stamped production-integrity-valid section-authentication tests:
  mutate section pack, legitimately recompute outer self-check, verify outer
  self-check passes, loader's section-stream path is entered (runtime path
  marker), and section layer rejects before payload execution; expanded
  section-boundary suite to 22 tests (6 direct + 16 emitted-loader integration).
- Added automated documentation-consistency guard for test counts/status;
  updated stale counts in audit/review/test docs; refreshed top-level
  `paper/REVIEW.md` date/status to NOT publication-ready with pending external
  blockers.
- Rebuilt PDF: 55 pages, 51 bibliography entries, 14 numbered tables, 4
  figures, 0 overfull/undefined, 199-word abstract, SHA-256
  `23b3608c0202a75e745dce4d47899b729fcf70959905425282bebab16fed97f1`.
