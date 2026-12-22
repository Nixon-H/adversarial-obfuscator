# Cryptographic Review — `nx-crypto-v2`

**Reviewer:** AI-assisted reviewer (independent-context subagent; model DeepSeek V4.1 Flash)
**Review type:** **AI-assisted source code review, NOT an independent human cryptographic review.**
**Date:** 2026-12-22
**Commit reviewed:** `9a94091688616cdcf9b2198febc31a20c2d82e33` (`audit-baseline-2026-12-22`)
**Package:** `<operator-local>/pkg-verify/crypto-review-package-9a940916`
**Worktree:** `<operator-local>/ai-repro-9a940916` (HEAD verified equal to the reviewed commit)
**Repository modification:** none. Only external report/working files were written.

> **Independence / attestation statement:** This review was performed by an AI assistant in a separate session from the implementer. It is an AI-assisted review, not a human independent cryptographic audit. First-party tests, RFC vectors, memory captures, and performance measurements in the review package are useful evidence but are not independent validation. Nothing in this report should be represented as an independent human sign-off.

## 0. Package and commit integrity

- Verified every entry in `MANIFEST.json` against `files/` using SHA-256: **all hashes matched** (21 files listed).
- Verified worktree HEAD is `9a94091688616cdcf9b2198febc31a20c2d82e33`.
- Verified `emitted_runtime_source.py.txt` is byte-for-byte equal to the module's `PURE_PYTHON_V2_RUNTIME_SOURCE` (11,332 bytes, exact equality).
- Focused first-party tests run for orientation: `tests/test_crypto_profile_v2.py` and `tests/test_crypto_v2_section_boundary.py` passed (78 passed). This is first-party evidence, not independent validation; I separately reproduced the defects below.

## 1. Executive assessment

The **NXAE2 core design is substantially sound** under its stated threat model:

- RFC 5869 HKDF-SHA256 Extract/Expand is implemented correctly for the tested and inspected paths.
- Secret factors are folded through fixed-order, domain-labelled, length-framed extraction steps; absence is explicitly encoded as an empty framed value, so concatenation/reordering ambiguity is avoided.
- Purpose/context expansion uses explicit profile/version/KDF/AEAD labels and a length-framed context.
- The NXAE2 parser has a fixed header, strict field values, bounded context/ciphertext lengths, exact total-length checking, no trailing-data acceptance, and no auto-detection of NXS1.
- The complete header (magic, version, KDF/AEAD ids, flags, nonce, lengths, context) is authenticated as AAD; the Poly1305 tag is verified with `hmac.compare_digest` **before** decryption. I found no plaintext-release-before-tag path in the NXAE2 or artifact-core openers.
- The v2 loader removes the legacy `_xor_decrypt` body and replaces it with a fail-closed stub; v2 disables the CI bypass; native-only failure has no Python fallback; non-section fallback in `--package native` uses NXAE2.

However, the implementation is **not yet cryptographically mature / production-certifiable**. The most important issues are in the **section layer, seeded-build behavior, manifest trust verification, and a memory-lifecycle/integration gap** rather than in the NXAE2 envelope arithmetic itself. No **Critical** or **High** defect was confirmed in the NXAE2 core under the stated threat model, but several Medium issues and one verified latent Poly1305 correctness bug warrant remediation before an external human review can certify the construction.

Key confirmed findings:

| ID | Severity | Summary |
|---|---|---|
| F-1 | Medium (conditional High) | Section v3 `nonce_seed`/`pack_nonce` determinism under seeded builds causes keystream reuse across changed payloads and collides the v3 pack identity; confirms and extends open `MIMOSA-INTAKE-002`. |
| F-2 | Medium | Emitted section loader accepts legacy spliceable v2 (and v1) packs by default; contradicts in-process `stream_join` refusal and the written downgrade policy. |
| F-3 | Medium | `metadata_mac` is never verified anywhere; `verify_manifest` returns `ok: True` for unsigned manifests with no anchor, so tampered `crypto` metadata is accepted. |
| F-4 | Low | `_nx_aead_poly1305` final partial-block encoding is not RFC 8439 compliant for non-16-byte-aligned messages (latent; current MAC inputs are always 16-aligned). |
| F-5 | Low | Root PRK is not wiped on the section/fallback-only path and remains live during payload execution for `--package native`; immutable copies remain. |
| F-6 | Medium (integration) | v2 bypasses `_nx_customer_mask`, so `_NX_ROLLBACK_ROOT` is never set; anti-rollback MAC keys become per-build root PRKs and cross-build rollback protection fails for fresh v2 builds. |
| F-7 | Low | `seal_envelope(..., _test_only_nonce=False)` still accepts an explicit nonce; the test-only separation is not enforced. |
| F-8 | Low / Info | HKDF Expand `purpose` is not length-framed or token-validated (fixed internal literals make current use safe). |
| F-9 | Info / Low | Legacy artifact-core ChaCha20-Poly1305 sealing uses deterministic build-entropy key+nonce under seeded builds (outside NXAE2 envelope path, but same seeded-rebuild hazard). |

## 2. Threat-model assumptions used

I assessed exploitability under the model documented in `docs/CRYPTO_THREAT_MODEL_V2.md` and in the task statement:

- The build environment and operator are trusted to generate high-entropy raw keys/shards/pins and not to reuse a build seed across different payloads.
- The attacker can read and modify the shipped artifact/loader but does not possess the runtime secret factors for the build (or, for unbound builds, the known client-side ceiling applies: the artifact alone is sufficient and obfuscation is the only claim).
- The host Python interpreter, standard library, `cryptography` build backend, OS CSPRNG, and loader control flow are not maliciously substituted before execution.
- RFC 5869 HKDF-SHA256 and RFC 8439 ChaCha20-Poly1305 are secure primitives.
- A privileged local/kernel/host observer can read process memory; AEAD does not hide plaintext after legitimate decryption. Replay of valid envelopes is not prevented by AEAD.
- Pure-Python arithmetic is not constant-time; side-channel resistance is outside the claimed guarantee.
- Section-layer key secrecy is required for section confidentiality/integrity; v3 pack identity assumes distinct `pack_nonce` values per pack.

