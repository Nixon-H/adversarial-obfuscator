# Cryptographic Threat Model V2 — `nx-crypto-v2`

**Status:** internal threat model; independent review NOT performed. This
model applies to new native builds, which default to `nx-crypto-v2` with no
new flag. Historical Campaign G2 artifacts and results remain under the NXS1
threat model and are not retroactively covered by this document.

## 1. System and trust boundaries

```
Operator build environment (trusted by the client producer, not by an attacker)
  |  build-time raw key, optional licence material / operator shards / release pin
  v
Shipped artifact (untrusted host storage/network)
  |  NXAE2 envelope + embedded XOR shares + public build/context metadata
  v
Client process / loader (attacker-controlled host, but intended to execute payload)
  -> derives root PRK from secret factors, derives purpose key, authenticates/decrypts,
     stages ELF in memfd and dlopens native module
```

The profile protects integration/confidentiality of the native payload bytes
against an attacker who does **not** possess the required runtime secret
factors for that build. It does not create a server-side trust boundary: the
client holds or can derive every value needed to run the payload. The local
operator/build environment is assumed to be the trusted producer side; a
malicious build environment can always inject backdoors or exfiltrate keys
before packing.

## 2. Assets and security objectives

| Asset | Objective |
|---|---|
| Native payload plaintext (ELF/PE/Mach-O image) | Confidentiality before authorized loader use; integrity/authenticity of the sealed bytes |
| Envelope header/context (profile, platform, build id, bounds, nonce, ciphertext length) | Integrity/authenticity via AAD; no ambiguity or context confusion |
| Derived payload key / root PRK | Separation from other purposes/contexts; minimized lifetime; no accidental logging/embedding |
| Runtime secret factors (licence material, operator shards, release pin) | Not embedded in artifact (when external); required to derive correct key |
| Build manifest metadata | Internal keyed MAC (`metadata_mac`) and existing Ed25519 signature where configured; accurate profile identification |
| Historical G2 evidence/artifacts | Unchanged; no silent reinterpretation or hash drift |

## 3. Adversarial capabilities considered

| Adversary | Capabilities | Outcome under v2 design |
|---|---|---|
| Offline artifact-only static attacker | Can read/modify artifact text, extract shares/context/public metadata, inspect envelope; no runtime secrets | Cannot derive key without external secret factors when bound; if unbound, can reconstruct raw key from embedded shares (client-side ceiling) and decrypt — obfuscation, not secret confidentiality. Cannot forge/tamper ciphertext without tag failure (assuming key known only to authorized holder); modifying loader code is outside cryptographic guarantees and caught only by separate integrity gates. |
| Network/artifact tamperer | Bit-flips/modifies envelope, header, tag, context, ciphertext, truncates/extends | Parser rejects malformed/oversized/truncated shapes; AEAD tag verification rejects modifications before plaintext release; no downgrade to NXS1. |
| Cross-artifact/cross-platform attacker | Moves envelope from one platform/build/profile/context to another | Context mismatch or HKDF/key mismatch and tag failure. Build id and platform are bound in KDF info and AAD; profile/format/KDF/AEAD ids are authenticated. |
| Attacker with some but not all runtime factors | Has licence material or one shard or wrong/missing pin | Secret factors are length-framed in the HKDF extraction chain; derived key differs, AEAD fails closed. Legacy alias/precedence rules for pin remain documented; missing malformed pin fails before use. |
| Unprivileged local process attacker | Reads process environment/memory/host state only with normal OS permissions; cannot ptrace/read `/proc/pid/mem` due artifact hardening | PR_SET_DUMPABLE/RLIMIT_CORE/launch checks reduce casual recovery; secret env values remain readable to host controllers with sufficient privilege (explicit limit). |
| Privileged local/kernel/operator attacker | Can freeze process, read `/proc/pid/mem`, inspect environment, patch loader | Out of claimed boundary. Measured captures show pre-wipe key bytes in memory; v2 narrows/measures window but cannot guarantee erasure of immutable CPython objects; privileged observer can always recover plaintext after legitimate decryption. |
| Malicious build environment / compromised build runner | Controls compiler/pipeline/keys at build time | Out of cryptographic scope. Manifest/signature provenance is the mitigation; a compromised runner can produce validly signed malicious artifacts if it holds signing keys. |
| Host controller patching artifact/loader | Can edit Python loader, disable checks, re-sign if key available | Out of AEAD guarantee. AEAD protects the sealed payload bytes, not the loader's control flow; provenance/self-check/rollback gates raise cost but are not a hardware root of trust. |
| Replay attacker | Replays a previously valid envelope/artifact | Envelope AEAD does not include a freshness counter and does not prevent replay of a valid envelope. Existing artifact-level rollback mark/provenance policy is separate and not a cryptographic anti-replay proof. |
| Side-channel observer | Measures timing/cache/power/EM of pure-Python runtime | Pure-Python Poly1305/ChaCha arithmetic is **not constant-time** and not side-channel hardened; `hmac.compare_digest` protects only final tag equality. Build-time `cryptography` is used for sealing. For hostile co-resident timing attackers, a vetted native crypto implementation would be required. |
| Malicious input/parser attacker | Supplies oversized/truncated/malformed envelope/context to parser | Parser enforces fixed header, bounded context 1..1024, bounded ciphertext limit, exact total length and reserved flag zero; no fallback/auto-detect; errors bounded and fail closed. Denial of service (large but within limit input) is not prevented beyond limits; payload own limits apply. |
| Supply-chain attacker | Substitutes `cryptography`/Python/dependency or modifies build outputs | Build-time library failure aborts; manifest records dependency lock status and toolchain; report notes dependency drift warnings. No claim of reproducible binary build under random nonces or against a compromised build machine. |

