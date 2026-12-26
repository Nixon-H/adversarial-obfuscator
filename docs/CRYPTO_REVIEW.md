# Cryptographic Review — payload, string, and section schemes

**Status:** internal review, 2026-11-10. **Not independent.** The author of the
code and this document are the same party. It is recorded because "no review"
was worse than a scoped one; an external review remains open.

> **Superseded in part (2026-11-29; profile clarification 2026-12-21).** The
> payload-blob row below describes the AES-256-CTR/fast-XOR streams as they
> existed at the review date. Those streams (`encrypt_payload`,
> `Nixon_Enc_AES_CTR`, `Nixon_Enc_blob`, `_check_aes_ctr`) — and the
> AES-256-GCM envelope cluster — were deleted on 2026-11-29 after an audit
> showed zero production consumers. The ChaCha20-Poly1305 construction in
> `obfuscator/core/artifact_aead.py` is the artifact-core path for other /
> non-hybrid packaging paths: RFC 8439 AEAD over the LZMA-compressed payload,
> `ciphertext ‖ 16-byte tag`, a 12-byte nonce stored in the loader beside the
> key, AAD `nixon-artifact-core-v1`, a stdlib-only pure-Python decryptor
> embedded in the loader that verifies the tag before releasing plaintext, and
> **no fallback**. It is **not active** in the Campaign G2
> `absolute-native-only` profile measured in the paper. That profile uses the
> custom NXS1 SHA-256 counter-mode stream envelope in
> `obfuscator/core/utils.py` (`stream_xor_envelope` / `stream_xor_open`),
> which has **no authentication tag or MAC**; see §2.11 for its scope and
> independent-review checklist. The inventory row is corrected inline; the
> surrounding analysis of *key placement* (§2) is unaffected, because the
> key-beside-ciphertext ceiling is independent of the cipher.
>
> **Built-in v2 profile for new native builds (2026-12-21, not independently
> reviewed).** `nx-crypto-v2` is selected by existing `--package native` /
> `--package native-only` flags with no new CLI switch: RFC 5869 HKDF-SHA256
> key derivation and ChaCha20-Poly1305 NXAE2 envelopes with fresh random
> nonces, full-header/context AAD and tag-before-decrypt; historical G2
> artifacts retain their original NXS1 format and the legacy path remains
> internal for compatibility tests/non-native builds.
> See `docs/CRYPTO_ARCHITECTURE_V2.md`, `docs/CRYPTO_ENVELOPE_V2.md`,
> `docs/CRYPTO_KEY_LIFECYCLE_V2.md`, `docs/CRYPTO_THREAT_MODEL_V2.md`,
> `docs/CRYPTO_V2_TEST_REPORT.md`, and `docs/CRYPTO_V2_MEMORY_FORENSICS.md`.
> Independent cryptographic review of v2, like the other constructions here,
> remains **NOT PERFORMED** (independent human review; an AI-assisted source review is recorded in the v2 assurance evidence and is not a substitute).

Scope: the hybrid loader's payload encryption, the string cipher, section
sealing, licence binding, and the key-material paths that touch them.

---

## 1. Scheme inventory