## 3. Answers to the review questions

### 3.1 HKDF-SHA256 extract/expand composition and length framing

**Mostly correct and unambiguous.**

- `hkdf_extract` implements `HMAC-SHA256(salt, ikm)` and maps an empty salt to 32 zero bytes per RFC 5869 (`crypto_profile_v2.py:92-96`). `hkdf_expand` implements `T(i)=HMAC(PRK,T(i-1)||info||i)` starting at counter 1, with a 255-block (8160-byte) length bound and a PRK-at-least-32-byte check (`crypto_profile_v2.py:99-115`). RFC 5869 vectors pass.
- `_nx_v2_root_prk` (`crypto_profile_v2.py:127-142`) derives a salted extract from the 32-byte raw key, then applies four fixed-order extraction steps for `licence`, `operator-seal`, `operator-table`, and `release-pin`. Every step is `HKDF-Extract(PRK_prev, lp(label, value))`.
- `_nx_v2_lp` (`crypto_profile_v2.py:118-124`) frames each factor as `uint16_be(len(label)) || label || uint32_be(len(value)) || value`. Labels are distinct and fixed; absent factors are present as empty values, not omitted, so factor slots cannot be confused. This is not a bare concatenation hash.
- Public metadata enters only through the salt/info. Build id in salt is prefixed by a domain label and hashed; context is length-framed in the Expand info (`crypto_profile_v2.py:145-157`).
- **Minor issue F-8:** `purpose` is concatenated into the Expand info without length framing or delimiter validation (`crypto_profile_v2.py:154`). All internal callers use fixed literals (`native-payload`, `artifact-metadata`, `fallback`), and `canonical_context` validates purpose tokens, so I found no practical ambiguity in current production paths. It is still a hardening gap for a public `derive_purpose_key` API: a future caller-supplied purpose containing `|` could create ambiguous info strings. Recommend length-framing the purpose or validating it with the same token rules as context.

### 3.2 Secret-factor assumptions, absence/low entropy, public-context separation

- Raw key, licence material, operator shards, and release pin are folded as length-framed secret factors; actual values are never placed in AAD/context/manifest, only presence flags and a hash of public customer salt. This separation is sound.
- Missing/wrong factors produce a different root PRK and fail AEAD authentication; malformed pin/shard formats fail earlier with `ValueError`; operator-shard diversity floor is enforced both at build and runtime.
- **Assumptions that remain real limits:** low-entropy licence material, shards, or pins are not repaired by HKDF. The shard validator is a structural byte-diversity floor, not an entropy estimator. An unbound build (no licence/operator/pin) has all root-PRK inputs present in the artifact (shares + build id), so an offline artifact-only attacker can reconstruct the payload key; this is documented as the client-side ceiling, not an implementation bug.
- Runtime operator shard file channels are preferred over env (`pipeline.py:3831-3873`), while the build-side `_operator_bound` gate only reads `NX_SEAL_SHARD`/`NX_TABLE_SHARD` env (`pipeline.py:4993-4995`). A build provisioned only with file channels is silently unbound; document/align this if file-channel build provisioning is intended.
- License-bound builds pin the canonical token payload hash; runtime does not verify the Ed25519 signature itself but rejects a token whose payload hash differs. This is acceptable under the pinned-token assumption, though runtime relies on immutable `str` token text (memory caveat).

### 3.3 Nonce policy and bounds

- NXAE2 production sealing (`seal_envelope` with `nonce=None`, `seal_envelope_random`, `seal_with_root_random`) uses fresh `secrets.token_bytes(12)`. Explicit nonces are intended to be test-only. The ChaCha20 counter bound is conservative and internally consistent: `MAX_CIPHERTEXT_BYTES = (0xFFFFFFFF-1)*64`, parser rejects larger ciphertext lengths, and the maximum Counter value is `2^32-2`.
- The random-nonce collision bound `q(q-1)/2^97` is correctly stated in the docs. Fork/concurrency tests are first-party; CSPRNG failure aborts sealing; OS snapshot/clone RNG duplication remains outside the tested model.
- **Gap F-7:** `seal_envelope` accepts an explicit nonce regardless of `_test_only_nonce`; the parameter is unused. Current production callers do not pass an explicit nonce, so this is an API footgun rather than a current production nonce reuse.
- **Important distinction:** the nonce policy is not uniform across layers. The section layer's pipeline call passes a deterministic `_build_bytes("pipeline.section-pack.nonce-seed", 32)` (`pipeline.py:5302-5305`); under seeded builds this reuses section keystreams and pack identity across different payloads with the same seed/key (F-1). Separately, the artifact-core packed path uses deterministic build-entropy key and nonce (`pipeline.py:8440`, F-9).

### 3.4 Pure-Python ChaCha20/Poly1305 implementation and usage

- ChaCha20 block construction is correct: constants, key words, counter, nonce, 10 double rounds, little-endian output. Counter starts at 1 for encryption and 0 for the Poly1305 one-time key; partial final blocks use the stream prefix correctly.
- Poly1305 clamping constant is correct; `s` addition and 128-bit truncation are correct; `hmac.compare_digest` is used for tag comparison.
- **F-4 (verified):** `_nx_aead_poly1305` does `int.from_bytes(block + b"\x01", "little")` (`artifact_aead.py:88`). For a partial final block shorter than 16 bytes, the `0x01` byte lands immediately after the data instead of at byte 16 after zero padding. I compared against a reference Poly1305 implementation for lengths 0, 1, 5, 15, 16, 17, 31, 32, 33, 64: results matched only at multiples of 16. Current AEAD paths always pass `_nx_aead_mac_data(...)`, which pads AAD and ciphertext to 16-byte multiples plus a 16-byte length block, so the v2 path is not currently exploitable through this bug; it is a real latent correctness defect in the claimed canonical RFC 8439 primitive.
- `_nx_aead_mac_data` correctly pads and encodes lengths; `_nx_v2_open_with_key` verifies the tag before decrypting; AAD is the complete header. I found no tag-before-decrypt violation.
- Side-channel limitations are real and documented: pure-Python ChaCha20/Poly1305 arithmetic is not constant-time; `compare_digest` only protects final equality. A hostile co-resident timing/cache attacker is outside the guarantee. A vetted native constant-time runtime would be needed for that threat model.

