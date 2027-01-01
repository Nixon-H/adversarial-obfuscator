# Cryptographic Architecture V2 — `nx-crypto-v2`

**Status:** implemented built-in profile for new native builds (no new CLI
flag); local internal verification and engineering review performed;
**independent human cryptographic review NOT performed** (AI-assisted source review only). **Not used in the
historical Campaign G2 experiments.** Historical artifacts retain their
original `nx-g2-nxs1-v1` NXS1 semantics and hashes, and the internal legacy
path remains for compatibility tests/non-native packaging.

## 1. Goals and scope

`nx-crypto-v2` is a separately versioned cryptographic protection profile for
the native payload path. Native builds default to it automatically (no new
command-line flag): `--package native-only` and `--package native` select it
through the existing packaging flags. Historical G2 artifacts and the
internal legacy path keep `nx-g2-nxs1-v1` unchanged.

Objectives:

1. Authenticate native payload ciphertext and associated metadata with an
   established AEAD (ChaCha20-Poly1305, RFC 8439) and fail closed on any
   authentication or parse error.
2. Derive purpose- and context-specific keys with RFC 5869 HKDF-SHA256 using
   an explicit extract-and-expand schedule, versioned domain labels, and
   length-framed secret factors.
3. Bind immutable context (profile, format, KDF/AEAD identifiers, purpose,
   platform, build id, artifact class, public customer-salt digest, binding
   presence flags) into both the key derivation and AEAD associated data.
4. Use fresh random 96-bit nonces for every production NXAE2 envelope; never
   derive NXAE2 nonces from plaintext. (The separate artifact-core
   ChaCha20-Poly1305 path uses a keyed PRF of the sealed plaintext as its
   nonce so a seeded key cannot be paired with one nonce across changed
   payloads; see §7.)
5. Keep existing historical G2 artifacts and their NXS1/SHA-256-mask semantics
   untouched; the new profile must be selectable and identifiable in artifact
   metadata and the build manifest.
6. Narrow and measure the effective-key memory exposure window with mutable
   buffers, late purpose-key derivation, and explicit wipe points, without
   making unsupported zeroisation guarantees for CPython immutable objects.
7. Give external reviewers a self-contained specification, vectors, tests,
   threat model, and audit record.

Non-goals and explicit limits:

- The profile does not move trust off the client. The artifact still contains
  the material needed to derive the payload key when runtime secrets are
  present; a legitimate client must decrypt its own payload.
- AEAD does not prevent a privileged observer from reading plaintext after
  legitimate decryption, nor does it make client-side enforcement
  unpatchable.
- HKDF does not add entropy or repair weak input secrets.
- The profile has not been benchmarked against AI attackers and has no
  independent review yet.
- The historical G2 measurements remain measurements of NXS1, not of this
  profile.

## 2. Relationship to historical layers

| Layer | Historical G2 (`nx-g2-nxs1-v1`) | New `nx-crypto-v2` |
|---|---|---|
| Native payload envelope | NXS1 custom SHA-256 counter-mode XOR stream; magic `NXS1`; 16-byte digest-derived nonce; no tag/MAC; context affects nonce but is not checked on open | `NXAE` envelope v2; ChaCha20-Poly1305; fresh 96-bit random nonce; tag verified before decrypt; full header/context authenticated as AAD |
| Native payload key schedule | SHA-256 XOR mask chain over raw key, build id, customer/licence salt, operator shard transcript, release-pin mask | RFC 5869 HKDF-SHA256 extract/expand schedule with length-framed secret factors, explicit labels, purpose/context-specific 32-byte keys |
| Secret factors | Raw build key (XOR shares; optional split-bootstrap mask), customer/licence material, operator seal/table shards, release pin | Same secret material roles, but folded into the HKDF secret schedule instead of XOR masks; public metadata enters salt/info only |
| Runtime decoder | Pure-Python NXS1 streaming XOR; accepts legacy repeating-key XOR fallback | Stdlib-only pure-Python RFC 8439 verifier/decryptor only; legacy NXS1 decoder removed from v2 loader; no fallback |
| Artifact-core payload (non-hybrid/other packaging) | ChaCha20-Poly1305 `artifact_aead.py` (inactive in G2 native-only) | Unchanged for this task; separate path; not relabeled as v2 |
| String / section / licence / relay layers | Existing separate schemes | Not rewritten in this task; remain separate layers |
| Build manifest | Historical fields; optional `crypto` metadata now records profile | `crypto` field records profile `nx-crypto-v2`, format `NXAE2`, KDF/AEAD ids, public contexts, per-platform nonce/envelope metadata, and a keyed `metadata_mac` |