| Layer | Primitive | Key source | Authentication |
|---|---|---|---|
| Active G2 native-only payload envelope | **NXS1** custom SHA-256 counter-mode keyed XOR stream (`obfuscator/core/utils.py`: `stream_xor_envelope`/`stream_xor_open`), `magic ‖ 16-byte nonce ‖ ciphertext`; nonce derived from key + context + plaintext digest; **no authentication tag/MAC**; not ChaCha20-Poly1305 | Per-build effective blob key (split/XOR shares, build id, optional customer salt, operator shard and release-pin masks) | **None from NXS1**; ciphertext is malleable and modified ciphertext opens as modified plaintext. Separate outer artifact checks / provenance do not turn NXS1 into an AEAD. |
| Artifact-core payload blob (other/non-hybrid packaging; inactive in G2 native-only) | ChaCha20-Poly1305 RFC 8439 AEAD (`obfuscator/core/artifact_aead.py`), LZMA-compressed payload sealed as `ciphertext ‖ 16-byte tag`, 12-byte nonce beside the key, **no fallback** | Per-build blob key from `os.urandom`, split into two XOR shares and salted with `sha256(build_id)` | Poly1305 tag comparison via `hmac.compare_digest` before any plaintext is released; pure-Python limb arithmetic is **not** constant-time; loader integrity check on `nixon_core.so` |
| Built-in v2 native payload for new native builds (not G2 default) | ChaCha20-Poly1305 RFC 8439 AEAD over native blob in NXAE2 envelope (`obfuscator/core/crypto_profile_v2.py`); 12-byte fresh random nonce; full header/context as AAD; no legacy fallback | HKDF-SHA256 extract/expand over raw key + optional licence material/operator shards/release pin; build id in salt/context; purpose/context-specific keys | Poly1305 tag `compare_digest` verified before in-place decrypt; stdlib pure-Python runtime reuses canonical `artifact_aead.py` RFC 8439 source; independent human review **NOT PERFORMED**; see `docs/CRYPTO_ARCHITECTURE_V2.md` |
| String literals | ChaCha20 + HMAC-SHA256 (truncated 16-byte tag) | Per-string key from `secrets`, embedded in the artefact | HMAC tag verified before decrypt |
| Section split | AES/CTR-equivalent seal with per-section nonce | Same effective loader key | `HMAC(key||nonce, part)` per section; `compare_digest` both sides |
| Licence binding | Ed25519 signature at issue/verify; `key_material` masks payload key | Token `key_material` (issuer-derived, shipped in signed token) | Signature verified outside the artefact; loader uses material as capability |
| Relay attestation | HMAC-SHA256 challenge/response (fixed this pass) | Per-responder secret | Constant-time tag compare |
| TEE software fallback | AES-CTR + HMAC-SHA256 tag (fixed this pass) | External `software_seal_key`; none by default | Tag verified on unseal |

---

## 2. Findings

### 2.1 The client holds every key it needs (by design, and still the ceiling)

Every scheme above decrypts on a machine the attacker controls. This is the
project's stated threat model: raise cost, do not create a trust boundary. No
change here is a "fix"; the only structural answer is moving the secret and the
trust decision server-side.

### 2.2 Payload blob confidentiality is obfuscation, not secrecy

The blob key is in the artefact as XOR shares plus a public `build_id` salt.
An attacker who extracts both shares reconstructs the key; the salt is public.
This is fine for "harder to grep", not for "confidential". Documented; no
change.

### 2.3 String cipher is key-beside-ciphertext

`_nx_k` is embedded with the ciphertexts it decrypts. The bounded LLM probe
identified this in the O4 artefact and concluded the strings are recoverable.
The scheme's value is hiding literals from `strings`/grep, not confidentiality.
Documented; no change.

A 2026-11-11 full-tool agent run made this concrete: it recovered the payload
stream key, nonce, `SWIZZLE_KEY`, loader session token, and payload HMAC key
from the artefact, reconstructed the 242,049-byte payload, and verified its
HMAC. No cryptographic primitive was broken. This is the client-side-key
ceiling in operation; it is recorded in
[`research/ai-layer-bench-2026-11-11/RESULTS.md`](research/ai-layer-bench-2026-11-11/RESULTS.md).

### 2.4 Section sealing now authenticates (fixed)

Sections were sealed with an unkeyed SHA-256 tag; anyone who could touch the
ciphertext could re-seal modified bytes. The tag is now
`HMAC(key||nonce, part)` on both pack and loader sides, with `compare_digest`.
Regression test forges the old scheme and asserts rejection.

### 2.5 TEE software fallback required an external key (fixed)

The fallback derived the seal key from the measurement that is prepended to
every blob, and had no authentication. It now requires an external
`software_seal_key`, uses a per-seal IV, appends an HMAC-SHA256 tag, and fails
closed without a key.

### 2.6 Licence binding is a capability check, not signature verification

The loader does not verify Ed25519; it re-derives the payload key from the
token's `key_material`. A forged token with different material derives a key
that does not match the ciphertext. This stops decryption, not re-issuing.

**Correction (2026-11-11).** The first licence-bound standard build did not
actually mix the token into `k_dec`; it only checked that a token was present,
so a forged `00`-material token still ran the payload. The pack-time and
runtime `k_dec` paths now apply the token mask, and a forged token fails with
`Magic Mismatch`. This is a binding fix, not a cryptographic break; the token
remains a client-side capability.

The loader also pins the canonical signed payload hash, so metadata tampering
is rejected even when `key_material` is unchanged. The signature itself is
verified during the build; the loader does not reimplement Ed25519.