## 4. What the v2 profile guarantees (under assumptions)

Assuming the build-time cryptography backend is correct, the derived key and
secret factors are not known to the attacker, the Python interpreter and
loader have not been tampered with before execution, and RFC 5869 / RFC 8439
are secure:

1. **Ciphertext integrity and authenticity**: any modification to the
   envelope header, context, nonce, ciphertext, tag or declared lengths causes
   either parser rejection or Poly1305 tag failure before any plaintext is
   released (no plaintext output on failure).
2. **Context/profile binding**: envelopes are accepted only for the intended
   profile `nx-crypto-v2`, envelope version 2, format `NXAE2`, KDF id 1, AEAD
   id 1, platform, build id, artifact class, customer-salt digest and binding
   flags embedded in the expected context; cross-platform/cross-profile
   substitution fails closed.
3. **Key separation**: native payload, artifact metadata, and distinct
   contexts/purposes use distinct HKDF-expanded 32-byte keys; independent
   secret factors are folded with fixed labels and length framing; absent
   factors encode as empty values and cannot be confused with a different
   factor value.
4. **Nonce uniqueness policy**: production uses fresh 96-bit random nonces per
   envelope (never plaintext-derived); test-only explicit nonces are clearly
   separated. No deterministic replay of previous ciphertext for a fresh
   build is produced by normal builds (except by external nonce collision,
   negligible probability).
5. **No downgrade**: v2 loader accepts only NXAE2 envelopes; legacy NXS1
   decoder is removed/fail-closed; native-only builds have no fallback,
   while `--package native` retains its existing fallback/section layer keyed
   from the v2 root PRK (NXAE2 for non-section fallback); authentication
   failure on the native payload does not downgrade through the NXS1 path.
6. **Metadata authenticity (internal)**: manifest `crypto` metadata carries a
   keyed `metadata_mac` under a distinct HKDF purpose key; signed manifests
   also carry the existing Ed25519 signature.
7. **Bounded parser behavior**: malformed/oversized/ambiguous inputs are
   rejected with ValueError; no automatic format guessing.

## 5. What the v2 profile does NOT guarantee

- **No server-side secrecy/client-side ceiling.** If an attacker has all
  runtime secret factors (or the artifact is built unbound and shares/context
  are sufficient), they can reconstruct the payload key and decrypt/execute
  the payload. The profile raises analysis/integrity cost; it is not DRM or a
  hardware trust boundary.
- **No protection after legitimate decryption.** An attacker who can inspect
  the process after plaintext release sees plaintext/memory; AEAD does not
  prevent this.