The v2 implementation deliberately does **not** alter the historical
`obfuscator/key_emit.py` legacy derivation, `obfuscator/core/utils.py` NXS1
functions, `obfuscator/core/artifact_aead.py` artifact-core AEAD, or default
loader emission. See `docs/CRYPTO_MIGRATION_HISTORY.md` for why previous
AEAD/HKDF work lived on other layers.

## 3. Components and source map

| Component | Path | Responsibility |
|---|---|---|
| Profile module | `obfuscator/core/crypto_profile_v2.py` | Constants, HKDF-SHA256, key schedule, canonical context, NXAE v2 envelope sealing/parsing/opening, metadata MAC, profile alias resolution, canonical pure-Python runtime source |
| Pure runtime source | `PURE_PYTHON_V2_RUNTIME_SOURCE` in module | Embeds `artifact_aead.PURE_PYTHON_AEAD_SOURCE` verbatim plus HKDF/envelope parsing/open functions; embedded verbatim into v2 loaders |
| Pipeline integration | `obfuscator/core/pipeline.py` | Default native profile selection in `default_crypto_profile_for_args`, v2 key-derivation branch, per-platform/fallback context map, envelope packing, loader runtime/helpers/branch emission, legacy decoder removal in v2, metadata sink |
| Manifest integration | `obfuscator/build_manifest.py`, pipeline manifest write call | Optional top-level `crypto` record in signed manifest body |
| CLI | existing `--package` flags only | No new flag; native/native-only builds select v2 by default; non-native builds keep existing path |
| Vectors | `tests/fixtures/crypto_profile_v2_vectors.json` | RFC 5869 cases 1–3, RFC 8439 vector, deterministic v2 envelope and key-schedule vectors (public test-only keys/nonces) |
| Tests | `tests/test_crypto_profile_v2.py` | KAT/interoperability, negative/tamper matrix, nonce policy, loader integration, factors, split-bootstrap, manifest, legacy compatibility |
| Example build | `examples/crypto_v2_demo.py`, `scripts/build_crypto_v2_example.py` | Reproducible build/verify procedure and recorded evidence |
| Forensics tools | `scripts/crypto_v2_memory_capture.py`, `scripts/analyze_crypto_v2_memory_capture.py`, `scripts/analyze_crypto_v2_memory_context.py` | Freeze capture, bounded key-residue analysis, and positive-controlled overlapping-fragment/transformed-copy/provisioning-input/allocation-context scanning |

## 4. Data flow

```mermaid
flowchart TD
  subgraph Build["Build time (trusted operator build environment)"]
    S[Source payload] --> C[Cython native blob]
    BK[Per-build raw key from build entropy authority] --> RK
    SF[Secret factors<br/>licence material, operator seal/table shards, release pin] --> RK
    BD[Public build_id + profile/context] --> RK
    RK["HKDF-Extract chain -> root PRK (32 B)"] --> PK["HKDF-Expand(purpose=native-payload,<br/>context, L=32)"]
    PK --> SEAL["cryptography ChaCha20-Poly1305<br/>fresh 96-bit random nonce"]
    C --> SEAL
    SEAL --> ENV["NXAE2 envelope:<br/>header(AAD) || ciphertext || tag"]
    ENV --> B64[Base64 into NATIVE_BLOBS]
    RK --> MM["HKDF purpose=artifact-metadata<br/>HMAC-SHA256 metadata_mac"]
    MM --> MAN[Manifest crypto record]
  end

  subgraph Runtime["Runtime loader (stdlib only)"]
    B64 --> DEC[Base64 decode candidate]
    SH[Embedded XOR shares + split-bootstrap mask] --> REC["Mutables + HKDF extract chain<br/>-> root PRK bytearray"]
    LIC[Licence token / operator shard files/env / release pin env] --> REC
    REC --> EXP["HKDF-Expand(purpose=native-payload,<br/>expected embedded context, L=32)<br/>mutable bytearray key"]
    EXP --> VERIFY["Parse NXAE2 header,<br/>check context, verify Poly1305 tag"]
    DEC --> VERIFY
    VERIFY -->|tag/parse/context fail| FAIL[Fail closed; no fallback; exit 78]
    VERIFY -->|tag ok| DECRYPT["In-place ChaCha20 decrypt -> mutable bytearray ELF"]
    DECRYPT --> WIPE["finally: wipe purpose key;<br/>then wipe root PRK before memfd/dlopen"]
    WIPE --> MEMFD[memfd + dlopen + payload]
  end
```