### 3.5 NXAE2 parser / AAD / context / tag ordering

- Parser enforces minimum/exact length, magic `NXAE`, version 2, KDF id 1, AEAD id 1, flags 0, `ctx_len` in `1..1024`, `ciphertext_len <= (2^32-2)*64`, exact total length `30 + ctx_len + ct_len + 16`, UTF-8 decode, printable ASCII `0x20..0x7E`, and expected-context equality via `compare_digest` (`crypto_profile_v2.py:179-221`). Trailing bytes are rejected. No field is left outside the AAD; ciphertext length is authenticated.
- Key derivation uses the expected context; a context substitution with a same-length rewrite fails either context compare or tag verification. Cross-platform/cross-profile substitution fails.
- **Hardening note:** the parser validates that context bytes are printable ASCII but does not validate that a supplied context is structurally a `canonical_context()` string. The loader always supplies its embedded canonical context, so this is not exploitable in the shipped path; `parse_envelope` callers should not treat arbitrary printable context as canonical.
- The parser's minimum-length check of 46 vs actual minimum valid 47 is cosmetic; exact-length check rejects 46-byte inputs anyway.

### 3.6 Plaintext release / fail-closed / legacy fallback

- `_nx_v2_open_with_key` computes the Poly1305 tag and compares before allocating/decrypting plaintext; `_nx_aead_open_envelope` does the same for the core format.
- Parse and authentication failures raise `ValueError`; v2 native open failures propagate to `_load_native`, which returns `None`; native-only emits a bounded diagnostic and exits 78. The v2 loader replaces `_xor_decrypt` with a raising stub (`pipeline.py:6121-6135`) and `_nx_ci_bypass_ok` returns false for `nx-crypto-v2` (`pipeline.py:4521-4522`).
- **Section-layer boundary caveat:** the streaming section walker authenticates each section before pushing its plaintext into the decompressor, but it produces partial decompressed `out` data from earlier authenticated sections before the final pack-wide total/end-of-stream check. On later failure it returns `None` and the caller fails closed; no payload is executed. This is a partial-plaintext-in-memory boundary, not an AEAD release-before-tag bypass.
- I found no NXS1/legacy-XOR fallback in the v2 loader. For `--package native` with `section_split`, the section pack is the fallback path and uses the custom section layer, not NXAE2; that is a separate layer and is documented as such. Its v1/v2 compatibility acceptance is F-2.

### 3.7 Key lifecycle and memory

- The root PRK is returned as a mutable `bytearray`; purpose keys are mutable and wiped in `finally` (`crypto_profile_v2.py:243-253`, `462-472`); root/key factor buffers are wiped in the runtime helper's `finally` (`pipeline.py:5947-6016`); native-only zeroizes `BLOB_KEY`/`_NX_EFF_KEY` before memfd/dlopen (`pipeline.py:4610-4613`). The memory-forensics document is reasonably honest about pre-wipe exposure and immutable CPython copies.
- **Gap F-5:** `_exec_fallback` wipes `encrypted`/`compressed`/`raw` but not `_NX_EFF_KEY`/`BLOB_KEY` (`pipeline.py:4364-4367`). When `_load_native` takes the early section/fallback path (`pipeline.py:4529-4538`, `4540-4542`), it returns without entering the native `try/finally` that zeroizes the key (`pipeline.py:4839-4844`). For section-only builds, the root PRK remains a live global throughout payload execution. For `--package native` with a native blob, the root PRK is not zeroized before `dlopen` (only the `__NX_NATIVE_ONLY_GUARD__` branch does that) and remains live while the payload runs until `_load_native` returns. This is narrower than the stated strict-branch lifecycle and worth remediating or documenting per mode.
- Immutable copies remain: `_nx_v2_root_prk` does `bytes(root_key)`, HKDF/Poly1305/HMAC intermediates are immutable `bytes`, token/env strings are immutable. These cannot be zeroized in CPython; I do not treat this as a defect against the explicitly documented limitation, but it limits any "wiped" claim.

### 3.8 Purpose-key separation and manifest MAC

- Native payload, fallback, and metadata purposes use distinct HKDF info and contexts; platform contexts are platform-specific; the manifest context uses `platform="manifest"` and `purpose="artifact-metadata"`. I found no purpose-key reuse in NXAE2.
- **Design note:** the section layer uses the root PRK directly as the master key in its own SHA-256/HMAC construction (`section_split.py:135-146`), rather than deriving a dedicated section purpose key via HKDF. Domain strings differ (`nx-section-enc:`/`nx-section-mac:`/`nx-pack-id:`), so I did not find a direct cross-protocol break, but a derived section key would be cleaner and would also allow binding context/customer salt there.
- **F-3:** `metadata_mac` is computed over the `crypto` metadata using a purpose-derived HKDF key (`pipeline.py:5207-5214`, `crypto_profile_v2.py:379-391`) and is written into the manifest `crypto` record. There is **no verification path** for `metadata_mac` in `build_manifest.py` or the loader; it requires the build root PRK to verify. Public manifest verification therefore relies on the existing Ed25519 manifest signature/trust anchor. Worse, `verify_manifest` accepts an **unsigned** manifest with no configured anchor as `ok: True` (`build_manifest.py:533-540`, `577-579`, `639-642`), despite its docstring saying `ok` requires a trusted anchor. I reproduced tampering with `crypto.profile` and `metadata_mac` on an unsigned manifest and got `{'ok': True, 'reason': 'hash ok', 'signed': False}`. Either require signed/anchor-verified manifests, or explicitly mark unsigned manifests as unverified and stop presenting `metadata_mac` as metadata integrity for public verifiers.

### 3.9 Emitted runtime source parity