### 2.7 Chain secret no longer touches disk (fixed)

`--research crypto-binding` wrote `build/chain_secret.bin`; the only reader used it to
decide whether to log that it was withholding it. The secret now stays in the
builder's memory.

### 2.8 Multi-binary master secret no longer ships in the index (fixed)

`MasterIndex.serialize` included `master_secret` beside the shares it decrypts.
The field is removed; reconstruction uses the holder's own secret.

### 2.9 Open items

- **No independent review.** This document is first-party. The current
  artifact-core AEAD in `obfuscator/core/artifact_aead.py` has not been
  independently reviewed; §2.10 records the concrete checklist a reviewer
  must cover.
- **No formal analysis** of the CTR IV discipline across blob/string/section
  paths; per-build keys reduce reuse risk but a proof is not recorded here.
- **No side-channel review** of the pure-Python ciphers (timing, memory
  retention beyond `scrub_memory`, immutable `bytes` key copies in the
  artifact-core decryptor).
- **Remote unlock now encrypts and authenticates (fixed).** Network messages
  use AES-256-GCM under a configured transport key, and registration requires
  an HMAC proof over the enrollment token. It still lacks forward secrecy and
  a public-key enrollment story; the shared keys must come from configuration.
- **`encrypt/encrypt.py` is a self-decrypting packer by design.** It no longer
  stores the 32-byte seed in `.shadorenc` metadata, but the decryptor stub
  still embeds the bulk keystream. That is what makes the artefact
  self-decrypting; it is also why the scheme cannot be confidential against
  the artefact holder. Treat it as obfuscation, not encryption, until a
  run-time key source exists.

<a id="artifact-aead-review"></a>
### 2.10 Current artifact-core AEAD (`artifact_aead.py`): independent-review checklist

**Status: NOT independently reviewed.** The production artifact core is sealed
with `obfuscator/core/artifact_aead.py`: RFC 8439 ChaCha20-Poly1305 over the
LZMA-compressed payload; the loader stores the 12-byte nonce beside the payload
key and the sealed body is `ciphertext || tag(16)` (AAD
`b"nixon-artifact-core-v1"`). The build side requires the `cryptography`
package (`ChaCha20Poly1305.encrypt`) and fails closed if unavailable; the
loader embeds the stdlib-only pure-Python decryptor verbatim
(`PURE_PYTHON_AEAD_SOURCE`) and rejects tag mismatches before releasing any
plaintext. The first-party tests exercise RFC 8439 known answers and
cross-check the pure implementation against `cryptography`, but that is not a
substitute for independent cryptanalysis. A reviewer should verify at least:

1. **ChaCha20 block generation.** Constants (`expand 32-byte k`), 32-bit
   little-endian state layout (counter word at index 12, 12-byte nonce at
   13--15), 10 double rounds (column then diagonal quarter rounds), final
   feed-forward addition mod \(2^{32}\), and `rotl` widths 16/12/8/7. Check the
   data block counter begins at 1 while the Poly1305 one-time key uses
   counter 0, and confirm the plaintext-length guard against counter overflow
   (the implementation is conservative by one block; confirm no wrap).
2. **Poly1305.** Confirm 130-bit prime modulus \(2^{130}-5\), little-endian
   `r` clamping mask `0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF`, full 16-byte `s`,
   per-block `0x01` high-byte padding (including a full final block), 16-byte
   zero padding and little-endian 64-bit length block for AAD/ciphertext, and
   comparison via `hmac.compare_digest` over the full 16-byte tag (no
   truncation).
3. **Tag, AAD, padding, and release ordering.** Confirm the exact AAD is bound,
   the tag is appended to ciphertext, the envelope-length checks are safe
   (empty plaintext, truncated envelope, oversized input), and
   `_nx_aead_xor_ciphertext` is reached only after tag verification, so no
   plaintext is returned on authentication failure.
4. **Nonce uniqueness and deterministic seeds.** The core key is
   `_build_bytes("pipeline.pack.core-key", 32)`. Unseeded builds draw fresh
   `secrets` bytes; configured `NX_BUILD_SEED` builds derive the key
   deterministically. The artifact-core nonce is now
   `HMAC-SHA256(encryption_key, "nixon-artifact-core-nonce-v1|" ||
   compressed_plaintext)[:12]` rather than an independent seeded draw, so a
   repeated seed with the same inputs reproduces the nonce/key pair, but a
   changed payload under the same seeded key no longer reuses the nonce
   (AI-assisted review finding F-9). Assess whether the documented "seed is
   keying material" policy plus the 128-bit benchmark-seed floor is
   sufficient before deployment.