The parser verifies the tag over the full header (AAD) and ciphertext before
producing any plaintext. Decryption writes into a mutable `bytearray`
in-place, avoiding a full immutable plaintext copy in the emitted runtime.
The loader's existing outer integrity/provenance/rollback gates remain
separate defense layers and are not part of the AEAD boundary; the manifest
signature is separate from the loader envelope.

## 5. Key hierarchy and labels

The detailed schedule is specified in `docs/CRYPTO_KEY_LIFECYCLE_V2.md` and
`docs/CRYPTO_ENVELOPE_V2.md`. Summary:

1. **Root extraction**: `PRK0 = HKDF-Extract(SHA256("nx-crypto-v2|root-salt|v1\x00" || build_id), raw_key)`.
   `raw_key` is the 32-byte per-build key reconstructed from the emitted XOR
   shares (with the split-bootstrap mask R XORed in first when armed).
2. **Secret-factor chaining**: successive HKDF-Extract calls fold length-framed
   values for the fixed labels `licence`, `operator-seal`, `operator-table`,
   `release-pin`. Absent factors are encoded as empty values; presence flags
   are also bound in the public context. Public metadata is never treated as
   secret IKM.
3. **Purpose expansion**:
   `key = HKDF-Expand(PRK, "nx-crypto-v2|purpose=<purpose>|envelope=2|kdf=hkdf-sha256|aead=chacha20-poly1305|ctxlen=<n>|context=<context>", 32)`.
   Distinct purposes (`native-payload`, `artifact-metadata`) and distinct
   contexts produce independent keys; tests verify this.
4. **Context**: canonical delimiter-free ASCII string built by
   `canonical_context()` containing profile id, envelope version, format,
   KDF/AEAD names, purpose, platform, build id, artifact class, public
   customer-salt SHA-256 digest (or `none`), and binding presence flags. The
   full context string is carried in the envelope header and authenticated as
   part of AAD; it is required to match the loader's embedded expected context.
5. **Metadata MAC**: a distinct HKDF purpose key over the manifest metadata
   JSON provides an internal keyed integrity tag; the manifest itself is
   signed with the existing Ed25519 manifest path when configured.

Public salts (`build_id`, customer-salt digest) provide domain separation,
not secrecy; confidentiality rests on the secret factors and the per-build
root key, with the client-side limitation stated in the threat model.

### Factor entropy/assumption table (design-review input, not an entropy audit)

| Factor | Secret? | Intended role | Main concern / assumption |
|---|---|---|---|
| Per-build raw key | Yes | Primary keying material | Entropy from CSPRNG or configured seed; seed is keying material; shares do not hide it from a runtime holder |
| Licence material | Yes when bound | Access binding | Guessability/replay and correct token binding |
| Operator seal shard | Yes when configured | External secret factor | Custody/entropy; independence from table shard |
| Operator table shard | Yes when configured | External secret factor | Custody/entropy; independence from seal shard |
| Release pin | Yes when pin-bound | Release binding | Independent 32-byte secret; distribution/rotation/guessing resistance |
| Build identifier | No | Public salt/context | Must not be counted as entropy |
| Customer salt digest | No | Public context separation | Salt text is public; only its SHA-256 digest is bound |

Independent review must establish whether factor generation/storage makes the
claimed multi-factor properties hold, whether absent/low-entropy factors create
offline guessing opportunities, and whether purpose-key separation is adequate;
the first-party table above states intent, not an independent conclusion.

## 6. AEAD and backend evaluation

- **Selected primitive:** ChaCha20-Poly1305 (RFC 8439), 256-bit key, 96-bit
  nonce, 128-bit tag. It is well-specified, has RFC test vectors, is already
  used elsewhere in the repository (`artifact_aead.py`, `encrypt/`), and
  avoids AES hardware/software variability in a stdlib-only runtime.
- **Build-time sealing:** uses the maintained `cryptography` implementation
  (`ChaCha20Poly1305`), fails closed if the library is unavailable, and has
  no XOR fallback.
- **Runtime opening:** artifacts must run with the Python standard library
  only. The runtime uses the canonical pure-Python RFC 8439 primitive source
  from `artifact_aead.py` (single shared source, no fork), plus v2 HKDF and
  envelope parsing. It verifies the tag with `hmac.compare_digest` before
  decrypting. The pure-Python Poly1305 limb arithmetic is **not claimed
  constant-time**; timing/cache side channels remain outside the
  self-contained stdlib implementation's guarantee. Interoperability is
  tested against both `cryptography` and the separate first-party in-tree
  `encrypt/chacha20poly1305.py` implementation and RFC 8439 vectors; these
  are differential/interoperability checks, not independent cryptographic
  validation.