- The emitted runtime snapshot is **byte-for-byte equal** to `PURE_PYTHON_V2_RUNTIME_SOURCE` at the reviewed commit; `PURE_PYTHON_V2_RUNTIME_SOURCE` starts with `artifact_aead.PURE_PYTHON_AEAD_SOURCE` verbatim plus `PURE_PYTHON_V2_ADDENDUM`. The pipeline substitutes this exact string at `pipeline.py:5944-5945` and `6070`.
- I found no divergence between the tested module helper and the emitted source. However, the package's runtime snapshot does not include the full emitted loader; I checked source-level parity, not every possible production build transformation. The first-party integration tests exec the emitted loader source; that is useful but not independent validation.

### 3.10 Section-layer v3 construction and boundary

- v3 construction (`section_split.py:201-288`, `799-1242`) uses role-separated per-section keys `enc = SHA256("nx-section-enc:"||K||i||nonce)` and `mac = SHA256("nx-section-mac:"||K||i||nonce)`, a SHA-256 counter-mode keystream, and `HMAC-SHA256(mkey, version||index||total||nonce||pack_id||plaintext)`. `pack_id` is `SHA256("nx-pack-id:"||K||pack_nonce)[:16]`.
- For normal v3 packs with distinct per-pack `pack_nonce`, omission, duplication, reordering, relabelling, total changes, missing `pack_nonce`, and cross-key transplantation fail closed; I verified the code and the package tests. The per-section tag is checked before the section plaintext is handed to the decompressor.
- **F-1:** under the pipeline's seeded-build path, `pack_nonce` is `SHA256("nx-pack-nonce:"||nonce_seed)` and section nonces are `SHA256("nx-nonce:"||nonce_seed||i)`, where `nonce_seed` comes from `_build_bytes("pipeline.section-pack.nonce-seed", 32)` (`pipeline.py:5302-5305`). With a configured build seed, both root PRK material and `nonce_seed` are deterministic. Two builds with the same seed and same factors but **different payloads** therefore share root PRK, per-section keys, per-section nonces, and `pack_nonce`/`pack_id`. I reproduced: same-key/same-seed packs have equal `pack_nonce`, nonces, and `key_hint`; section 0 ciphertext XOR reveals the plaintext XOR over the body; and a v3 section splice between the two packs is accepted after recomputing the unkeyed `state` digest. This confirms the open `MIMOSA-INTAKE-002` hazard and additionally undermines the v3 pack-identity mitigation for same-seed packs. The maintainers graded MIMOSA-002 `low` on the argument that a colliding nonce implies a colliding key under the shipped path; I agree for distinct unseeded builds and for distinct seeds, but disagree for seeded rebuilds with changed payloads, where the key is intentionally the same and the seed is deterministic. Severity is Medium conditionally (High if same-seed changed-payload rebuilds are part of the operational model).
- **F-2:** the emitted loader's `LOADER_JOIN_SOURCE`, `LOADER_MOVING_SOURCE`, and `LOADER_STREAM_SOURCE` accept v2 packs whenever `_NX_PACK_V2_REQUIRED` is false (the default; `pipeline.py:5315-5316`) and **also accept genuine v2 packs when `_NX_PACK_V2_REQUIRED` is true**, because the version gate is `int(pack.get("v") or 0) < 2` (`section_split.py:822, 953, 1082`). In-process `stream_join` refuses v2 by default (`section_split.py:360-365`). I built a genuine v2 pack and confirmed `emit_loader_snippet(require_v2=True)` accepted it while `stream_join` refused it. This contradicts `docs/CRYPTO_V2_SECTION_SECURITY.md`'s claim that default v3 builds refuse the v2 path and leaves the documented LA-1388 splice weakness reachable in a production emitted loader if an attacker can obtain/use a v2 pack under the same session key (e.g. same-seed packs). v1 packs are also accepted by default. This is compatibility, not a forgery-without-key primitive, but it is a real downgrade-policy gap.

### 3.11 `--package native` legacy/downgrade paths

- The v2 loader removes `_xor_decrypt` and stubs it to raise; `_nx_ci_bypass_ok` rejects `nx-crypto-v2`; native-only has no fallback; non-section fallback in `--package native` uses NXAE2. I found no path that falls back to NXS1/legacy XOR after native authentication failure.
- If the current platform has no native blob, `_load_native` deliberately executes the section/fallback layer even in v2 (`pipeline.py:4529-4538`, `4540-4542`); that layer is custom section crypto, not NXAE2, and its compatibility acceptance is F-2. This is a separate boundary, not an NXAE2 downgrade.
- `--package native` native-load failure returns `None` rather than running the section fallback because `_nx_ci_bypass_ok` is false for v2; the entrypoint exits 79. This is fail-closed (though possibly an operational behavior change from pre-v2).
- **F-6:** in v2, `_nx_key_reconstruct` returns from the v2 branch (`pipeline.py:6026-6040`) before the legacy `_nx_customer_mask` call (`pipeline.py:4002`), which is the only place `_NX_ROLLBACK_ROOT` is set (`pipeline.py:3916-3917`). The rollback gate therefore falls back to `_NX_EFF_KEY`/`BLOB_KEY` (`rollback.py:190-196`). For fresh unseeded v2 builds the root PRK changes per build, so the rollback-mark HMAC key changes; an older artifact cannot authenticate the newer mark, treats `_seen` as 0, and overwrites it instead of refusing. This is an anti-rollback regression for v2 builds, especially licence/salt-bound builds where legacy had a stable `_NX_ROLLBACK_ROOT`.

## 4. Detailed findings

### F-1 — Section v3 seeded nonce/pack-id reuse (keystream reuse + splice) — **Medium (conditional High)**

