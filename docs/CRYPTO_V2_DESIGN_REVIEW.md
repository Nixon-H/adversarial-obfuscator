# Internal Adversarial Design Review — `nx-crypto-v2` (Phase C)

**Status:** internal adversarial review performed before/alongside
implementation; independent external cryptographic review NOT performed.
Reviewers are the same party as the implementer; this record is not evidence
of independent security validation.

## 1. Review method

The design was attacked along the required axes: key derivation, AEAD
construction, AAD/context, envelope parsing, nonce policy, profile selection
and downgrade, key lifecycle/memory, metadata authenticity, compatibility,
performance, and threat-model wording. Findings that changed the design are
recorded as **resolved**; accepted residual risks are recorded as
**limitation** and reflected in the threat model and caveats.

## 2. Findings and resolutions

| # | Adversarial question / weakness | Decision / resolution |
|---|---|---|
| D1 | Could plaintext-derived deterministic nonces be reused from NXS1? | Rejected for v2. Production seals use fresh `secrets.token_bytes(12)`. Explicit nonce is low-level test-only; production root helper has no nonce parameter. Rebuild rotates key/nonce; seeded builds get deterministic key material but fresh random nonces (non-bit-reproducible, documented). |
| D2 | Is context only a nonce input (historical NXS1 weakness)? | Fixed. Canonical context is in envelope header and authenticated as AAD, checked against loader expected context, and included in HKDF-Expand info. Header rewrite/context/portable substitution tests reject. |
| D3 | Could a v2 artifact downgrade to NXS1 or fallback after auth failure? | Fixed for NXS1: legacy `_xor_decrypt` body is replaced with a fail-closed stub and no NXS1 decoder is emitted. Native-only has no fallback and exits 78 on failure; `--package native` retains its existing section/fallback layer keyed from the v2 root PRK (NXAE2 envelope for non-section fallback), and CI bypass is disabled for v2. Tests pin no-NXS1 and error behavior. |
| D4 | Could purpose keys be reused across payload, metadata, builds, platforms? | Fixed. Root PRK -> HKDF-Expand with explicit purpose/context labels; separate keys for `native-payload` and `artifact-metadata`, per-platform context; tests compare four derived keys distinct. Build id in root salt and context; platform/build/profile in info/AAD. |
| D5 | Is simply concatenating secrets and hashing used? | Fixed/no. Successive HKDF-Extract calls fold length-framed factors with fixed labels; raw key enters first extract; public metadata only in salt/info. Not a bare hash concat. |
| D6 | Are public build id/customer salt being misrepresented as secrets? | No. Build id and customer-salt digest are documented as public domain-separation context; confidentiality relies on secret factors. Loader needs runtime factors. |
| D7 | Is the pure-Python RFC 8439 runtime acceptable? | Evaluated explicitly. Build uses maintained `cryptography`; runtime must be stdlib-only, so it reuses the canonical in-tree pure-Python RFC 8439 source verbatim (not a new fork) and cross-checks against `cryptography` and independent `encrypt/` implementation + RFC vectors. Accepted limitation: no constant-time side-channel claim; vetted native runtime dependency recommended for future deployment. |
| D8 | Does tag get checked before any plaintext is released? | Yes. v2 open computes Poly1305 over header(AAD)||ciphertext and `compare_digest(tag)` before decrypt loop; parser rejects malformed shapes first; no plaintext returned on failure. |
| D9 | Could parser be confused by length/trailing/version/flags/oversize? | Fixed: first 30 bytes fixed layout, exact total length check, `ctx_len` 1..1024, `ciphertext_len <= (2^32-2)*64`, magic/version/kdf/aead/flags exact, context printable ASCII/UTF-8, no auto-detect fallback, no trailing bytes; negative tests cover all. |
| D10 | Could cross-artifact / cross-platform / cross-profile substitution work? | Context mismatch check + key mismatch + AAD; v2 rejects NXS1; context map per platform embedded; tests swap envelopes/contexts. |
| D11 | AAD missing ciphertext length or profile identifiers? | Header includes magic/version/kdf/aead/flags/nonce/ctx_len/ct_len/context; entire header is AAD. Profile/format names bound in context and HKDF info. |
| D12 | Key material could leak via logs/errors/manifests? | Keys never logged/manifested; manifest stores public context, nonce, sizes/hash, MAC (not key). Exception messages omit key/secret values. Tests assert pin/shard values absent from generated loader source. |
| D13 | Missing/weak runtime factors could silently produce a legacy-like fallback key? | Pin/shards validate strict formats at build and runtime; wrong/missing factors derive different HKDF PRK -> tag failure or explicit ValueError. Licence-bound missing material yields wrong factor -> auth failure. |
| D14 | Metadata could be tampered without detection? | Manifest `crypto` metadata includes keyed `metadata_mac` under distinct purpose key; manifests can be Ed25519 signed by existing path; profile/fields are also in artifact loader and authenticated context. Note metadata MAC is only verifiable with build secret; existing manifest signature/trust anchor remains the public verification mechanism. |
| D15 | Key memory exposure from historical G2 still present? | Partially narrowed, not eliminated. v2 keeps root PRK in mutable bytearray, derives purpose key late, wipes purpose key in `finally`, wipes root before memfd/dlopen, avoids full immutable plaintext copy in pure open. Measured pre-wipe captures still find raw root and purpose key bytes; post-marker capture found none in that run. Honest limitations documented; no zeroisation guarantee claimed. |
| D16 | Could historical artifacts break or hashes shift? | No historical artifact change: existing artifacts remain NXS1; internal legacy path unchanged for v1 tests/non-native builds; new native builds default to v2 with no new flag. Existing focused v1 tests pass. |
| D17 | Does seeded v2 build reuse nonce? | Random nonce is always drawn from secrets independent of build seed; explicit nonce only test-only API. Documented non-bit reproducibility. |
| D18 | Could build fail-open without `cryptography`? | No: `seal_envelope` raises RuntimeError; pipeline packing catches and fails build; no XOR fallback. |
| D19 | Replay/rollback confusion? | AEAD does not prevent valid envelope replay; document limitation and rely on existing separate rollback/provenance gates; no false anti-replay claim. |
| D20 | Side-channel claims? | No constant-time claim for pure Python; only final tag comparison uses `compare_digest`; documented under threat model/limitations. |
| D21 | Could manifest/artifact profile identification be ambiguous? | Profile id/format/KDF/AEAD fields in artifact constants, context, envelope header IDs, and manifest `crypto`; examples/tests assert. |
| D22 | Could a new flag or default change create overlap/conflict with existing flags? | No new CLI flag was added; existing `--package` flags drive selection, native builds default to v2, non-native builds keep existing path, and internal legacy path remains for historical tests. |
| D23 | Does v2 claim AI resistance? | No; no new AI benchmark run; paper explicitly distinguishes historical G2 NXS1 measurements from v2 implementation tests and states v2 has not been evaluated against AI attackers. |
| D24 | Does v2 claim independent review? | No; all docs/paper/report keep "independent cryptographic review NOT performed" until external review exists. |

## 3. Accepted residual risks

1. Client-side key ceiling / self-decrypting artifact (not solvable by crypto
   within the artifact alone).
2. Pure-Python runtime side-channel exposure; no constant-time claim.
3. CPython immutable copies and pre-wipe memory exposure; measured and
   documented.
4. Random-nonce v2 builds are not bit-reproducible; deterministic vectors
   cover reproducibility of primitives/formats.
5. No independent review or AI-attacker benchmark for v2.
6. Legacy G2 profile remains unauthenticated/malleable only for already-built
   historical artifacts and internal compatibility tests; new native builds
   use v2 by default.

## 4. Phase C exit decision

Design accepted for implementation and local verification with the above
limitations. External cryptographic review is required before representing
`nx-crypto-v2` as independently reviewed or production-certified.