- **Alternative considered:** an audited native crypto dependency at runtime
  would improve side-channel posture, but would violate the artifact's
  stdlib-only deployment constraint and add a supply-chain dependency on
  every client. It remains a recommended option for a future deployment with
  controlled native packaging; the pure runtime is accepted here only under
  the client-side/limited-side-channel threat model and pending external
  review.
- **AES-256-GCM** was not selected because it is not active in the
  stdlib-only loader, its historical repository implementation was deleted as
  an unused tooling-only helper, and the pure-Python runtime path already has
  a cross-checked RFC 8439 primitive source. This is an engineering/profile
  selection, not a claim that AES-GCM is cryptographically inferior.

## 7. Nonce and replay design

- Production sealing APIs (`seal_envelope` with `nonce=None`,
  `seal_envelope_random`, `seal_with_root_random`) generate fresh
  `secrets.token_bytes(12)` per envelope. The production path has no nonce
  parameter on `seal_with_root_random`; explicit nonces exist only on the
  low-level `seal_envelope(..., nonce=...)` test-vector API.
- NXAE2 nonces are not derived from plaintext or context. Concurrency tests
  check 128/128 unique nonces; same-key rebuild gets a new random nonce. The
  artifact-core seal (a separate layer) derives its nonce as
  `HMAC-SHA256(encryption_key, "nixon-artifact-core-nonce-v1|" ||
  compressed_plaintext)[:12]`: same-input rebuilds stay reproducible, while
  distinct plaintexts under one seeded key get distinct nonces instead of a
  repeated key+nonce pair (AI-review finding F-9).
- The per-build key is itself fresh for unseeded builds; seeded builds
  derive deterministic key material through the build entropy authority,
  while v2 still draws a fresh random nonce per envelope. Therefore seeded v2
  builds are semantically equivalent but not byte-identical; deterministic
  reproducibility is provided by the pinned test vectors. Reusing a seed
  across entirely separate artifact generations is discouraged and remains a
  disclosed operator risk.
- Nonce collision probability for random 96-bit nonces is bounded by
  q(q-1)/2^97 for q envelopes under one derived key (about 2^-96 for q=2,
  2^-65 for q=2^16, and 2^-33 for q=2^32); it is **not** a deterministic
  uniqueness guarantee. In the default native-only build q=1 per
  platform/purpose key, and unseeded builds draw a fresh raw key. Deterministic
  seeded rebuilds can reuse a derived key across rebuilds, so operators must
  bound q or rotate keys/seeds; no persistent cross-host nonce ledger or
  stateful counter allocator is provided. Nonce generation uses
  `secrets.token_bytes(12)`; CSPRNG failure aborts sealing. Fork/restart
  behavior relies on OS CSPRNG state. Snapshot/clone is a measured operational
  boundary, not merely an untested assumption: in AI-assisted same-host
  QEMU/TCG memory-state migration-file trials without VM generation ID
  support, source and restored VMs repeated the first three to four
  post-restore `getrandom` outputs in five of five trials, while four
  vmgenid-enabled control trials showed no repetition (three with
  QMP-confirmed fresh restore GUIDs). A follow-up same-host loopback
  live-network migration study used a concurrent `-incoming` destination.
  Normal completed migration showed no overlapping output in nine of nine
  trials while the source remained paused (expected exact-state behavior,
  not clone-safety evidence). In deliberate post-migration execution forks,
  random outputs repeated in three of three trials without vmgenid and three
  of three fixed-same-GUID trials, but zero of three trials with fresh
  auto-generated destination GUIDs. See
  `docs/evidence/ai_assurance/vm_snapshot_nonce_extended.md` and
  `docs/evidence/ai_assurance/vm_live_migration_nonce.md`; these are bounded
  same-host results, not a cross-host guarantee. Independent-process
  (8 processes x 4 seals) and forked-child (8 children) nonce-uniqueness
  tests are in `tests/test_crypto_profile_v2.py`; they demonstrate uniqueness
  only over the tested process/fork workload, not a global cross-host
  guarantee.
- **Production seed/identity enforcement:** the benchmark/release seed-use
  ledger now serializes concurrent builders with a file lock, rejects
  cross-artifact seed reuse, and rejects same-artifact/same-seed rebuilds
  unless `NIXON_REPRODUCIBLE=1` explicitly selects reproducibility/debug mode.
  This is an operational guard, not a proof that no cloned environment can
  reuse a seed outside the ledger.
- AEAD does not itself prevent replay of a previously valid envelope.
  Artifact rollback/replay policy is handled by the existing separate rollback
  mark/provenance gates; the v2 envelope spec records this limitation rather
  than claiming replay protection it does not provide.