5. **Key handling, wiping, and side channels.** Enumerate every copy of the
   key, nonce, Poly1305 one-time key, and keystream block in the pure-Python
   path (`bytes` are immutable; `struct.pack` and list state create transient
   copies). Compare with the loader's `_nx_wipe` coverage and the measured
   memory-residue tests; state what zeroization is actually achievable in
   CPython and what residual window remains in a process the attacker
   controls. Note explicitly that the pure-Python Poly1305 limb arithmetic uses
   Python arbitrary-precision integers and is **not** claimed constant-time;
   `hmac.compare_digest` protects only the final tag equality comparison, not
   the preceding arithmetic. Do not claim constant-time cryptographic
   execution or resistance to timing/cache side channels. Prefer a vetted
   native cryptographic implementation for secret-dependent runtime operations
   where feasible.
6. **Build/runtime parity.** Confirm the pure-Python source is embedded
   verbatim in the emitted loader, the build-time `cryptography` path uses the
   same 12-byte nonce, AAD, `ciphertext || tag` layout, and there is no
   fallback/downgrade path. Verify cross-backend tests cover RFC 8439 vectors,
   block boundaries, tampering across ciphertext/tag/AAD, nonce/key length
   validation, and the fail-closed build path. The relevant suites are
   `tests/test_crypto_chacha20poly1305.py`, `tests/test_aead_migration.py`,
   `tests/test_aead_stub_cross_compile.py`, `tests/test_section_split.py`,
   `tests/test_pack_state.py`, `tests/test_string_kek_load_gate.py`, and
   `tests/test_linefix_chacha_failclosed.py`.
7. **Independence decision.** Record whether the reviewer considers a
   self-contained pure-Python RFC 8439 implementation acceptable for the
   stated threat model (key beside ciphertext; no side-channel claim), or
   requires a pinned audited native dependency / formal review. Until such a
   review is recorded, the manuscript must continue to say that independent
   cryptographic review has not been performed.

---

<a id="nxs1-review"></a>
### 2.11 Active NXS1 stream envelope (`obfuscator/core/utils.py`): independent-review checklist

**Status: NOT independently reviewed.** The Campaign G2 measured
`absolute-native-only` profile wraps its native payload with NXS1, not with the
artifact-core ChaCha20-Poly1305 implementation in §2.10. NXS1 is:

```
nonce   = SHA256(b"nx-stream-nonce:" || key || context || SHA256(plaintext))[:16]
envelope = b"NXS1" || nonce || (plaintext XOR KS(key, nonce))
block_i = SHA256(key || nonce || counter_be64(i))
```

**Security scope.** This is a custom keyed packing/confidentiality transform
for artifact packing, **not an AEAD construction**. `stream_xor_open` and the
loader `_xor_decrypt` accept exactly a 32-byte key, require the `NXS1` magic
and a minimum 20-byte envelope (4-byte magic + 16-byte nonce; shorter envelopes
raise), recover the nonce, and XOR the ciphertext with the reconstructed
stream. They have no authentication tag or MAC and make no ciphertext-integrity
or authenticity guarantee: flipping ciphertext bits flips the corresponding
plaintext bits, truncation/empty ciphertext (for a well-formed 20-byte envelope)
is accepted as correspondingly shortened/empty plaintext, and **context is not
bound during decryption**. The encryption nonce is
`SHA256(b"nx-stream-nonce:" || key || context || SHA256(plaintext))[:16]`, but
`stream_xor_open` accepts no expected context and does not recompute the nonce
from the decrypted plaintext; an envelope produced for one slot therefore opens
unchanged in another slot sharing the same effective key (cross-context
substitution). That is a missing role-binding guarantee, not arbitrary
plaintext forgery. **Deterministic equality vs nonce reuse:** same effective
key + context + plaintext repeats the nonce and ciphertext (equality leakage);
different plaintexts under the same key get distinct digest-derived nonces; and
distinct 32-byte effective keys change the nonce input entirely. The 12-build
audit's distinct effective-key fingerprints therefore imply no detected
same-key NXS1 nonce reuse across those builds (barring a hash collision), not
that seed reuse is harmless: seeded builds with identical key inputs, context
and plaintext are deterministic by design. The confidentiality claim for the
measured native-only profile therefore rests on the secret-dependent effective
key, not on ciphertext authentication or role binding. The out-of-band provenance
signature covers the artifact file text including the embedded NXS1 envelope
bytes (excluding only the two provenance slot lines), but its verification uses
the embedded public key and is self-referential in the baseline F-1 model;
stripping both slot lines can bypass the signature branch when the release
policy is not armed, and an artifact-editing attacker can patch checks or
re-sign with their own key. The stage-2 release-pin commitment gate is an
execution check over a secret-independent commitment: an attacker who can
rewrite and re-sign the artifact can replace the gate/commitment, so stage 2
alone does not authenticate the loader. The stage-3 pin-bound key mask is the
confidentiality factor (wrong/missing pin derives a wrong payload key); neither
the gate nor the mask is an NXS1 authentication tag, and a host controller can
patch checks. `parse_release_pin_hex` enforces exact 64-hex/32-byte encoding,
not an entropy estimator, so operators must generate high-entropy pins. The repository's ChaCha20-Poly1305 AEAD
(§2.10) is **inactive** in this profile and must not be cited as evidence that
the G2 native artifact is AEAD-protected.

