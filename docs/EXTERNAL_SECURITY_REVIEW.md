# External Security Review Record — NXS1 (Campaign G2 evaluated construction) and `nx-crypto-v2`/NXAE2

**Status: NOT PERFORMED / PENDING.** No independent reviewer has been
commissioned, no signed or attributable review report exists, and no findings
or sign-off are recorded here. This file is a readiness/tracking record only;
it must not be cited as independent validation until completed and signed by
an external reviewer.

## Scope to review (immutable source revision)

- Branch/commit under review: `crypto-profile-v2` (record the exact immutable
  commit SHA at review start; current branch head is recorded in the
  repository release provenance and audit response).
- Files in scope:
  - `obfuscator/core/crypto_profile_v2.py`
  - `obfuscator/core/artifact_aead.py` (canonical RFC 8439 runtime source)
  - `obfuscator/core/pipeline.py` (v2 integration, envelope packing, loader
    emission, key lifecycle)
  - `obfuscator/build_manifest.py` (manifest `crypto` record / MAC)
  - `obfuscator/section_split.py` (separate section-layer boundary)
  - `tests/test_crypto_profile_v2.py`, `tests/fixtures/crypto_profile_v2_vectors.json`,
    `tests/test_crypto_v2_section_boundary.py`
  - memory-evidence tooling: `scripts/analyze_crypto_v2_memory_context.py`,
    `scripts/cpython_allocator_residue_probe.py`,
    `scripts/analyze_cpython_allocator_residue.py`,
    `tests/test_memory_context_scanner.py`,
    `tests/test_cpython_allocator_residue.py`
  - `docs/CRYPTO_ARCHITECTURE_V2.md`, `docs/CRYPTO_ENVELOPE_V2.md`,
    `docs/CRYPTO_KEY_LIFECYCLE_V2.md`, `docs/CRYPTO_THREAT_MODEL_V2.md`,
    `docs/CRYPTO_V2_SECTION_SECURITY.md`, `docs/CRYPTO_V2_MEMORY_FORENSICS.md`
  - emitted runtime source from a built artifact (not only module source)

## NXS1 scope addition (widened 2026-12-31)

The second external audit asked for review of **both** the evaluated NXS1
stream-envelope construction and the later NXAE2 redesign; this record
previously scoped only the v2 material. The NXS1 implementation under review:
`obfuscator/core/utils.py` (`fast_xor_bytes`, `STREAM_XOR_MAGIC`,
`stream_xor_bytes` and the key/nonce derivation helpers) and the envelope
packing/consumption paths in `obfuscator/core/pipeline.py` (`_xor_decrypt`
and the loader emission). Review questions specific to NXS1:

1. Exact keystream primitive composition (hash input ordering, counter
   encoding, truncation) versus the authors' displayed characterization.
2. Digest-derived nonce construction: collision/reuse properties across
   builds, keys, plaintexts, seeded rebuilds and cross-artifact key reuse.
3. Unauthenticated malleability: where decrypted content flows on the loader
   side, what integrity checking exists before use, worst-case attacker
   outcome for in-transit bit manipulation.
4. Deterministic leakage surface (plaintext equality, prefix/length
   relationships) and the XOR key-composition input ordering/domain
   separation.
5. Whether the paper's disclosed NXS1 limitation set is complete — the
   highest-value review output is any undisclosed weakness.

## Review questions / checklist

1. ChaCha20 block construction, counter handling, block boundaries and
   keystream use.
2. Poly1305 clamping, limb/arithmetic correctness, padding and length
   encoding, and constant-time limitations in CPython big integers.
3. MAC input/AAD construction and tag-before-decrypt ordering.
4. NXAE2 parser strictness: magic/version/ids/flags, lengths, context UTF-8/
   printable checks, truncation/trailing data, context mismatch, error paths.
5. HKDF-SHA256 extract/expand composition: factor order/labels/length framing,
   absent factors, low-entropy factor guessing, independence of factors,
   public-vs-secret inputs, purpose-key separation, cross-version stability.
6. Nonce generation, uniqueness bounds, seeded rebuilds, fork/restart,
   snapshot/clone and production enforcement.
7. Mutable-buffer cleanup, immutable CPython copies, memory exposure window,
   and privileged-observer boundary.
8. Manifest metadata MAC verification/trust anchor and separation from envelope
   AEAD; section-layer boundary analysis.
9. Emitted runtime parity and any divergence from reviewed source.
10. Independent test harness using a separately maintained cryptographic
    implementation (not only first-party code paths).

## Required review output

- Written, attributable/signed report with reviewer identity and date.
- Findings classified by severity (critical/high/medium/low/informational).
- Every high/critical finding fixed or explicitly accepted with justification.
- Explicit statement of residual risks and whether the implementation is
  suitable for the claimed threat model.
- Optional independent test harness/results and exact commit inspected.

## Tracking template (to be completed by external reviewer)

| Field | Value |
|---|---|
| Reviewer / affiliation | PENDING |
| Review date | PENDING |
| Commit SHA inspected | PENDING |
| Report path / signature | PENDING |
| Critical/high findings | PENDING |
| Remediation status | PENDING |
| Reviewer sign-off | PENDING |

## Current assurance statement

All cryptographic analysis, tests and memory/performance measurements are
first-party/operator-side. AI-assisted operational experiments additionally
show bounded same-host QEMU/TCG memory-state restore reuse when VM generation
ID is absent and negative vmgenid-enabled controls with fresh restore GUIDs
(`docs/evidence/ai_assurance/vm_snapshot_nonce_extended.md`). Same-host
live-network migration/fork controls add fixed-GUID versus fresh-GUID evidence
(`docs/evidence/ai_assurance/vm_live_migration_nonce.md`), and a cross-host
KVM migration experiment adds a bounded single-variable controlled comparison
across a physical host boundary
(`docs/evidence/ai_assurance/vm_xhost_migration_nonce.md`); these do not
replace independent review or heterogeneous-hardware/hypervisor testing. See `paper/REVIEW.md`,
`docs/CRYPTO_V2_AUDIT_REPORT.md` and `paper/artifact/claim_evidence_matrix.json`
for the bounded claims actually supported.
