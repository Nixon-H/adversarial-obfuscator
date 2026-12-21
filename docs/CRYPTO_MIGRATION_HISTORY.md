# Cryptographic Migration History — From G2 NXS1 to `nx-crypto-v2`

**Status:** historical investigation plus implementation decision record. This
document records what existed in Git history, which production paths consumed
it, why the historical Campaign G2 native-only profile remained on NXS1 and
SHA-256 XOR masks, and what the new v2 profile changes without retrofitting
historical artifacts. Independent cryptographic review has not been performed.

## 1. Investigation method

- Read current documentation (`docs/ARCHITECTURE.md`,
  `docs/CRYPTO_REVIEW.md`, `obfuscator/lowering_DESIGN.md`,
  `THREAT_MODEL.md`, `docs/MAXIMUM_SECURITY.md`, `docs/LIMITATIONS.md`) and the
  active implementation paths (`obfuscator/core/pipeline.py`,
  `obfuscator/core/utils.py`, `obfuscator/core/artifact_aead.py`,
  `obfuscator/key_emit.py`, `scripts/binding/crypto_binding.py`,
  `scripts/binding/chain_bootstrap.py`, `encrypt/`).
- Inspected local Git history (`git show`, `git log -S`, commit messages) and
  the GitHub API commit search for the repository, including the specific
  commits listed below.
- Checked local and remote branches/PRs (including Devin branches/PRs) for
  cryptographic payload migration work; none was found.

## 2. Historical commit record

| Commit | What it addressed | Construction implemented | Production connection | Why retained / abandoned / changed | Compatibility implication |
|---|---|---|---|---|---|
| `139a78f4` | Added authenticated-envelope helper for tooling | AES-256-GCM `seal_aead`/`open_aead`, AAD, envelope nonce, key separation | **Tooling only**, not the artifact loader path; commit noted loader is stdlib-only and AEAD helper unavailable there | Later removed as zero-consumer dead code | Never part of G2 payload artifacts |
| `a19e15dc` | Replaced repeating-key `fast_xor_bytes` for native blobs after known ELF-header key recovery | NXS1: magic `NXS1 ‖ 16-byte nonce ‖ SHA-256 counter-mode XOR`; nonce from key/context/plaintext digest | **Yes** — active native-blob envelope on G2 `absolute-native-only` | Commit described it as packing protection, not a replacement for authenticated encryption; no later commit migrated `NATIVE_BLOBS` to AEAD | Defines G2 native payload format; hashes and evidence depend on it |
| `e8e3e30f` | Removed dead AES-GCM/legacy AES-CTR/XOR cluster after audit | Deletion of `seal_aead`/`open_aead`, `encrypt_payload`, `Nixon_Enc_AES_CTR`, `Nixon_Enc_blob`, `_check_aes_ctr` | Zero production consumers at deletion | Retained only in history; docs `CRYPTO_REVIEW.md` explains deletion | No G2 artifact used these helpers |
| `09cdb22e` | Hardened standalone `encrypt/` ELF encryptor | ChaCha20-Poly1305 AEAD (RFC 8439), random 96-bit nonce, header AAD, tag-before-decrypt, key/scratch wipes, key sidecar | Standalone `encrypt/` tool; **not** pipeline G2 native payload path | Separate product path; tests `tests/test_aead_migration.py`, `test_crypto_chacha20poly1305.py` | Independent from G2 artifact format |
| `3715708b` (and related X7 work) | Migrated artifact-core whole-blob seal | Pure-Python-verifiable ChaCha20-Poly1305 in `obfuscator/core/artifact_aead.py`, AAD `nixon-artifact-core-v1`, nonce beside key, tag verified before decompression, no fallback | Active for **artifact-core / other / non-hybrid packaging**; **inactive** in G2 `absolute-native-only` | Did not modify `NATIVE_BLOBS` native blob sealing in `pipeline.py`; `lowering_DESIGN.md` documents layers separately | G2 native-only result unchanged; `artifact_aead.py` tests remain separate |
| `4c26b260` | Extended NXS1 to JIT template encryption (later work) | NXS1 stream envelope for JIT templates | Related NXS1 path, not G2 native payload AEAD | NXS1 still unauthenticated | Not relevant to native-only blob format |
| `f6d81fc2` | Fixed `scripts/binding/crypto_binding.py` HKDF | Previous `hkdf_expand` was a single truncated HMAC; replaced with real RFC 5869 HKDF-Expand (counter byte + block chaining, RFC Test Case 2 vector) | Fragment binding / chain / watermark / encrypt-container paths | Used by binding/watermark/chain, **not** `key_emit.py` payload mask schedule | Existing binding paths retain compatibility; did not change G2 payload key |
| `dbd3d906` | Runtime crypto-binding chain consumer | HKDF-derived chain secret from artifact self-digest | Experimental/research binding path | Not wired into G2 native payload key derivation | Does not alter G2 artifacts |
| Subsequent `key_emit.py`/`pipeline.py` commits (`5a71d651`, `d606a35c`, `12b70ec7`, `a8c5cc17`, `595acc11`, `fac126f5`, etc.) | Pin commitment, release pin key binding, operator shards, customer/licence masks, audit documentation | SHA-256 prefix/XOR mask compositions (`nx-customer:`, `nx-operator-blob:`, `nx-release-pin:`, unprefixed build-id term) | **Yes** — active G2 effective-key composition | Kept legacy-compatible because historical artifact hashes and offline reproductions depend on exact key derivation; paper discloses heuristic nature | G2 artifacts remain byte-for-byte compatible |
| Zeroization / plaintext-lifetime fixes (`21d35cc7`, `dc90350b`, `a1460ac4`, `199130f9`, `218606fd`, `40f4c76a`, `e4eb343b`, etc.) | Shorten plaintext windows, wipe mutable buffers, mlock, key-wipe discipline | `_nx_wipe` / ctypes.memset, mutable bytearrays, `_nx_zeroize_key_material`, memfd instead of temp file | Partial — active loader wipes after decrypt; memory captures still found raw effective-key bytes in pre-wipe worker region | New v2 profile adds earlier purpose-key wipe and late purpose-key derivation; does not claim CPython immutable-copy erasure | Historical wipe-residue claim corrected in paper/C9 |