**Independent-review checklist (status NOT PERFORMED):**

1. **Construction and domain separation.** Verify `stream_xor_bytes` block
   derivation `SHA256(key || nonce || counter_be64)`, nonce length 16 bytes,
   magic/length checks, and the nonce derivation
   `SHA256(b"nx-stream-nonce:" || key || context || SHA256(plaintext))[:16]`.
   Assess deterministic equality for equal plaintexts/contexts under the same
   key, distinct-key nonce derivation, and whether context should be supplied
   as AEAD associated data in a future profile.
2. **Missing authentication and context verification.** Confirm the
   construction provides no tag/MAC, ciphertext modification is accepted
   (malleability), context is not checked/bound on open (cross-context
   substitution), and no separate outer check authenticates the exact NXS1
   ciphertext beyond the self-referential artifact provenance/loader integrity
   path. Recommend a vetted AEAD with context as associated data in the active
   profile (with correct nonce management and authentication-before-release) or
   an explicitly bounded confidentiality-only claim in the manuscript.
3. **Key derivation binding.** Review the effective-key composition that feeds
   NXS1 (build raw key, legacy build-id mask, customer salt, operator shard
   mask, stage-3 release-pin mask) against the separate key-mask checklist,
   including domain prefixes, the unprefixed legacy build-id term, and
   build/runtime parity (including the standalone `emit_key_loader` helper).
4. **Nonce/key reuse and seeds.** Unseeded builds draw fresh key material;
   configured `NX_BUILD_SEED` builds derive draws deterministically. Verify
   whether reusing a seed repeats NXS1 keys/nonces for identical
   plaintext/context and assess the documented seed-as-key policy.
5. **Runtime handling.** Check key/nonce/plaintext buffers and wipe coverage in
   the emitted loader, CPython immutable-byte copies, and side-channel
   exposure (SHA-256/hashlib calls and Python XOR loops; no constant-time claim).
6. **Parity and tests.** Verify build-time `stream_xor_envelope` and loader-side
   `stream_xor_open`/`_xor_decrypt` match, and that tests cover round-trip,
   magic/truncation refusal, 32-byte key-length refusal, short-envelope refusal
   in the emitted loader, deterministic equality vs distinct-key nonce
   derivation, ciphertext modification/truncation, and explicit cross-context
   substitution (`tests/test_stream_xor_nxs1.py`,
   `tests/test_operator_blob_key.py`, `tests/test_memory_lifetime.py`,
   `tests/test_native_path_live.py`).
7. **Independence decision.** Record whether NXS1 is acceptable only as a
   packing transform under a bounded confidentiality claim, or whether the
   active profile must move to a vetted AEAD before deployment/publication.
   Until reviewed, the manuscript must state that independent cryptographic
   review has not been performed.

---

## 3. What this review does not claim

- No claim that any scheme resists a client-side attacker.
- No claim of cryptographic strength beyond the scoped primitive descriptions;
  the active NXS1 envelope is explicitly unauthenticated and malleable, while
  only a separate inactive artifact-core path (and other tagged paths) authenticate
  what they decrypt.
- No claim that this substitutes for an external review.