- **Class:** nonce reuse / two-time pad; section pack identity collision.
- **Files/lines:** `obfuscator/section_split.py:226-245` (deterministic `pack_nonce`/`nonce` when `nonce_seed` supplied), `135-164` (per-section keys and `pack_id`), `255-259` (tag then keystream); `obfuscator/core/pipeline.py:5302-5305` (production passes deterministic `_build_bytes(..., 32)`), `obfuscator/build_entropy.py` (seeded `build_bytes` deterministic); `pipeline.py:5032-5037` (root PRK deterministic under seed).
- **Assumption violated:** a nonce is unique for a given key. With seeded builds sharing a seed and operator factors, the section session key is the same across rebuilds and the "random per-build" `pack_nonce`/section nonces are deterministic.
- **Exploitability assumptions:** attacker obtains two artifacts built from the same build seed and same secret factors but different payloads (or otherwise obtains two section packs under the same root PRK and same nonce seed). No key is required for the ciphertext-XOR observation; splicing requires only the two packs and the public `state` recomputation.
- **Reproduction idea (executed):**
  ```python
  import copy
  from obfuscator.section_split import split_sealed, stream_join, _section_keys_v2, _mac_context_v2, _keystream
  from obfuscator.pack_state import state_digest
  K=b"K"*32; seed=b"S"*32
  a=split_sealed(b"A"*400, sections=4, key=K, nonce_seed=seed)
  b=split_sealed(b"B"*400, sections=4, key=K, nonce_seed=seed)
  assert a["pack_nonce"] == b["pack_nonce"]
  assert [s["nonce"] for s in a["sections"]] == [s["nonce"] for s in b["sections"]]
  h=copy.deepcopy(a); h["sections"][0]=copy.deepcopy(b["sections"][0])
  h["state"]=state_digest(h["sections"], h["count"], h["total"])
  got=stream_join(h, K)   # ACCEPTED: mixed plaintext
  ```
  The XOR of section-0 ciphertexts is `A^B` over the body (observed `set(x[32:]) == {0x03}` for the test data), i.e. plaintext XOR recovery.
- **Mitigation:** eliminate deterministic nonces for real payload section packs; derive them from fresh OS randomness per build (or include a random per-build salt/keyed nonce generated with `os.urandom`, not build seed). Also derive section nonces from `SHA256(key || nonce_seed || i)` if deterministic seeds must remain, so different keys cannot collide; note that this changes the wire format. For seeded builds, a changed payload must not reuse the same root PRK/section nonce seed; consider a build-input hash in the nonce derivation or rejecting seed reuse across distinct payloads.
- **Note:** `docs/security/REVIEW_FINDINGS_FILED.md` already contains `MIMOSA-INTAKE-002` (OPEN, severity low). My review independently confirms it and extends its impact to the v3 pack identity and the production `--package native` seeded path; I recommend raising its relevance/severity for seeded rebuild workflows.

### F-2 — Emitted loader accepts spliceable v2 (and v1) section packs — **Medium**

- **Class:** downgrade/compatibility policy gap; section-layer integrity boundary.
- **Files/lines:** `obfuscator/section_split.py:822-824`, `953-955`, `1082-1084` (emitted loader gates only reject `v < 2` and only when `_NX_PACK_V2_REQUIRED`); `section_split.py:357-365` (in-process `stream_join` refuses v2 by default); `pipeline.py:5315-5316` (`NIXON_REQUIRE_PACK_V2` opt-in; default false); `docs/CRYPTO_V2_SECTION_SECURITY.md:37-41` (claim that default v3 builds refuse the v2 path).
- **Assumption violated:** the emitted loader matches the in-process security policy / documented release gate. It does not.
- **Exploitability assumptions:** attacker can replace the `_NX_SECTION_PACK` payload (or otherwise supply a section pack) with a v2 pack under the same session key. A v2 pack can be spliced section-by-section from two packs under the same key and equal total; `state` is unkeyed and recomputable. Without two same-key packs, an attacker still cannot forge v2 tags without the key.
- **Reproduction idea (executed):** construct a valid v2 pack (version=2, no pack_nonce, MAC context with version 2 and empty pack_id), then execute `emit_loader_snippet(require_v2=True)` and call `_nx_section_join` with the key; it returns the plaintext, while `stream_join(pack, key)` raises the explicit LA-1388 refusal. `require_v2=False` likewise accepts both v1 and v2.
- **Mitigation:** make the emitted loader reject v2 by default (or always when `require_v2` is true, e.g. reject `< 3` for the current scheme), matching `stream_join`'s `allow_legacy_v2` policy; align v1/v2 acceptance behind one explicit legacy flag and document the exact behavior. Add regression tests executing genuine v2 packs through the emitted loader.

### F-3 — `metadata_mac` is unverified; `verify_manifest` accepts unsigned manifests — **Medium**

- **Class:** trust-anchor / integrity verification gap.
- **Files/lines:** `obfuscator/core/pipeline.py:5207-5214` (MAC computed), `obfuscator/build_manifest.py:235-236` (record attached); `build_manifest.py:490-642` (`verify_manifest` never references `metadata_mac`; unsigned manifests with no configured anchor pass to `result["ok"] = True` at 639-642).
- **Assumption violated:** "manifest metadata authenticity" is checked by a verifier, or an unsigned manifest is not accepted as verified.
- **Exploitability assumptions:** attacker can modify a `.build-manifest.json` file (but not the artifact hash) and the verifier has no configured public key (`NIXON_BUILD_MANIFEST_PUBKEY`) / release policy. The attacker can set `crypto.profile`, contexts, or `metadata_mac` arbitrarily; `verify_manifest` still reports `ok: True`.
- **Reproduction idea (executed):** create an artifact, build an unsigned manifest with `crypto={"profile":"nx-crypto-v2","metadata_mac":"00"*32}`, verify → `ok True, reason "hash ok"`. Modify `crypto.profile` and `metadata_mac`, verify → still `ok True`.
- **Mitigation:** either require a trusted anchor / signed manifest by default (change the unsigned-with-no-anchor path to fail closed or emit an explicit `verified: False` status), or clearly separate `metadata_mac` from public verification. If a keyed metadata MAC is intended as an authentication mechanism, provide a verification path with the root PRK (or remove the claim). Sign v2 manifests by default in release flow and document that the Ed25519 signature is the trust anchor.

### F-4 — Poly1305 partial final block encoding bug — **Low (latent correctness)**