### Current active path map (before v2 work)

| Path | Construction | Active in G2 native-only? |
|---|---|---|
| `obfuscator/core/utils.py::stream_xor_envelope/open` | NXS1 SHA-256 counter-mode XOR, 16-byte digest-derived nonce, no MAC | **Yes** |
| `obfuscator/key_emit.py` | SHA-256 XOR masks for build id, customer/licence salt, operator shard transcript, release pin; base64 XOR shares | **Yes** |
| `obfuscator/core/artifact_aead.py` | ChaCha20-Poly1305 over LZMA core; AAD `nixon-artifact-core-v1`; stdlib pure-Python verifier | **No** (other/non-hybrid packaging) |
| `encrypt/chacha20poly1305.py` / `encrypt/stub.py` | ChaCha20-Poly1305 standalone ELF self-decrypting stub | **No** (standalone `encrypt/`) |
| `scripts/binding/crypto_binding.py` | RFC 5869 HKDF-Expand for fragment binding/chain/watermark | **No** (separate binding subsystem) |
| `obfuscator/chacha20.py` + `string_crypto.py` | ChaCha20 + HMAC-SHA256 string literal encryption | Different layer |
| `obfuscator/section_split.py` | Per-section AES/CTR-equivalent stream + HMAC-SHA256 tags | Inactive in G2 native-only |
| `obfuscator/core/pipeline.py` native blob sealing | Calls `stream_xor_envelope` with effective key | **Yes** |
| `obfuscator/core/pipeline.py` artifact-core sealing | Calls `seal_core_payload` (ChaCha20-Poly1305) | Separate core path |

## 3. Why G2 native-only remained on NXS1 despite AEAD/HKDF in history

1. **Layer separation, not one crypto stack.** X7 migrated the artifact-core
   blob; `09cdb22e` migrated the standalone `encrypt/` stub; neither changed
   `NATIVE_BLOBS` in `generate_hybrid_loader_script`, which used NXS1 from
   `a19e15dc`. `obfuscator/lowering_DESIGN.md` explicitly describes strings,
   blobs, and artifact core as separate layered ciphers and says not to swap
   them.