## 8. Profile selection, metadata, and compatibility

- Build: `python3 -m obfuscator.core.pipeline build payload.py --package
  native-only` (or `--package native`); no new flag is added or required.
- Native builds select `nx-crypto-v2` by default via
  `default_crypto_profile_for_args`; non-native/portable builds keep their
  existing path. Historical G2 artifacts and hashes are not modified.
- The v2 profile appears as:
  - artifact constants `_NX_CRYPTO_PROFILE = "nx-crypto-v2"`,
    `_NX_CRYPTO_ENVELOPE_VERSION = 2`, `_NX_CRYPTO_CONTEXTS`, embedded
    NXAE2 envelope magic and runtime source;
  - manifest top-level `crypto` record (`profile`, `profile_version`,
    `envelope_format`, `envelope_version`, `kdf`, `kdf_id`, `aead`,
    `aead_id`, `build_id`, `artifact_class`, `nonce_policy`, `key_schedule`,
    `contexts`, per-platform envelope metadata, `metadata_mac`);
  - generated loader no longer contains the legacy NXS1 decoder body (it is
    replaced with a fail-closed stub) and `FALLBACK_BLOB = "DISABLED"`.
- `--package native-only` is strictly fail-closed (no Python fallback, no
  NXS1 decoder). `--package native` keeps its existing fallback/section layer
  (section pack keyed by the v2 root PRK; non-section bytecode fallback gets
  an NXAE2 fallback envelope), with no NXS1 decoder in the v2 loader.
- Compatibility evidence: existing focused v1 tests continue to pass;
  `tests/test_crypto_profile_v2.py::test_historical_g2_default_profile_remains_nxs1`
  pins the internal legacy path; real default native-only and native builds
  were run and executed (see `docs/CRYPTO_V2_TEST_REPORT.md`).

## 9. Internal adversarial design review summary

Phase C review (full record in `docs/CRYPTO_V2_DESIGN_REVIEW.md`) questioned:
plaintext-derived nonces (rejected for NXAE2; random policy; artifact-core uses
a keyed PRF nonce), context omitted from AAD (fixed; header/AAD + KDF),
cross-profile downgrade (fixed; no legacy decoder, strict fatal path),
deterministic seed nonce reuse (NXAE2 envelope stays random; artifact-core
fixed with a keyed-PRF nonce),
key reuse across purposes (separate HKDF info labels), Python key copies
(reduced mutable copies/wipe points; immutable copies acknowledged),
licence/shard/pin factor ambiguity (length-framed factors + presence context),
manifest metadata unauthenticated (keyed metadata MAC + manifest signature),
parser ambiguity/oversize (fixed header, exact length, max context/ciphertext,
reserved flags reject), and the client-side key ceiling (documented, not
"solved").

## 10. Evidence and verification index

- `docs/CRYPTO_ENVELOPE_V2.md` — exact envelope specification and parser rules.
- `docs/CRYPTO_KEY_LIFECYCLE_V2.md` — key derivation, transfer, wipe points,
  measured memory capture results.
- `docs/CRYPTO_THREAT_MODEL_V2.md` — formal threat model and bounded claims.
- `docs/CRYPTO_MIGRATION_HISTORY.md` — historical commits and why previous
  AEAD/HKDF work was inactive in G2.
- `docs/CRYPTO_V2_DESIGN_REVIEW.md` — Phase C adversarial internal review.
- `docs/CRYPTO_V2_TEST_REPORT.md` — KAT/interoperability/negative/integration
  test results and exact commands.
- `docs/CRYPTO_V2_PERF_REPORT.md` and
  `docs/evidence/crypto_profile_v2/performance.json` — measured performance.
- `docs/CRYPTO_V2_MEMORY_FORENSICS.md`,
  `docs/evidence/crypto_profile_v2/memory_capture_summary.json`,
  `docs/evidence/crypto_profile_v2/memory_capture_context_scan.json`,
  `docs/evidence/crypto_profile_v2/memory_capture_production_context_scan.json`,
  `docs/evidence/crypto_profile_v2/full_production_spot_check.json`, and
  `docs/evidence/crypto_profile_v2/memory_capture_full_production_context_scan.json` — memory
  capture results, overlapping-fragment/transformed-copy/provisioning-input
  scan results and limitations.
- `docs/CRYPTO_V2_MIGRATION_GUIDE.md` — operator migration/compatibility.
- `docs/CRYPTO_V2_AUDIT_REPORT.md` — final path audit and unresolved issues.
- `docs/evidence/crypto_profile_v2/example_build.json` — example build record.