- **Class:** RFC 8439 primitive correctness.
- **File/line:** `obfuscator/core/artifact_aead.py:82-90` (line 88).
- **Assumption violated:** `message[offset:offset+16] + b"\x01"` represents a padded 16-byte block with a high-order `0x01`. It only does so for full 16-byte blocks.
- **Exploitability assumptions:** not currently reachable in v2/artifact-core paths because `_nx_aead_mac_data` always produces a 16-byte-aligned message; any future/direct use of `_nx_aead_poly1305` on a non-aligned message would produce non-RFC tags (interoperability failure; build-side `cryptography` would disagree).
- **Reproduction idea (executed):** reference Poly1305 vs `_nx_aead_poly1305` on `bytes(range(n))` for n in `[0,1,5,15,16,17,31,32,33,64]`; mismatches at 1,5,15,17,31,33, matches at 0,16,32,64.
- **Mitigation:** pad the final block explicitly:
  `number = int.from_bytes(block + b"\x00" * (16 - len(block)) + b"\x01", "little")`.
  Add test vectors for non-aligned Poly1305 messages and an assertion documenting that `_nx_aead_mac_data` is 16-aligned.

### F-5 — Root PRK lifecycle gaps on fallback/native-package paths — **Low**

- **Class:** key lifecycle / memory exposure.
- **Files/lines:** `pipeline.py:4364-4367` (`_exec_fallback` wipes encrypted/compressed/raw only), `4529-4538` and `4540-4542` (early fallback path bypasses native `try/finally`), `4610-4613` (zeroize only for native-only), `4839-4844` (native finally), `5947-6016` (factor buffers wiped; immutable `_prk` copy not).
- **Assumption violated:** root key lifetime ends before payload execution / after section open. On section-only fallback builds, `_NX_EFF_KEY` remains a global during payload; on `--package native` with native blob, root key remains live until `_load_native` returns (after payload module init/exec).
- **Exploitability assumptions:** attacker can dump process memory during payload execution; privileged observer is outside the stated cryptographic boundary but this contradicts a strong reading of "root wiped before memfd/dlopen" for non-native-only profiles.
- **Reproduction idea:** static trace; optionally add a runtime assertion/memory probe in a test loader that records `_NX_EFF_KEY` contents during payload execution for a sectioned build.
- **Mitigation:** call `_nx_zeroize_key_material()` after the section/fallback has been opened and before `exec`/`_exec_fallback` returns for all v2 profiles, or scope `_NX_EFF_KEY` to a local that is zeroized after open; update lifecycle docs per packaging mode. Also acknowledge immutable `bytes(root_key)` / digest temporaries explicitly (already partly documented).

### F-6 — Anti-rollback regression for v2 — **Medium (integration)**

- **Class:** security-control regression / downgrade path.
- **Files/lines:** `pipeline.py:3998` (v2 branch placed before `_nx_customer_mask`), `pipeline.py:6026-6040` (v2 branch returns), `pipeline.py:3916-3917` (`_NX_ROLLBACK_ROOT` set only inside `_nx_customer_mask`), `rollback.py:190-196` (fallback to `_NX_EFF_KEY`). `rollback.py` is not in the review package file list but is present at the reviewed commit.
- **Assumption violated:** rollback mark MAC key is stable across builds within a customer/licence lineage. In v2 it is the per-build root PRK, which changes when the fresh raw key/build id changes.
- **Exploitability assumptions:** attacker can replace/run an older v2 artifact in the same directory after a newer one; without a shared rollback-root, the older artifact cannot verify the mark and resets it. No crypto key knowledge required beyond possessing the older artifact.
- **Reproduction idea:** build two v2 (especially licence/customer-bound) artifacts with different raw keys and protection levels 1 and 2; run level 2 then level 1 in the same directory; with legacy, `_NX_ROLLBACK_ROOT` is stable and level 1 should be refused; with v2, the fallback root PRK differs, `_nx_rb_mac` fails verification of the mark, and the older artifact accepts/overwrites. Static trace confirms `_NX_ROLLBACK_ROOT` is never set in the v2 branch.
- **Mitigation:** set `_NX_ROLLBACK_ROOT` in the v2 reconstrution branch from the same stable lineage material used by legacy (`customer_salt` or licence key material, domain-separated), independently of per-build raw key, or explicitly redesign the rollback anchor for v2 and document it.

### F-7 — Explicit nonce accepted despite `_test_only_nonce=False` — **Low**

- **Class:** API policy / nonce-misuse footgun.
- **File/line:** `obfuscator/core/crypto_profile_v2.py:425-438` (`_test_only_nonce` parameter is unused).
- **Reproduction idea (executed):** `seal_envelope(key, b"x", ctx, nonce=b"\0"*12, _test_only_nonce=False)` succeeds and matches the same call without the flag.
- **Mitigation:** reject an explicit nonce unless `_test_only_nonce is True`, or remove the flag and expose explicit-nonce sealing only in a test-only module. Do not rely on documentation alone to prevent a future production caller from passing a deterministic nonce.

### F-8 — Purpose not length-framed/validated in HKDF Expand info — **Low / Info**

- **File/line:** `obfuscator/core/crypto_profile_v2.py:145-157`.
- **Assumption violated:** info strings from distinct `(purpose, context)` pairs are unambiguous. Context is length-framed; purpose is not.
- **Exploitability assumptions:** none in current internal callers (fixed purpose literals and canonical contexts); a future public/API caller supplying an attacker-controlled purpose containing separators could construct ambiguous info.
- **Mitigation:** length-frame purpose (`uint16_be(len) || purpose`) and/or validate it with `_validate_context_token`-style rules; add a test for delimiter characters.

### F-9 — Deterministic artifact-core ChaCha20-Poly1305 key/nonce under seeded builds — **Info / Low (related path)**

- **File/line:** `obfuscator/core/pipeline.py:8440` (`key = getattr(args,'_inner_key',None) or _build_bytes("pipeline.pack.core-key",32); nonce = _build_bytes("pipeline.pack.core-nonce", CORE_NONCE_SIZE)`), with `build_entropy.build_bytes` deterministic when seeded; first-party `tests/test_build_seed_policy.py` explicitly asserts identical key/nonce/envelope for same seed.
- **Assessment:** This is the legacy artifact-core path, not the NXAE2 native payload path (which uses fresh random nonces). Under a seeded build with a changed payload, this is a deterministic ChaCha20-Poly1305 key/nonce reuse; the same seed-sensitivity assumption as F-1 applies. It is outside the stated NXAE2 envelope boundary, but it is in the reviewed `artifact_aead` usage surface and should be acknowledged/handled in any seeded-build policy.