- **No guaranteed memory zeroisation.** CPython immutable `bytes`/`str`
  temporaries, interpreter heap copies, allocator retention, swap/core risks
  and hostile-host copying cannot be reliably wiped from pure Python. v2
  reduces mutable copies and wipes purpose/root buffers at explicit points,
  but measured captures still find raw root PRK and purpose key bytes in a
  pre-wipe worker region; see `docs/CRYPTO_V2_MEMORY_FORENSICS.md`.
  Positive-controlled overlapping-fragment/transformed-copy rescans found
  exact key-material copies only in the observed pre-wipe windows and found no
  partial-only raw fragments, no canonical hex16/base64-12 overlapping
  encoded key-material fragments or independent padded base64/base64url
  raw-fragment encodings, and no key-material copies in the scanned
  reversed/hex/base64/base64url/spaced/colon/UTF-16/UTF-32 forms. The
  pin+shard schema-v2 scan also measured supplied provisioning inputs: exact
  raw release-pin copies and canonical pin/shard hex-text copies persisted
  through the post-marker capture. The fuller-production signed/licence/
  local-chain scan additionally found exact licence-material input copies, one
  exact serialized licence-token copy per capture, and canonical table-shard
  hex-text copies persisting post-marker under the same
  bounded single-host conditions. That is consistent with environment/token
  provisioning and immutable/allocator residue; it is not a claim of
  post-start input erasure, and it is not a new privilege boundary for an
  attacker already able to inspect the process environment/memory. A
  controlled CPython allocator experiment found exact synthetic-key residue
  after immutable `bytes` objects were freed (6/6 minimal/GC captures,
  zero-refcount residue shape), while intentional same-size reuse eliminated
  it and wiped `bytearray` controls had zero hits. This bounded evidence is
  not proof of zero residue at all times/hosts, in unexamined
  representations/key-schedule state, or that any particular artifact hit was
  live versus allocator-retained. Scan targets are raw combined/root/purpose
  keys plus non-empty supplied provisioning inputs; pin/seal residue was
  measured in the pin+shard scan; licence/table-shard residue and exact
  serialized licence-token copies were measured in the fuller-production scan,
  while TOTP seed/code and non-exact/parsed licence-token representations
  remain unmeasured in this evidence.
- **No constant-time/side-channel guarantee.** Pure-Python RFC 8439 runtime
  arithmetic is not claimed constant-time; final tag comparison uses
  `compare_digest`, but polynomial arithmetic timing/cache leakage is outside
  scope. Build-time sealing uses `cryptography`; runtime uses stdlib-only
  source for deployment constraints.
- **No weak-secret repair.** HKDF expands/separates input secrets; it does
  not create entropy or fix low-entropy/guessable pins, shards or build keys.
  Operator pins/shards must come from a CSPRNG (existing validation floors
  are structural, not entropy proofs).
- **No unpatchable enforcement.** A local host controller can patch the
  loader, skip checks, or dump plaintext; AEAD protects envelope integrity,
  not loader control flow. Provenance/self-check/rollback gates are separate
  cost-raising controls.
- **No cryptographic replay protection.** Valid envelopes can be replayed;
  artifact-level rollback/provenance policy is separate.
- **No snapshot/clone nonce-uniqueness guarantee.** In AI-assisted same-host
  QEMU/TCG memory-state migration-file trials without VM generation ID
  support, source and restored VMs repeated the initial post-restore
  `getrandom` outputs in five of five trials; vmgenid-enabled controls showed
  no repetition when a fresh restore GUID was supplied. Follow-up same-host
  loopback live-network migration trials used a real concurrent destination:
  normal completed migration showed no overlap in nine of nine trials while
  the source remained paused (expected exact-state behavior), but deliberate
  post-migration execution forks repeated randomness in three of three trials
  without vmgenid and three of three fixed-same-GUID trials, versus zero of
  three with fresh auto-generated destination GUIDs. A cross-host KVM
  experiment replicated the contrast across a physical host boundary: five
  consecutive byte-identical cross-host nonce pairs without vmgenid versus
  zero overlap with fresh auto-generated GUIDs under identical emission
  geometry (`docs/evidence/ai_assurance/vm_xhost_migration_nonce.md`). This
  remains bounded operational evidence — one cross-host trial per direction,
  same instance type — not universal proof. Operators that
  clone VMs must configure generation-ID support/fresh IDs and still treat
  random nonces as collision-bound.