2. **Loader must remain stdlib-only.** The historical AES-256-GCM helper in
   `139a78f4` was tooling-only for exactly this reason. The artifact-core
   AEAD solved the runtime constraint by embedding a pure-Python RFC 8439
   decryptor, but that implementation was never connected to the native blob
   envelope.
3. **Key derivation compatibility.** Historical G2 artifact hashes and
   offline reproductions depend on the exact SHA-256 XOR mask composition in
   `key_emit.py`. Replacing it silently would have invalidated historical
   evidence. The paper already disclosed the mask construction as heuristic
   and flagged HKDF as preferable for a future profile.
4. **NXS1 was a prior vulnerability fix with a deliberately bounded claim.**
   It replaced repeating-key XOR after known-ELF-header recovery, but commit
   and documentation explicitly call it packing protection, not authenticated
   encryption. Its nonce derivation is deterministic and context is not
   verified on open; those properties were documented rather than silently
   treated as AEAD.
5. **Test scope was narrow.** Existing tests validated round-trip,
   determinism and rejection of malformed shapes, but not AEAD security;
   `test_stream_xor_nxs1.py` explicitly asserts malleability and
   cross-context substitution. Passing those tests did not imply the active
   profile authenticated ciphertext.
6. **Devin branches/PRs were unrelated.** PR #31
   (`devin/1797554724-shard-lane-build-cost`) concerns build cost/shard/LLVM
   preservation; PR #15 (closed) was security-alert triage (TLS pin, proxy log
   scrubbing, Rust test fixtures). No Devin branch implemented HKDF/AEAD
   payload migration.

## 4. v2 migration decision

The new profile is built-in for new native builds (no new CLI flag;
canonical id `nx-crypto-v2`), selected automatically from the existing
`--package native` / `--package native-only` flags:

- Build and runtime use an HKDF-SHA256 extract-and-expand schedule over the
  same secret-factor roles (raw per-build key, licence material, operator
  seal/table shards, release pin), with length-framed factors and explicit
  labels.
- Native payloads are sealed with ChaCha20-Poly1305 using fresh 96-bit random
  nonces; the full NXAE v2 header and canonical context are authenticated as
  AAD and bound in HKDF info.
- The v2 loader accepts only `NXAE2` envelopes for the native payload,
  verifies the tag before releasing plaintext, wipes the purpose key in a
  `finally` block, removes the legacy NXS1 decoder body (fail-closed stub),
  and exits fatal (78) on failure; native-only has no fallback and native
  package keeps its existing section/fallback layer keyed from the v2 root
  PRK.
- Historical `nx-g2-nxs1-v1` artifacts and benchmark evidence remain valid;
  the legacy code path remains internal for compatibility tests/non-native
  packaging.

## 5. Compatibility record

- Historical G2 artifacts remain `nx-g2-nxs1-v1`; internal legacy generator
  tests (`test_key_emit`, `test_operator_blob_key`, `test_stream_xor_nxs1`,
  `test_memory_lifetime`, `test_native_path_live`, etc.) continue to pass; no
  historical artifact was modified. New native builds default to v2.
- v2 artifacts are distinguishable by profile id, envelope magic, manifest
  `crypto` record, and loader constants. Cross-profile envelopes are rejected
  (tests in `tests/test_crypto_profile_v2.py`).
- A reproducible v2 example and a default-profile example were built and
  executed locally; see `docs/CRYPTO_V2_TEST_REPORT.md` and
  `docs/evidence/crypto_profile_v2/example_build.json`.

## 6. Unresolved historical issues carried forward

- No independent cryptographic review of either NXS1 or v2.
- The client-side key ceiling remains: an artifact holder with all runtime
  secrets can reconstruct the payload key and plaintext.
- Pre-wipe memory captures still find raw key bytes in the v2 profile;
  see `docs/CRYPTO_V2_MEMORY_FORENSICS.md`. The profile narrows and documents
  the window but does not guarantee zeroisation of CPython immutable objects.
- Historical G2 results remain NXS1 measurements; v2 has not been evaluated
  against AI attackers.