## 5. Controls confirmed / non-findings

- HKDF-SHA256 Extract/Expand matches RFC 5869 vectors and bounds; empty-salt handling per RFC; factor framing unambiguous; fixed factor order; absent factors encoded; public metadata not treated as secret IKM.
- Canonical context construction is delimiter-free for tokens, bound to profile/version/format/KDF/AEAD/purpose/platform/build_id/artifact_class/customer-salt digest/binding flags, length bounded to 1024, and included both in KDF info and AAD.
- NXAE2 parser rejects malformed magic/version/KDF/AEAD/flags/context lengths/ciphertext lengths/UTF-8/non-printable/trailing/truncated inputs; exact-length validation; no format auto-detection.
- NXAE2 tag verification precedes decryption; `compare_digest` used for tag and context; parser errors and auth errors are ValueError/fail-closed.
- ChaCha20 block function, counter starts (0 for Poly1305 key; 1 for encryption), little-endian little-endian Poly1305 clamp and length encoding in `_nx_aead_mac_data` are correct for the aligned MAC input actually used.
- v2 loader replaces legacy `_xor_decrypt` with a raising stub; v2 disables CI bypass; native-only has no fallback and exits 78; non-section fallback in `--package native` uses NXAE2; no NXS1 downgrade found.
- Runtime source snapshot equals module source exactly; embedded loader source is the same string; pipeline uses one-pass placeholder substitution with stale-placeholder checks.
- Section v3 per-section keys are role-separated; MAC covers version/index/total/nonce/pack_id and plaintext; omission/duplication/reordering/missing pack_nonce/cross-key substitution fail closed in the normal case; per-section tag is verified before decompression/use.
- Mutable purpose-key wipe in `finally` is present; native-only zeroizes root key before memfd/dlopen; memory forensics/limitations are candidly documented (pre-wipe window; immutable CPython copies; single-host evidence).

## 6. Residual uncertainty / review limitations

- This is **AI-assisted**, not independent human cryptographic review. No human cryptographer has signed off; no independent reproduction or external test vectors beyond the repository's own tests were run.
- I did not perform a full production native build through the complete Cython/native pipeline, nor inspect `paper/main.pdf`/artifact bundle; the package omits those. Emitted-loader tests in the package use synthetic payloads and env-overridden checks.
- I did not validate the exact `cryptography` backend version/implementation or verify its RFC 8439 behavior independently beyond the basic interop tests in the package; I did not audit `encrypt/chacha20poly1305.py` as a separate implementation.
- I did not run multi-host, multi-process, fork/snapshot/clone nonce tests beyond the package's existing first-party tests; OS RNG state after VM snapshot/clone remains an operational risk.
- I did not perform side-channel measurements (timing/cache/power) or assess whether the pure-Python implementation leaks secret key material to a co-resident attacker; the code explicitly does not claim constant-time behavior.
- I did not review the entire 11k-line `pipeline.py` or all outer self-check/Merkle/provenance/loader-tamper controls; findings outside the crypto/loader path may exist. I did not audit the `honeypayload`/other layers beyond noting the open filed findings in the worktree.
- No formal proof of the custom section-layer construction or of the HKDF factor chain was attempted; security conclusions rely on standard assumptions and the code inspection/reproductions above.
- The review package's `MANIFEST.json` hashes were verified, but the package itself omits some repository files (e.g. `docs/security/REVIEW_FINDINGS_FILED.md`, `rollback.py`, `honeypayload.py`); I consulted the clean worktree at the same commit for context on F-1/F-6.

## 7. Final assessment: cryptographic maturity

**Assessment:** The **NXAE2 core is close to a defensible, well-structured authenticated-encryption profile** and is a clear improvement over the legacy NXS1/SHA-256-mask path under its stated threat model. The KDF schedule, envelope format, parser, AAD binding, tag-before-decrypt ordering, purpose separation, fail-closed v2 loader, and runtime-source parity are well designed and largely well implemented. The pure-Python primitive has a verified latent Poly1305 partial-block bug but the current AEAD MAC construction avoids it.

**The implementation is not yet cryptographically mature enough to claim independent review or production certification.** Before an external human cryptographer should certify it, I recommend:

1. Resolve or explicitly accept **F-1** (seeded section nonce/pack-id reuse) and **F-2** (emitted-loader v2/v1 section acceptance), with regression tests executing real v2 packs through the loader and same-seed section packs.
2. Make a clear trust-anchor decision for **F-3**: require signed/anchor-verified manifests, and/or stop presenting `metadata_mac` as public metadata integrity; fix `verify_manifest`'s unsigned-manifest `ok: True` behavior.
3. Fix **F-5** (root-key zeroization on section/fallback and native-package paths) and **F-6** (v2 rollback-root regression), and add corresponding tests.
4. Fix the latent **F-4** Poly1305 final-block bug and add non-aligned test vectors; enforce or remove **F-7**'s explicit-nonce escape hatch; length-frame/validate purpose (**F-8**).
5. Decide whether the pure-Python non-constant-time runtime is acceptable for the deployment threat model; if hostile co-resident timing attackers are in scope, require a vetted constant-time native implementation.
6. Commission a genuinely independent human cryptographic review and independent reproduction; until then, keep the "independent review NOT performed" status and treat the first-party tests/vectors as engineering evidence only.

**What remains uncertain:** the real-world entropy and custody of raw keys, licence material, operator shards, and release pins; whether operators ever reuse a build seed across changed payloads; the security of the outer loader/self-check/provenance machinery; side-channel behavior of the Python runtime; memory-residue behavior on production provisioned hosts and multiple platforms; and the correctness of the full production integration beyond the reviewed source paths. Those uncertainties should be resolved by operator policy, independent testing, and a human review before any production assurance claim.


## 11. Post-review remediation status (2026-12-22, AI-assisted implementer)