- **No protection against malicious build environment or supply-chain
  compromise** of build tools/signing keys; no reproducible-build claim for
  random-nonce v2 artifacts.
- **No AI-attacker resistance claim.** No v2 benchmark against AI attackers
  has been run; historical G2 results measured NXS1.
- **No independent review claim.** All analysis/tests are first-party
  internal validation until an external reviewer completes and records a
  review.

## 6. Threat-model mapping to mitigations/tests

| Threat | Mitigation | Evidence |
|---|---|---|
| Ciphertext tamper/truncation | ChaCha20-Poly1305 tag before decrypt; exact length parser; reject flags/versions | `tests/test_crypto_profile_v2.py::test_tamper_matrix_rejected_fail_closed`, `test_truncated_envelopes_rejected`, `test_malformed_lengths_and_identifiers_rejected` |
| Context substitution/cross-profile | Context in AAD and KDF info; expected context check; v2 rejects NXS1; legacy decoder removed | `test_wrong_key_nonce_and_context_rejected`, `test_context_substitution_and_cross_profile_rejection`, `test_v2_loader_rejects_nxs1_envelope_no_downgrade` |
| Key reuse | Separate HKDF purpose labels/context; tests distinct keys | `test_key_schedule_known_answer_and_separation` |
| Nonce reuse | Fresh random 12-byte nonce per seal; production helper has no nonce parameter; concurrency/process/fork tests; snapshot/clone remains an operational boundary with positive same-host memory-state reuse evidence absent VM generation ID and bounded vmgenid mitigation evidence | `test_nonce_policy_production_random_and_unique`, `test_nonce_uniqueness_under_concurrency`, `docs/evidence/ai_assurance/vm_snapshot_nonce_extended.md`, `docs/evidence/ai_assurance/vm_live_migration_nonce.md` |
| Missing/wrong runtime secret | Secret factors in HKDF chain; fail closed auth; strict pin validation | `test_v2_loader_key_factors_operator_shards`, `test_v2_loader_key_factors_release_pin` |
| Parser attacks | Bounded header/context/ciphertext lengths; no recursion; exact total length | negative tests above |
| Metadata tamper/confusion | Keyed metadata MAC + manifest field; profile/context recorded | `test_v2_metadata_mac_is_distinct_and_written_to_manifest` |
| Pre-wipe memory exposure | Mutable `bytearray` root; late purpose key; finally wipe; wipe root before memfd/dlopen | `test_v2_loader_wipes_root_before_dlopen_and_purpose_key_in_finally`, memory capture report |
| Historical compatibility break | Default remains v1; explicit profile selection; v1 tests unchanged | `test_historical_g2_default_profile_remains_nxs1`, existing suites |
| Privileged/host compromise | Explicitly out of scope; documented; measured capture limitations | `docs/CRYPTO_V2_MEMORY_FORENSICS.md`, limitations in this document |

## 7. Independent review requirements

Before claiming independent cryptographic validation, an external reviewer
should examine at minimum:

1. HKDF-SHA256 extract/expand implementation and RFC 5869 vectors; factor
   encoding/label schedule and public-salt treatment.
2. RFC 8439 pure-Python ChaCha20/Poly1305 implementation reuse (counter
   start/limits, Poly1305 clamping/padding/tag, AAD construction, tag-before-
   decrypt ordering) and its side-channel limitations; decide whether a
   vetted native runtime dependency is required for deployment.
3. Envelope parser canonicalization/overflow/length edge cases and downgrade
   resistance.
4. Nonce policy, seeded-build behavior, key rotation/rebuild assumptions,
   and whether explicit test-nonce API is sufficiently isolated.
5. Key lifecycle/memory capture evidence and honest residual limits.
6. Build/runtime parity, manifest metadata MAC/signature integration,
   supply-chain/trust assumptions and historical G2 compatibility.

Until such a review is recorded, all status statements must continue to say
**independent human cryptographic review has not been performed** (an AI-assisted source review is not a substitute).