This addendum records remediation performed after the report above. It is
still **AI-assisted evidence, not an independent human review**.

| Finding | Disposition | Evidence |
|---|---|---|
| F-1 seeded section nonce/pack-id reuse | **Fixed**. Deterministic section nonces now bind key and payload digest via `nonce_base = SHA256("nx-section-nonce-base-v2:" || nonce_seed || "|key=" || key || "|payload=" || SHA256(payload))`; `pack_nonce = SHA256("nx-pack-nonce:" || nonce_base)[:16]`; per-section nonce uses `SHA256("nx-nonce:" || nonce_base || i)[:16]`. Same key+seed+payload remains reproducible; changed payload/key changes nonces and pack identity; cross-payload splice fails. | `obfuscator/section_split.py`; `tests/test_seed_reuse_finding.py`; updated worked vector in `tests/test_crypto_test_vectors.py` and `docs/security/CRYPTO_REVIEW_BUNDLE_STANDALONE.md` |
| F-2 emitted loader accepted spliceable v2/v1 | **Fixed**. All three emitted loaders refuse `v < 3` by default (and reject unknown versions); legacy v1/v2 compatibility is explicit via `allow_legacy_v2=True` (and is overridden by `require_v2=True`). `stream_join` likewise refuses non-v3 legacy packs unless `allow_legacy_v2=True`. Pipeline sections remain v3; v2-profile builds refuse legacy. | `obfuscator/section_split.py`; `tests/test_section_split.py::test_emitted_loaders_refuse_spliceable_v2_by_default_and_honor_opt_in`; `tests/test_crypto_v2_section_boundary.py`; `tests/test_section_substitution_finding.py` |
| F-3 `metadata_mac` unverified / unsigned manifest accepted | **Fixed for public verifier posture**. `verify_manifest` now rejects manifests carrying `crypto` metadata unless they are signed and verified against a trusted anchor (or the verifier is under trusted policy); unsigned crypto metadata is reported `ok: False, metadata_mac_verified: False`. Legacy non-crypto unsigned manifests keep the documented hash-only behavior. The metadata MAC remains build-root-keyed and is documented as not publicly verifiable; a signed manifest authenticates the entire metadata body via Ed25519. | `obfuscator/build_manifest.py`; `tests/test_crypto_profile_v2.py::test_unsigned_crypto_manifest_is_not_accepted_as_verified`; docs updated |
| F-4 Poly1305 partial final block | **Withdrawn as a false positive after RFC known-answer adjudication**. RFC 7539 §2.5.2 vector (`key=85d6be...f51b`, message `Cryptographic Forum Research Group`) produces `a8061dc1305136c6c22b8baf0c0127a9` with the original `block + b"\x01"` little-endian encoding. In little-endian, appending `0x01` immediately after the partial block places the `2^(8r)` bit exactly as RFC 8439 requires; zero-padding *before* `0x01` puts the bit at `2^128` and fails the RFC vector. No code change was made; a regression KAT test pins the RFC behavior. | `tests/test_crypto_profile_v2.py::test_poly1305_rfc8439_known_answer_partial_block`; `obfuscator/core/artifact_aead.py` unchanged |
| F-5 root PRK lifecycle gaps | **Fixed**. `_exec_fallback` calls `_nx_zeroize_key_material()` after unmarshal and before payload execution; native path calls it before memfd write/`CDLL` for all profiles (not only native-only); outer `finally` still clears on exit. | `obfuscator/core/pipeline.py`; `tests/test_crypto_profile_v2.py::test_v2_loader_wipes_root_before_dlopen_and_purpose_key_in_finally` |
| F-6 v2 rollback-root regression | **Fixed**. `_nx_v2_reconstruct_root` now sets `_NX_ROLLBACK_ROOT = SHA256("nx-rollback-root:" || salt)` from `_NX_CUSTOMER_SALT` or licence material before returning, matching legacy stable-lineage semantics where a salt/lineage exists. Unseeded/no-salt builds retain the existing fallback behavior. | `obfuscator/core/pipeline.py`; `tests/test_crypto_profile_v2.py::test_v2_rollback_lineage_root_uses_customer_salt`; `tests/test_rollback.py` |
| F-7 explicit nonce accepted without test-only flag | **Fixed**. `seal_envelope` raises `ValueError` when an explicit `nonce` is supplied without `_test_only_nonce=True`; internal random helpers pass the flag for their freshly generated nonces; tests updated. | `obfuscator/core/crypto_profile_v2.py`; `tests/test_crypto_profile_v2.py::test_explicit_nonce_requires_test_only_flag` |
| F-8 purpose not validated/length-framed | **Fixed by token validation**. `_nx_v2_expand_info` rejects empty, non-printable/space, and delimiter-containing (`|;=,`) purposes; existing internal literals pass; added negative tests. Length-framing the purpose remains a possible future wire-format hardening but ambiguity is prevented by delimiter exclusion. | `obfuscator/core/crypto_profile_v2.py`; `tests/test_crypto_profile_v2.py::test_purpose_key_rejects_delimiters_and_spaces` |
| F-9 seeded artifact-core nonce determinism | **Fixed for artifact-core sealing**. The core nonce is no longer an independent `_build_bytes("pipeline.pack.core-nonce", 12)` draw; it is derived as `HMAC-SHA256(encryption_key, "nixon-artifact-core-nonce-v1|" || compressed_core_plaintext)[:12]`. Same-input seeded rebuilds remain byte-reproducible; distinct plaintexts under the same seeded key get distinct nonces, avoiding key+nonce reuse. Historical G2 artifacts are static and unchanged. | `obfuscator/core/pipeline.py`; `tests/test_x7_unified_aead.py`; `tests/test_build_seed_policy.py`; `tests/test_crypto_profile_v2.py::test_f9_core_nonce_changes_with_plaintext_under_same_seed` |

Residual status: the AI-assisted review found no Critical/High defect in the
NXAE2 core; all actionable findings have either been fixed with regression
tests or, for F-4, withdrawn with RFC-vector evidence. An independent human
cryptographic review remains required and is **not** claimed.
