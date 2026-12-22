# Feature Catalog

**Status:** current implementation catalog, 2026-12-08; **amended
2026-12-19** (F-1 provenance-pin remediation stages 2–3). This document is the
feature-domain map of the repository: what each implemented feature does, the
mechanism visible in the implementation, how it is controlled, and what kind of
evidence supports it. It complements rather than replaces
[`ARCHITECTURE.md`](ARCHITECTURE.md), [`SECURITY_FEATURES.md`](SECURITY_FEATURES.md),
[`TRANSFORMS.md`](TRANSFORMS.md), and [`MODULE_REFERENCE.md`](MODULE_REFERENCE.md).

**Default posture.** The first 2026-12-08 security-default increment has
landed: protection passes are default-on, the individual `--no-<transform>`
opt-outs and the protection tokens under `--transforms` were removed, semantic
lowering defaults to `all`, and the source emitter defaults to O5. Further
consolidation may follow, so default statements here are current as of this
document date but still non-final. [`CLI.md`](CLI.md) remains the generated
spelling reference.

**2026-12-19 provenance amendment (F-1 stages 2–3).** The release pin is an
independent operator-distributed random secret, not the signing public key.
`NIXON_RELEASE_PIN` (exactly 32 bytes / 64 hex characters) supplies it at
build time and run time; only `sha256(pin)` is embedded as an unconditional
execution commitment gate ahead of the signature slots. Builds require
`NIXON_RELEASE_PIN` (the legacy alias `NIXON_PROVENANCE_PUBKEY` is a runtime-only
fallback consulted when the preferred variable is unset; the init wizard exports
the artifact signing public key as `NIXON_ARTEFACT_SIGN_PUBKEY`). A build also
rejects a pin equal to the configured artifact signing public key. Since stage
3 (`d606a35c`),
`sha256("nx-release-pin:" + pin)` is mixed into the effective payload key at
build and re-derived at run time, making the pin a genuine third
cryptographic factor: licence+shard without the pin decrypts to garbage.
Legacy embedded-key signature verification remains for no-pin backwards
compatibility as accident detection only. See
[`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §5.6 and commit range
`9a63342f`–`d606a35c`.

**2026-12-21 built-in native crypto profile amendment (`nx-crypto-v2`).**
Native builds (`--package native` / `--package native-only`) default to
`nx-crypto-v2` with no new flag: HKDF-SHA256 key schedule, fresh random 96-bit
nonces, ChaCha20-Poly1305 NXAE2 envelope with full header/context AAD,
tag-before-decrypt, strict native-only no-fallback (native package retains its
fallback/section layer), and manifest `crypto` metadata (including keyed
`metadata_mac`). It is locally tested (`tests/test_crypto_profile_v2.py`, 62
tests), documented in `docs/CRYPTO_ARCHITECTURE_V2.md` and companion V2 docs,
and is **not** used in historical Campaign G2 measurements. Historical G2
artifacts remain NXS1; independent cryptographic review is NOT PERFORMED and
no v2 AI-attacker benchmark exists.

**Citation convention.** Code citations use stable repo-relative
repo-relative file path plus `::` plus a symbol name and are validated with
`python3 scripts/verify/citation_check.py docs/FEATURES.md`.

---

## 1. How to read the evidence labels

| Label | Meaning |
|---|---|
| **Production / wired** | A supported build path invokes the feature. Wiring does not imply a measured security gain. |
| **Runtime gate** | Code emitted into the artifact evaluates the property at run time. Client-side gates raise attack cost but are patchable by a controlling host. |
| **Measured** | The repository contains execution evidence for the narrow claim stated. It is not a universal security proof. |
| **Implemented, evidence-capped** | Code and usually tests exist, but available evidence does not establish the stronger claim the name suggests. |
| **Research-only** | A research lane or instrumentation path. It must not be read as a product guarantee. |
| **Unwired / optional** | Implemented and sometimes tested, but not on a normal build path unless explicitly invoked. |

Two rules apply throughout. First, **a report is not protection**: verification
lanes measure or check; they do not make an artifact harder to break by
themselves. Second, **a missing signal is not success**: post-campaign
verification machinery distinguishes affirmative measured failure, absent
evidence, unsupported claims, and unmeasured surface instead of treating silence
as safety.

---

## 2. Top-level feature map

| Domain | Implementation centre | Normal position in the system |
|---|---|---|
| AST/source obfuscation | `obfuscator/core/transforms.py`, `obfuscator/core/sources.py` | source emitter and packed-loader pipeline |
| Optimization ladder | `obfuscator/opt_levels.py::ALL_FLAGS` | user-facing compilation posture |
| Semantic lowering | `obfuscator/lowering.py::resolve_families` | opt-in lowering path |
| Function virtualization | `obfuscator/vm_dispatch.py::VMDispatchTransformer` | wired hardening path in the current non-final default posture |
| Packed artifact cryptography | `obfuscator/core/artifact_aead.py`, `obfuscator/core/crypto_profile_v2.py`, `obfuscator/section_split.py`, `obfuscator/split_bootstrap.py` | packed-loader artifact production; native builds default to HKDF-SHA256 + ChaCha20-Poly1305 NXAE2 payloads via existing packaging flags (historical G2 artifacts remain NXS1; see `docs/CRYPTO_ARCHITECTURE_V2.md`) |
| Runtime integrity and access gates | `obfuscator/memguard.py`, `obfuscator/kill_ladder.py`, `obfuscator/licensing.py`, `obfuscator/hostguard.py` | emitted into generated loaders where enabled |
| Counter-REA/deception | `obfuscator/anti_rea.py::AntiReaInjector` plus focused modules | source-level counter-analysis families |
| Split execution/server trust | `obfuscator/remote_exec.py`, `obfuscator/cloudflare_remote.py` | remote transform and operator-side deployment |
| Attestation/provenance | `obfuscator/attestation.py`, `obfuscator/provenance.py`, `obfuscator/build_manifest.py` | build and artifact evidence chain |
| Verification/evidence lanes | `scripts/build.py::_VERIFY_CATALOG` | `--verify` namespace; measurement/reporting |
| Research lanes | `scripts/build.py::_RESEARCH_CATALOG` | `--research` namespace; experimental mechanisms |
| Adversarial validation | `scripts/transfer/artefact_gate.py`, `scripts/transfer/isolated_eval.py` | artifact exercise, comparison, and campaign evidence |

---

## 3. Source and AST transform catalog

The core transform registry is implemented in
`obfuscator/core/transforms.py`; application and ordering are mediated by
`obfuscator/core/sources.py::apply_ast_mutation` and the stage driver
`scripts/stages/stage01_obfuscate.py::stage_obfuscate`. The passes are syntax
or semantics-preserving rewrites except where explicitly documented otherwise;
their purpose is to change the attacker-visible representation, not to provide a
cryptographic boundary.

| Implementation | What it does mechanically | Control / wiring | Evidence posture |
|---|---|---|---|
| `obfuscator/core/transforms.py::TypeHintStripper` | Removes type annotations and related typing-only surface so annotation-driven intent recovery is unavailable. | transform pipeline | wired; representation change only |
| `obfuscator/core/transforms.py::ModuleConstSinking` | Moves eligible module-level string/bytes constants into the function bodies that use them, reducing a single module-level constant inventory. | opt-level-gated (`opt_level > 0` unless explicitly disabled) | wired; representation change only |
| `obfuscator/core/transforms.py::FStringLowering` | Rewrites f-string surface syntax into lower-level concatenation/format forms so high-level intent is less direct. | transform pipeline | wired |
| `obfuscator/core/transforms.py::ScopeAnalyzer` | Builds scope/binding information consumed by safe renaming and capture passes. | internal analysis pass | infrastructure |
| `obfuscator/core/transforms.py::SymbolRenamer` | Renames local/module-internal identifiers using scope analysis while preserving public and externally constrained names. | ladder / rename controls | wired; measured syntax transformation, not semantic proof |
| `obfuscator/core/transforms.py::StringLiteralObfuscator` | Replaces eligible string literals with decoded or encrypted representations rather than plaintext literals. | string transform controls | wired; confidentiality is limited because decoding machinery ships with the artifact |
| `obfuscator/core/transforms.py::BuiltinAliaser` | Introduces aliases for builtins so direct builtin names no longer dominate call sites. | `builtin_alias` option | wired opt-in (off unless requested) |
| `obfuscator/core/transforms.py::VariableCapture` | Implements capture/closure-style variable indirection. | no current production call site in `apply_ast_mutation` | implemented, currently unwired |
| `obfuscator/core/transforms.py::ASTMutator` | Applies small grammar-level rewrites that diversify the shape of equivalent code. | mutation/diversification controls | wired/research depending on path |
| `obfuscator/core/transforms.py::OpaquePredicateInjector` | Inserts branches guarded by predicates whose value is invariant to the implementation but not obvious syntactically. | canonical ladder posture; individual `--no-opaque-predicates` opt-out removed 2026-12-08 | wired; control-flow noise only |
| `obfuscator/core/transforms.py::InstructionSubstitutor` | Substitutes arithmetic/bitwise expressions with mixed Boolean-arithmetic identities at leveled intensity. | canonical ladder posture; individual `--no-mba-subs` opt-out removed 2026-12-08 | wired; regression-pinned MBA boolean correctness |
| `obfuscator/core/transforms.py::CallGraphObfuscator` | Rewrites portions of the call graph so direct caller/callee structure is less legible. | transform pipeline | wired; structural noise |
| `obfuscator/core/transforms.py::BogusExceptionHandler` | Adds exception-handling structure intended to mislead linear or decompiler reconstruction while preserving live behavior. | canonical ladder posture; individual `--no-bogus-exceptions` opt-out removed 2026-12-08 | wired; structural noise |
| `obfuscator/core/transforms.py::UnsafeCollector` | Implements collection of constructs that must not be aggressively rewritten. | no direct production call site found | implemented safety-support code, currently unwired |
| `obfuscator/core/transforms.py::VariableSplitter` | Splits selected values or variables into multiple pieces that are recombined at use sites. | data-transform family | wired |
| `obfuscator/core/transforms.py::ConstantUnfolder` | Rewrites small integer constants as arithmetic expressions, increasing the work needed to recover immediate constants. | transform pipeline | wired |
| `obfuscator/core/transforms.py::MetadataStripper` | Removes or rewrites metadata-bearing nodes/comments/doc surface where safe. | transform pipeline | wired |
| `obfuscator/core/transforms.py::UnicodeIdentifierEncoder` | Uses Unicode identifier confusability/encoding to reduce casual readability. | canonical ladder posture; individual `--no-unicode-ids` opt-out removed 2026-12-08 | wired; readability impact only |
| `obfuscator/core/transforms.py::DependencyScanner` | Implements import/dependency scanning. | no direct production call site found | implemented analysis utility, currently unwired |
| `obfuscator/core/transforms.py::CodeChecksumInjector` | Emits runtime checks that detect post-import replacement or mutation of protected functions. | integrity controls | runtime gate; client-side, not a trust boundary |
| `obfuscator/core/transforms.py::DynamicCodeGenerator` | Constructs portions of code dynamically rather than exposing the final source shape statically. | transform pipeline | evidence-capped; generated code must still exist at run time |
| `obfuscator/core/transforms.py::EnhancedJunkInserter` | Inserts junk/dead computation around real code paths. | anti-analysis controls | wired; cost-raising noise, no proof of analyst delay |
| `obfuscator/core/transforms.py::FunctionTransformer` | Implements function-level transformation scaffolding. | no direct production call site found | implemented support/experimental pass, currently unwired |
| `obfuscator/core/transforms.py::ReflectionObfuscator` | Implements replacement of direct access with reflective indirection. | no current production call site in `apply_ast_mutation` | implemented, currently unwired |
| `obfuscator/core/transforms.py::ControlFlowFlattener` | Reorganizes straight-line control flow into dispatcher-like flattened structure. | canonical ladder posture; individual `--no-cfg-flatten` opt-out removed 2026-12-08 | wired; measured syntax/CFG change, not dynamic-analysis resistance proof |
| `obfuscator/core/transforms.py::ExtendedArgBreaker` | Emits decompiler-hostile argument/call constructs designed to preserve runtime semantics while breaking naive recovery. | advanced transform path | implemented; evidence-capped |
| `obfuscator/core/transforms.py::TemporalRedundancyWrapper` | Wraps provably pure module-level functions in repeated-call consistency checks. | `temporal_redundancy` option (enabled unless explicitly disabled in the current non-final posture) | implemented; limited by the purity analysis in `obfuscator/core/transforms.py::is_pure_function` |

### 3.1 The 17-flag ladder

`obfuscator/opt_levels.py::resolve` maps levels 0–5 onto the canonical flag
set in `obfuscator/opt_levels.py::ALL_FLAGS`: six pipeline base flags plus
eleven extras. Level 0 deliberately enables none of the 17 optional flags;
always-on correctness and packaging passes can still change bytes, so
byte-identical output requires the skip path documented in
[`ARCHITECTURE.md`](ARCHITECTURE.md). The ladder controls representation and
cost, not cryptographic secrecy.

| Canonical ladder flag | Feature represented | Primary implementation evidence |
|---|---|---|
| `cfg_flatten` | control-flow flattening | `obfuscator/core/transforms.py::ControlFlowFlattener` |
| `opaque_predicates` | opaque predicate injection | `obfuscator/core/transforms.py::OpaquePredicateInjector` |
| `bogus_exceptions` | bogus exception structure | `obfuscator/core/transforms.py::BogusExceptionHandler` |
| `mba_subs` | mixed Boolean-arithmetic substitution | `obfuscator/core/transforms.py::InstructionSubstitutor` |
| `fragment_strings` | fragmented/encoded string surface | `obfuscator/core/transforms.py::StringLiteralObfuscator` |
| `unicode_ids` | Unicode identifier surface | `obfuscator/core/transforms.py::UnicodeIdentifierEncoder` |
| `junk` | junk/dead-code insertion | `obfuscator/core/transforms.py::EnhancedJunkInserter` |
| `decoys` | decoy/honey API and payload surface | `obfuscator/decoy_apis.py::SemanticDecoyApiInjector` |
| `minify` | metadata minimization family (`strip_meta` in the AST option vocabulary) | `obfuscator/core/transforms.py::MetadataStripper` |
| `const_unfold` | constant unfolding | `obfuscator/core/transforms.py::ConstantUnfolder` |
| `call_indirection` | call indirection/call-graph restructuring | `obfuscator/core/transforms.py::CallGraphObfuscator` |
| `reflection` | dynamic-code/reflection family (`dynamic_code` in the AST option vocabulary) | `obfuscator/core/transforms.py::DynamicCodeGenerator` |
| `dataflow` | affine/value/MBA data-flow encoding | `obfuscator/dataflow.py::obfuscate_dataflow` |
| `watermark` | watermark feature family; independent watermark implementations exist, but ladder membership alone is not proof that this AST path emits one | `obfuscator/core/pipeline.py::OPT_LEVEL_TO_AST` |
| `variant_pool` | variant-pool feature family; realization depends on the advanced-protection variant-pool stage, not mere ladder membership | `obfuscator/core/pipeline.py::OPT_LEVEL_TO_AST`, `irgen/variant_pool.py::generate_variants` |
| `fragmentation` | fragmentation feature family; implementation is downstream/research fragmentation machinery, not an automatic effect of the AST ladder bit | `obfuscator/core/pipeline.py::OPT_LEVEL_TO_AST`, `scripts/fragment/fragment_compiler.py::FragmentCompiler` |
| `provenance` | provenance feature family; realization depends on downstream provenance stages/gates, not mere ladder membership | `obfuscator/core/pipeline.py::OPT_LEVEL_TO_AST`, `obfuscator/provenance.py::verify_provenance` |

Exact level membership is intentionally not duplicated here; the authoritative
tables are `obfuscator/opt_levels.py::ALL_FLAGS` and
`obfuscator/opt_levels.py::resolve`, with spellings generated into
[`CLI.md`](CLI.md).


The implementation-evidence column is deliberately conservative for the four
high-level families (`watermark`, `variant_pool`, `fragmentation`,
`provenance`). `obfuscator/core/pipeline.py::OPT_LEVEL_TO_AST` maps canonical
names into the pipeline option vocabulary, but a bit in the ladder is not by
itself executable evidence that the corresponding downstream subsystem fired.
Reachability and runtime-truth lanes exist for exactly that distinction.


As of the 2026-12-08 posture increment the source emitter defaults to O5 and
the six per-transform `--no-*` spellings no longer exist. The ladder level is
therefore the remaining posture selector for those canonical transform bits;
"unconditional" in the implementation means no per-transform weakening flag,
not that an explicit minimal O0 debug build unknowingly receives the full O5
surface.

---

## 4. Semantic lowering and native kernels

Semantic lowering rewrites covered Python operations into `_nxk_*` kernel
calls — unconditional, every family, since the 2026-12-09 excision removed the
`--lowering` selector with the rest of the weakening surface. The
registry contains 20 families and 140 verified operations in
`obfuscator/lowering.py::resolve_families`; `obfuscator/lowering.py::lower_source` is
the AST rewrite, `obfuscator/lowering.py::emit_shim_import` emits the Python
kernel import, and `obfuscator/lowering.py::lower_source_self_contained` is the
self-contained variant used by the packed/source mutation path. The pure-Python
behavioral reference is the lowering shim; native code generation for the C path
is in `obfuscator/kernel_gen.py`, with the hand-optimized tier in
`obfuscator/kernel_fast.py`.

Measured Python-shim overhead is documented in
[`ARCHITECTURE.md`](ARCHITECTURE.md) §3.2 as **1.46×–3.84×** per family. That
measurement does not transfer to a native kernel claim. Lowering is therefore
best understood as representation shifting plus a native-compilation substrate,
not as a confidentiality mechanism.

---

## 5. Function virtualization

The VM-dispatch subsystem compiles selected Python functions into custom
bytecode and emits interpreters for them. Its two dispatcher organizations are:

| Family | Mechanism | Implementation |
|---|---|---|
| VM-A | switch-based dispatcher over the per-build permuted opcode space | `obfuscator/vm_dispatch.py::emit_vm_a` |
| VM-B | threaded-dispatcher organization with the same semantic substrate | `obfuscator/vm_dispatch.py::emit_vm_b` |

Important hardening mechanics verified in the implementation:

- `obfuscator/vm_dispatch.py::compile_function` performs the function-to-bytecode
  compilation; `obfuscator/vm_dispatch.py::virtualize_source` is the source-level
  entry point.
- Symbolic references carry explicit tags (`_REF_TAG_GLOBAL`/`"g"` and
  `_REF_TAG_ATTR`/`"a"`) so payload strings produced by renaming cannot be
  mistaken for global or attribute references.
- The builtins-carrier rewrite installs a collision-free alias rather than
  relying on a guessable fixed name; the emitted marker is
  `_shadowproof_emitted`.
- Module globals are captured in `_nx_vm_module_globals` after docstring and
  future-import prologues because an indirect Cython `builtins.globals()` form
  can observe the wrong frame.
- Generators and `yield from` have native handling in both dispatcher families;
  zero-argument `super()` is rewritten only in class-body methods where its
  implicit-cell semantics are defined.
- Strict consumers (`bytes`, `list`, `tuple`, `set`, `sum`, `min`, `max`,
  `sorted`) force eager generator-expression conversion; `any` and `all` are
  excluded because they are short-circuiting consumers.
- Opcode permutation and constant masking are seeded per build, so opcode
  numeric values are not a stable cross-build oracle.

Evidence posture: implemented and heavily regression-tested. In the current,
non-final default posture the packed/source pipeline enables function-level VM
dispatch by default (`a`, `b`, or seeded `alternate`; explicit level-0/minimal
configurations can still resolve it off), while the security-default
consolidation pass may further change the user-facing controls. Regardless of
that posture, virtualization changes the static artifact and raises reverse-
engineering cost; the interpreter and bytecode remain present in the client
artifact.

---

## 6. Cryptography, packaging, and plaintext-confinement architecture

### 6.1 Authenticated artifact core

`obfuscator/core/artifact_aead.py::seal_core_payload` seals artifact core
material with ChaCha20-Poly1305-style authenticated encryption, and
`obfuscator/core/artifact_aead.py::open_core_envelope_cryptography` performs
loader-side authentication/opening. The post-remediation boundary is explicit:
a tampered section ciphertext or authentication tag prints `artifact core
authentication failed` and terminates through the loader's **exit-6
authentication boundary** rather than entering the generic kill ladder. This is
implemented in the moving-decryption streaming path in
`obfuscator/core/pipeline.py` and is distinct from silent tamper kills.

`obfuscator/chacha20.py::aead_encrypt` and
`obfuscator/chacha20.py::aead_decrypt` provide the pure-Python RFC 8439-derived
primitive layer used where native cryptography is unavailable;
`obfuscator/chacha20.py::build_stub_decoder` emits the matching decoder stub.
The implementation is a compatibility primitive, not a claim that pure-Python
cryptography is desirable when audited native cryptography is available.

String encryption is a separate scoped layer:
`obfuscator/string_crypto.py::encrypt_string` and
`obfuscator/string_crypto.py::decrypt_string` implement ChaCha20 string sealing
with an explicit allowlist, `obfuscator/string_crypto.py::make_session` binds a
session, and `obfuscator/string_crypto.py::emit_decoder_source` emits the
loader decoder. The allowlist exists because not every string is safe to
transform; encrypted strings are representation protection, not a secret
boundary from the client that must decode them.

### 6.2 Section splitting, moving decryption, and compression envelopes

`obfuscator/section_split.py::split_sealed` divides payload material into
independently keyed sections. `obfuscator/section_split.py::stream_join` and
`obfuscator/section_split.py::stream_join_sealed` implement streaming join and
moving decryption: section plaintext is produced incrementally and need not
exist as one contiguous plaintext artifact buffer. `obfuscator/section_split.py::pack_json`
and `obfuscator/section_split.py::seal_joined` implement the packed container
forms, while `obfuscator/section_split.py::protect_after_load` handles post-load
protection state. `obfuscator/section_split.py::SealedSection` is the section
container abstraction.

The loader carries a compression-contest backend-ID envelope (`0x00` zlib,
`0x01` bz2, `0x02` lzma, `0x03` zstd) produced by the compression contest in
`obfuscator/compress_contest.py`. This is an efficiency/container feature, not
an authentication mechanism; authentication is the AEAD/envelope layer above.

### 6.3 Shamir bootstrap and key lifecycle

`obfuscator/split_bootstrap.py::split_bootstrap_key` implements the n=3,k=2
bootstrap-key split; `obfuscator/split_bootstrap.py::recover_bootstrap_key`
reconstructs it, and `obfuscator/split_bootstrap.py::emit_bootstrap_snippet`
emits the fragmented bootstrap decoder. The implementation uses a GF(251) hex
bridge and derives parity with `obfuscator/key_emit.py::derive_effective_key`.
`obfuscator/split_bootstrap.py::fragments_spread` controls fragment placement.

`obfuscator/key_emit.py::split_key` and `obfuscator/key_emit.py::combine_shares`
implement key-share emission/combination, `obfuscator/key_emit.py::apply_operator_key_mask`
applies the operator-controlled mask, and `obfuscator/key_emit.py::emit_key_loader`
emits loader key material handling. Seed splitting for reproducible builds is
handled by `obfuscator/key_emit.py::split_seed_for_build`. Regression coverage
pins use of cryptographically secure randomness for Shamir sharing rather than
predictable PRNG state.

### 6.4 Memory hardening, fork pivot, and anti-dump confinement

`obfuscator/memguard.py::emit_snippet` emits the memory-hardening prologue:
non-dumpable process state and zeroed core limits before sensitive material is
decoded. `obfuscator/memguard.py::emit_fork_guard` emits the pivot/worker fork
guard. The architectural ordering is invariant 8 in
[`ARCHITECTURE.md`](ARCHITECTURE.md): memory enforcement precedes the fork, and
the fork precedes blob/key/plaintext operations. Plaintext is intended to exist
only in a worker process that was born non-dumpable. The kernel reason this
ordering matters — a `/proc/<pid>/mem` descriptor opened before
`PR_SET_DUMPABLE` can continue reading — is documented in
[`SECURITY_FEATURES.md`](SECURITY_FEATURES.md) §3.3b.

`obfuscator/memlock.py::emit_snippet` adds page-locking against swap where the
platform permits it. The former read-only-after-load `mprotect` design was
removed as unsound; the implementation records `_NX_PAYLOAD_RO = False` rather
than silently pretending the protection exists.

### 6.5 Kill ladder and failure taxonomy

`obfuscator/kill_ladder.py::nx_kill` is the canonical fail-closed termination
primitive: key material is wiped and the process exits with code 137 through an
uncatchable path. `obfuscator/kill_ladder.py::emit_kill_snippet` emits the
loader form. The ladder is intentionally silent unless `NIXON_LADDER_DEBUG=1`
is present so an attacker cannot use distinct output to identify which check
fired.

The authentication boundary is deliberately different: authenticated-container
failure reports the authentication failure and exits with status 6. Treating
those two failures as interchangeable would either leak gate identity for
ordinary tamper checks or hide cryptographic authentication failure behind a
misleading generic kill.

### 6.6 Runtime state, snapshots, hooks, and hostile-host gates

| Feature | Mechanism | Control / evidence |
|---|---|---|
| Frozen stdlib snapshot | hashes selected interpreter/stdlib state and compares at load time | `obfuscator/frozen_snapshot.py::emit_snapshot_snippet`; runtime gate |
| Stdlib audit | fingerprints sensitive stdlib functions and detects replacement | `obfuscator/stdlib_verify.py::emit_audit_snippet`; runtime gate |
| Audit-hook plant detection | detects planted site-packages audit hooks and optional timing kill | `obfuscator/hook_detector.py::emit_snippet`; runtime gate |
| Hostguard | bind-once host state plus HMAC builtin check and isolated execution | `obfuscator/hostguard.py::emit_hostguard_snippet`; opt-in runtime gate |
| Driver blocklist | read-only hostile-driver/BYOVD enumeration; never loads drivers or IOCTLs | `obfuscator/driver_blocklist.py::emit_driver_snippet`; runtime gate |
| VM confidence score | scores virtualization indicators and can feed kill-on-detect policy | `obfuscator/vm_score.py::emit_loader_snippet`; report-only unless gated |
| Clock-interrupt bias | measures timing side-channel bias as a hostile-instrumentation signal | `obfuscator/clock_bias.py::clock_bias_check`; runtime/research signal |
| Pack-state validation | validates state digest for section packs | `obfuscator/pack_state.py::emit_state_check_snippet` |
| CFI checkpoints | emits expected-order checkpoint chain | `obfuscator/cfi.py::emit_snippet` and `obfuscator/cfi.py::mark_call` |
| Rollback support | stores/checks signed rollback marks for update failure recovery | `obfuscator/rollback.py::emit_rollback_snippet` |
| Native hardening checks | validates native-platform hardening expectations for PE/Mach-O artifacts | `obfuscator/native_harden.py::check` |

These are client-side gates. They are useful cost-raising and tamper-evidence
mechanisms, but [`../THREAT_MODEL.md`](../THREAT_MODEL.md) is authoritative for
the attacker classes against which they do and do not hold.

---

## 7. Licensing, identity, hardware binding, and access control

| Feature | Mechanism | Implementation / evidence |
|---|---|---|
| Ed25519 licence issuance | issuer signs canonical licence payloads | `obfuscator/licensing.py::issue` |
| Licence verification | verifies signature, expiry, constraints, and revocation state | `obfuscator/licensing.py::verify` |
| Token-as-key binding | token key material becomes required decryption material, so a missing token is absence of plaintext rather than a patchable permission branch | `--licence token=...`; `obfuscator/licensing.py::load_token` |
| Chain ownership check | resolves an ERC-721 owner through configured web3 chain specification | `obfuscator/licensing.py::chain_owner_of`, `obfuscator/licensing.py::parse_chain_spec` |
| Key rotation/revocation | issuer-controlled Ed25519-signed key lifecycle policy | `obfuscator/key_lifecycle.py::rotate_keys`, `obfuscator/key_lifecycle.py::check_revoked` |
| Replay protection | token identity ledger and key-version checks | `obfuscator/licence_replay.py::ReplayLedger`, `obfuscator/licence_replay.py::check_key_version` |
| Hardware fingerprint/lock | derives static HWID key material and encrypts/unlocks payload binding | `obfuscator/hwid_lock.py::derive_hwid_key`, `obfuscator/hwid_lock.py::lock_payload` |
| Hardware identity probe | stable machine fingerprint components without shelling out or random fallback identity | `obfuscator/hwid.py::machine_fingerprint_part` |
| Loader Ed25519 fallback | pure-stdlib verification when the loader cannot import external crypto | `obfuscator/ed25519_verify.py::verify` |
| Trial binding | MAC-bound deadline token, rollback detection, hardened state file | `obfuscator/trial_bind.py::check_and_update` |
| Name gate | artifact/name mapping and call rewrite gate | `obfuscator/name_gate.py::emit_gate_snippet` |
| Watermark refuse-to-run gate | verifies embedded watermark tag before execution | `obfuscator/watermark_gate.py::check_watermark` |
| Artifact TOTP access gate | RFC 6238 SHA-1/30-second/six-digit authenticator code, accepted in the current step plus/minus one step; missing, malformed, wrong, or stale input exits through the 137 kill ladder before licence lookup or payload-key recombination. Runtime input is `NX_TOTP_CODE`, with hidden interactive prompting on a TTY. | `--access totp`; `obfuscator/totp_gate.py::emit_totp_snippet`, `obfuscator/totp_gate.py::write_totp_enrollment`, primitive verification in `obfuscator/totp.py::verify_totp` |

The important architectural distinction is documented in
[`ARCHITECTURE.md`](ARCHITECTURE.md) §5.1: token-as-key is stronger than a
client-side permission check because required key material is absent. It still
does not solve a malicious customer who possesses the token; server-side split
execution is the stronger answer for secrets that matter.

---

## 8. Split execution, remote service, and phone approval

`obfuscator/remote_exec.py::remote` marks functions for remote execution;
`obfuscator/remote_exec.py::extract_remote_functions` removes implementations
from the client artifact, `obfuscator/remote_exec.py::stub_source` emits client
stubs, and `obfuscator/remote_exec.py::split_module` produces the split module
pair. Request/response authentication is implemented by
`obfuscator/remote_exec.py::sign_request` and
`obfuscator/remote_exec.py::verify_response`; endpoint policy is constrained by
`obfuscator/remote_exec.py::validate_endpoint`.

`obfuscator/cloudflare_remote.py::write_cloudflare_worker` generates the
Cloudflare Python Worker deployment. It derives per-customer credentials from a
worker-only master secret using
`obfuscator/cloudflare_remote.py::derive_customer_credentials`, supports
enrollment/admin secrets, revocation, quotas, WebAuthn/passkey enrollment,
phone approval, replay limitation for verified code pairs, and TOTP-failure
throttling. The TOTP primitive is RFC 6238 in `obfuscator/totp.py`; push
notification tickles are implemented in `obfuscator/webpush.py`.

This is the strongest implemented answer to client-side trust because the
implementation and secret decision move server-side for selected functions.
It applies only to functions actually extracted; unextracted client logic
remains client-side.

---

## 9. Counter-REA, deception, and LLM-analysis resistance

The counter-REA system is a family of source-level cost-raising mechanisms, not
one monolithic transformation. `obfuscator/anti_rea.py::AntiReaInjector` is the
injector/orchestrator. Individual families include:

| Family / implementation | Mechanism |
|---|---|
| `obfuscator/anti_rea.py::chaff_payloads` | emits plausible irrelevant payload material |
| `obfuscator/anti_rea.py::evidence_poison` | inserts misleading evidence-like artifacts |
| `obfuscator/anti_rea.py::canary_tokens` | plants leak/tripwire tokens |
| `obfuscator/anti_rea.py::url_differential_canaries` | differentiates canaries by URL/context |
| `obfuscator/anti_rea.py::compliance_notices` | inserts compliance-looking text that consumes analyst/model attention |
| `obfuscator/anti_rea.py::bpe_token_amplifier` | increases tokenization cost/noise for model analysis |
| `obfuscator/anti_rea.py::classifier_bait_triggers` | emits classifier-bait structure |
| `obfuscator/anti_rea.py::cognitive_armor_triggers` | inserts reasoning friction for automated analysis |
| `obfuscator/anti_rea.py::crash_trace_decoys` | emits plausible crash/trace false leads |
| `obfuscator/anti_rea.py::diagnostic_rabbit_holes` | emits diagnostic-looking dead ends |
| `obfuscator/anti_rea.py::shadow_business_logic` | creates plausible but non-authoritative business logic shadows |
| `obfuscator/anti_rea.py::aliasing_illusion` | confuses object/alias identity reasoning |
| `obfuscator/anti_rea.py::decoy_call_graph` | synthesizes misleading call-graph structure |
| `obfuscator/anti_rea.py::bait_procedures` | emits bait procedures with plausible behavior |
| `obfuscator/anti_rea.py::diff_noise_blocks` | increases diff noise between variants |
| `obfuscator/anti_rea.py::prompt_completion_poison` | targets prompt-completion/model extraction behavior |
| `obfuscator/anti_rea.py::obligation_flood` | floods obligation/checklist reasoning |
| `obfuscator/attention_poison.py::AttentionPoisonInjector` | attention-sink structures for LLM reading |
| `obfuscator/reasoning_traps.py::ReasoningLoopInjector` | circular dependency/reasoning loops |
| `obfuscator/decoy_apis.py::SemanticDecoyApiInjector` | plausible decoy APIs with semantic shape |
| `obfuscator/honeypayload.py::emit_honey_snippet` | seals plausible decoy payload material beside the real payload |
| `obfuscator/llm_resilient.py::ContextCollapseObfuscator` | context-collapse transformations targeted at model analysis |
| `obfuscator/llm_resilient.py::HoneyFunctionInjector` | honey functions with real algorithm bodies rather than empty stubs |
| `obfuscator/llm_fingerprint.py::LLMFingerprinter` | embeds model-detectable AST signatures for fingerprint experiments |
| `obfuscator/function_intent.py::FunctionIntentObfuscator` | renames/shapes functions according to inferred intent |
| `obfuscator/timing_traps.py::inject_timing_checks` | timing-analysis traps |
| `obfuscator/replay_poison.py::inject_entropy_branches` | entropy/branch structures intended to poison replay and analysis assumptions |
| `obfuscator/replay_poison.py::inject_cfg_poisoning` | CFG-poisoning structures for replay/decompilation confusion |
| `obfuscator/adversarial.py::inject_adversarial_code` | adversarial dead code and prompt-injection material |

Evidence posture: implemented and on part of the maximum/counter-REA surface in
the current non-final posture, but the correct claim is cost-raising deception,
not a quantified guarantee of analyst or model failure. Benchmark lanes measure
specific models/configurations only.

---

## 10. Diversification, representation, and structural mutation

| Feature | Mechanism | Implementation |
|---|---|---|
| Data-flow obfuscation | affine encodings, value splitting, MBA value encoding | `obfuscator/dataflow.py::obfuscate_dataflow` |
| Representation diversification | diversified equivalent source representations | `obfuscator/rep_diversify.py::RepDiversifier` |
| Deterministic container reorder | chunk reordering plus substitution container | `obfuscator/reorder_pack.py::pack_container` |
| Residue randomization | randomized fixed-literal residue mapping | `obfuscator/residue_random.py::apply_residue` |
| Internal method discovery | locates internal methods safe for rename treatment | `obfuscator/internal_rename.py::find_internal_methods` |
| Provenance string rewriting | scans/replaces error strings, protocol strings, algorithmic constants, and library-call surface | `obfuscator/provenance.py::verify_provenance` |
| Whitebox-flow entanglement | entangles whitebox lookup structure with control flow | `obfuscator/flow_entangle.py::WhiteboxFlowEntangler` |
| Speculation-resistant coding patterns | rewrites selected code into speculation-conscious forms | `obfuscator/speculation_obfuscation.py::SpeculationObfuscator` |
| Adaptive rewrite machinery | feedback-directed rewrite/diversification support | `obfuscator/adaptive_rewriter.py` |

In the current non-final posture data-layout obfuscation (level 3),
function-intent renaming, and speculation-resistant rewriting are unconditional
protection passes rather than `--transforms` tokens. Structure randomization is
explicitly not part of that protection set because its output is a build sidecar
with no artifact consumer; it remains a research lane. These passes are
generally representation/cost features. They must not be counted as
cryptographic confidentiality or proof of semantic preservation.

---

## 11. Attestation, provenance, update, and supply-chain evidence

| Feature | Mechanism | Wiring / evidence |
|---|---|---|
| Artifact signing | signs canonical artifact content | `obfuscator/attestation.py::sign_artefact`; wired |
| Artifact stamping | embeds attestation/stamp metadata | `obfuscator/attestation.py::stamp_artefact`; wired |
| Load-time attestation availability | loader checks whether verification support is present | `obfuscator/attestation.py::verify_at_load_available` |
| Build manifest | canonical signed build manifest for artifact provenance | `obfuscator/build_manifest.py::build_manifest`, `obfuscator/build_manifest.py::verify_manifest` |
| Farm-runner attestation | verifies claims about what a remote runner built | `obfuscator/runner_attest.py` |
| Dependency guard | verifies dependency pins against lock hashes at build time | `obfuscator/dep_guard.py` |
| Authenticode signing | Windows PE digest/signing helpers | `obfuscator/authenticode.py::sign_pe`; platform-specific |
| Authenticode verification | validates PE signature bytes | `obfuscator/authenticode_verify.py::verify_pe_signature`; platform-specific |
| Remote challenge-response attestation | artifact digest challenge/response over a channel; explicitly not TPM or hardware attestation | `obfuscator/remote_attest.py::make_challenge`; implemented but unwired on normal path |
| Secure update | monotonic anti-downgrade sequence plus publisher-signed minimum sequence | `obfuscator/secure_update.py::verify_update`; implemented but unwired on normal path |
| Provenance verification | scans artifact/source for provenance leaks | `obfuscator/provenance.py::verify_provenance` |
| Release-pin commitment gate | unconditional SHA-256 commitment check over the independent out-of-band release pin, ahead of signature slots; missing/wrong/commitment-as-pin refused; `NIXON_RELEASE_PIN` build input | `obfuscator/attestation.py::emit_snippet`; wired; regression-pinned by `tests/test_provenance_pin.py` |
| Pin-bound payload key derivation | mixes `sha256("nx-release-pin:" + pin)` into the effective payload key at build and re-derives the same mask at run time; pin-free builds keep the legacy identity | `obfuscator/key_emit.py::apply_pin_key_mask`; wired via `obfuscator/core/pipeline.py` and emitted `_nx_customer_mask`; verified on a fresh pinned build (no/wrong pin garbage; correct pin byte-exact ELF); regression-pinned |

Attestation here is software provenance/evidence. It is not a hardware root of
trust and must not be described as one.

---

## 12. Artifact behavioral-equivalence and isolated-evidence machinery

Three pieces of transfer machinery are central to the post-remediation evidence
model:

1. `scripts/transfer/artefact_gate.py` compiles, imports, and exercises every
   generated artifact. Its verdict vectors compare per-property behavior with
   the original module and preserve explicit false votes (`F`) instead of
   collapsing them into passes. Vacuous properties are labelled through
   bytecode analysis rather than counted as successful evidence, and
   `gate-count.json` is written atomically with provenance.
2. `scripts/transfer/isolated_eval.py` executes reference and artifact cells in
   fresh short-lived subprocesses. Timeouts and kills are recorded as honest
   error evidence; only inert JSON crosses the process boundary. Exception type
   is part of behavioral outcome, not an invisible difference.
3. `scripts/transfer/candidate_universe.py` limits candidates to functions
   actually defined by the artifact, deduplicates aliases by code-object
   identity, applies arity-compatible zero-cost filtering, and generates a
   bounded deterministic set of boundary mutants.

These mechanisms are evidence gates. They improve confidence that the artifact
still behaves like the input for measured cases; they do not prove universal
semantic equivalence.

---

## 13. `--verify` lane catalog

The 64 verification names below are registered in
`scripts/build.py::_VERIFY_CATALOG`; parameter parsing and negation semantics
are handled by `scripts/build.py::_run_report_namespace`. `all` expands inline
and excludes mutating entries; `no-<name>` negates an expansion or explicit
entry. These lanes produce reports, measurements, artifacts, or enforcement
results. They are not runtime protections.

| Lane | What the lane does | Evidence level / implementation anchor |
|---|---|---|
| `analyst-time` | estimates analyst effort using calibrated model inputs | evidence-capped estimate; `scripts/evaluation/analyst_time.py::AnalystTimeEstimator` |
| `assumptions-report` | reports registered security assumptions and whether they are checked | assumption inventory; `scripts/assumptions/tracker.py::Assumption` |
| `attack-corpus` | records/generated attack corpus entries for reuse | attack evidence store; `scripts/attack_corpus/corpus.py::AttackCorpus` |
| `attack-surface` | enumerates exposed artifact/build attack surface entries | inventory; `scripts/attack_surface/enumerator.py::AttackSurfaceEntry` |
| `benchmark` | runs configured benchmark evaluation lane | measured only for executed configuration; `scripts/benchmark/llm_api.py::LLMEvaluator` |
| `benchmark-integrity` | validates benchmark evidence integrity and invalid-record separation | evidence hygiene; `scripts/build.py::_VERIFY_CATALOG` |
| `benchmark-report` | formats benchmark outcomes into report artifacts | report generation; `scripts/benchmark/report.py::BenchmarkReport` |
| `capture-attacks` | captures attack attempts/results for later replay | evidence collection; `scripts/attack_replay/capture.py::capture_attack` |
| `claim-verification` | scans claims and cross-references evidence | claim hygiene; `scripts/claim_verifier/verifier.py::check_evidence` |
| `classify` | classifies functions for protection strategy selection | analysis input; `scripts/classification/function_classifier.py::FunctionClassifier` |
| `classify-features` | classifies feature/protection coverage and wiring | inventory; `scripts/build.py::_VERIFY_CATALOG` |
| `confidence-interval` | computes uncertainty intervals for security metrics | statistical reporting; `scripts/confidence/interval.py::SecurityConfidenceInterval` |
| `context-saturation` | measures context saturation effects for model analysis | benchmark/measurement; `scripts/metrics/context_saturation.py::ContextSaturationMetrics` |
| `cost-model` | evaluates economic cost model assumptions | modelled estimate; `scripts/evaluation/economic_model.py::EconomicAttackModel` |
| `coverage-map` | maps protection coverage across functions/IR | coverage evidence; `scripts/coverage/coverage_map.py::FunctionCoverage` |
| `dependency-graph` | validates dependency structure and build graph consistency | structural validation; `scripts/dependency_graph/validator.py::DependencyReport` |
| `drift-check` | checks for documentation/config/evidence drift | consistency check; `scripts/drift/detector.py::detect_drift` |
| `embed-proof` | embeds generated proof certificate metadata where supported | proof artifact plumbing; `scripts/proofs/proof_carrying.py::ProofCertificate` |
| `emit-certificates` | emits proof/verification certificates | certificate generation; `scripts/proofs/proof_carrying.py::ProofCertificate` |
| `eval-summary` | summarizes evaluation outputs | report aggregation; `scripts/evaluation/summary_report.py::EvaluationSummary` |
| `evaluate` | runs unified evaluation report collection | multi-metric report; `scripts/evaluation/unified_report.py::collect_cfg_entropy` |
| `evidence-completeness` | scores whether claims have required evidence categories | evidence completeness; `scripts/evidence_completeness/scorer.py::ClaimEvidence` |
| `evidence-ledger` | persists claim/evidence entries in a ledger | evidence chain; `scripts/evidence/ledger.py::ClaimEntry` |
| `feature-effectiveness` | measures or aggregates per-feature effectiveness | measured only where execution data exists; `scripts/feature_effectiveness/scorer.py::FeatureEffectivenessScorer` |
| `generate-artifacts` | generates verification/reproducibility artifacts and tables | artifact production; `scripts/artifacts/builder.py::ArtifactBuilder` |
| `independent-review` | runs independent reviewer over generated evidence | second-pass review; `scripts/independent_review/reviewer.py::IndependentReviewer` |
| `invariant-engine` | checks architectural invariants | invariant validation; `scripts/invariant_engine/engine.py::InvariantViolation` |
| `knowledge-base` | records/query reusable security knowledge entries | knowledge store; `scripts/knowledge_base/database.py::KnowledgeEntry` |
| `knowledge-graph` | builds feature/evidence knowledge graph | relational evidence; `scripts/knowledge_graph/builder.py::build_knowledge_graph` |
| `longitudinal-tracking` | compares measurements across time/campaigns | trend evidence; `scripts/longitudinal_tracking/tracker.py::LongitudinalTracker` |
| `metrics` | computes resilience/security metrics for a build | measurement/report; `scripts/metrics/resilience.py::ResilienceMetrics` |
| `multi-tool` | evaluates/resimulates resistance across multiple reverse-engineering tool profiles | evidence-capped, partly simulated; `scripts/evaluation/multi_tool.py::MultiToolEvaluator` |
| `plaintext-exposure` | measures windows/amount of plaintext exposure | exposure measurement; `scripts/exposure/metric.py::ExposureReport` |
| `proof-carrying` | attaches proof-carrying metadata to transformations | proof artifact plumbing; `scripts/proofs/proof_carrying.py::ProofCertificate` |
| `proof-coverage` | scans/aggregates which transformations carry proof evidence | coverage, not proof itself; `scripts/proof_coverage/scanner.py::ProofCoverageScanner` |
| `proof-soundness` | mutates code/proofs to test whether proof machinery detects invalid claims | soundness harness; `scripts/proof_soundness/harness.py::SoundnessTest` |
| `protection-roi` | computes cost/benefit estimates for protections | modelled estimate; `scripts/protection_roi/engine.py::ProtectionROIEngine` |
| `prove-fragments` | generates/checks fragment safety proof artifacts | scoped proof support; `scripts/proofs/fragment_safety.py::FragmentProof` |
| `prove-vm` | generates/checks VM correctness proof artifacts | scoped proof support; `scripts/proofs/vm_correctness.py::VmProof` |
| `reachability-report` | verifies whether feature implementations are reachable from controls | wiring evidence; `scripts/reachability/analyzer.py::ReachabilityStatus` |
| `reality-score` | scores implemented reality vs claim surface | evidence discipline; `scripts/reality/scorer.py::FeatureReality` |
| `release-confidence` | aggregates release confidence factors | release gate evidence; `scripts/release_confidence/scorer.py::PerFactorScore` |
| `replay-attacks` | replays captured attacks against current artifacts | adversarial regression evidence; `scripts/attack_replay/replay.py::replay_attack` |
| `reproducibility-score` | checks and scores rebuild equivalence | reproducibility evidence; `scripts/reproducibility/checker.py::verify_rebuild_equivalence` |
| `retirement-report` | classifies features for keep/monitor/deprecate/retire using measured evidence only | measured-evidence governance; `scripts/feature_retirement/analyzer.py::RetirementStatus` |
| `runtime-truth` | records executed-stage runtime traces through `sys.settrace`; static shape is only a site map | strongest runtime evidence model; `scripts/runtime_truth/monitor.py::StageTracer` |
| `security-debt` | computes security debt index and tracked debt items | governance metric; `scripts/security_debt/scorer.py::SecurityDebtReport` |
| `security-gates` | evaluates configured release/security gates | enforcement report; `scripts/security_regression/gate.py::SecurityGate` |
| `self-check` | runs the ten-category self-checker | internal consistency/evidence audit; `scripts/self_check/checker.py::SelfChecker` |
| `semantic-leakage` | computes structural/semantic leakage metrics, including exact bounded graph isomorphism where applicable | measurement; `scripts/leakage/metrics.py::digraphs_isomorphic` |
| `silent-fallback` | detects silent fallback/downgrade patterns | fail-closed hygiene; `scripts/silent_fallback/detector.py::Classification` |
| `survivability` | evaluates protection/watermark survival under transformations or attacks | measured only for exercised probes; `scripts/evaluation/survivability.py::SurvivabilityResult` |
| `threat-coverage` | maps threat-model rows to evidence state | threat coverage governance; `scripts/threat_coverage/mapper.py::ThreatDef` |
| `trust-boundary` | maps where trust decisions occur | architectural evidence; `scripts/trust_boundary/mapper.py::BoundaryEntry` |
| `update-baseline` | mutates the security-gate baseline; deliberately excluded from `all` | mutating maintenance lane; `scripts/build.py::_run_report_namespace` |
| `verification-bundle` | emits bundled verification evidence | report bundle; `scripts/artifacts/bundler.py::ReproducibilityBundle` |
| `verification-diversity` | checks diversity/independence of verification evidence | anti-single-oracle control; `scripts/verification_diversity/diversity.py::VerificationDiversityAnalyzer` |
| `verify-jit` | checks JIT/reassembly claims where implemented | scoped validation; `scripts/proofs/jit_reassembly.py::JITProof` |
| `verify-mba` | validates MBA substitution correctness | focused correctness validation; `scripts/build.py::_VERIFY_CATALOG` (lane registration; validator is pipeline-local) |
| `verify-mutations` | validates mutation safety/correctness | mutation validation; `scripts/proofs/mutation_safety.py::MutationProof` |
| `verify-preservation` | checks semantic preservation for pipeline outputs | behavioral/scoped preservation evidence; `scripts/proofs/semantic_preservation.py::PreservationProof` |
| `verify-preservation-formal` | runs formal/SMT-backed preservation checks where encodable | scoped formal evidence; `scripts/validation/equivalence.py::EquivalenceChecker`, `scripts/validation/ir_to_smt.py::IRToSMT` |
| `verify-watermark` | verifies watermark presence/integrity | watermark validation; `scripts/watermark/semantic_watermark.py::extract_ssa_phi_watermark` |
| `verify-watermark-survivability` | evaluates watermark survival claims | scoped survivability evidence; `scripts/proofs/watermark_survivability.py::WatermarkProof` |

---

## 14. `--research` lane catalog

The 57 research names below are registered in
`scripts/build.py::_RESEARCH_CATALOG`. In the current non-final posture a small
set of non-destructive evidence-producing lanes (`gpu-hybrid`,
`uarch-watermark`, `uarch-diversity`, `fhe-vm`, `io-research`, `kernel-assist`,
and `rop`) is default-on through `scripts/build.py::_RESEARCH_DEFAULT_ON`;
explicit `no-` names disable them. This is a build/evidence posture, not a
claim that these mechanisms protect shipping artifacts.

| Lane | Implemented subject | Evidence posture / anchor |
|---|---|---|
| `adaptive` | adaptive rewrite/protection selection experiments | research; `obfuscator/adaptive_rewriter.py` |
| `adaptive-adversarial` | adversarially adaptive rewrite loop | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `adaptive-classifier-loop` | classifier-feedback protection loop | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `adversarial-bench` | adversarial benchmark generation/execution | measurement lane; `scripts/adversarial_bench/generator.py::AdversarialBenchGenerator` |
| `adversarial-loop` | iterative adversarial evaluation loop | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `ai-guided-diversity` | AI/model-guided diversity generation | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `apply-synthesis` | applies synthesis planner output | research scaffold; `scripts/synthesis/engine.py` |
| `attestation` | distributed/research attestation experiments | research; `scripts/distributed/dist_attestation.py::DistributedAttestation` |
| `cfg-mutation` | control-flow-graph variant generation | IR research; `scripts/stages/stage11_cfg_mutation.py::stage_cfg_mutation` |
| `challenge-response` | challenge-response protocol experiments | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `class-dispatch` | dispatch structure variants for classes | research; `scripts/stages/stage_class_dispatch.py::stage_class_dispatch` |
| `code-genome` | evolutionary code-variant search | research scaffold; `scripts/stages/stage16_code_genome.py::stage_code_genome` |
| `cpu-port` | CPU portability/lowering experiments | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `cross-process` | cross-process fragment chain/binding | research; `scripts/distributed/cross_process.py::CrossProcessBinder` |
| `crypto-binding` | fragment-bound key evolution/validation | research validation; `scripts/binding/crypto_binding.py::CryptoFragmentBinder` |
| `dist-attestation` | multi-node attestation simulation/experiment | research; `scripts/distributed/dist_attestation.py::DistributedAttestation` |
| `dist-diversity` | distributed variant pool rotation | research; `scripts/distributed/diversity_pool.py::DistributedDiversityPool` |
| `dist-watermark` | Shamir/share-like distributed watermark experiment | research; `scripts/distributed/dist_watermark.py::DistributedWatermark` |
| `distributed-vm` | partitioned VM execution experiment | research; `scripts/distributed/vm_cluster.py::DistributedVMExecutor` |
| `ephemeral-isa` | ephemeral instruction-set experiments | research; `vm/ephemeral_isa.py` |
| `fhe-vm` | BGV-style homomorphic VM experiment and measured overhead | research-only; `scripts/fhe_vm/scheme.py::BGVScheme` |
| `flow-entangle` | whitebox lookup/control-flow entanglement | research/wired family; `obfuscator/flow_entangle.py::WhiteboxFlowEntangler` |
| `fragment` | payload fragmentation compiler | research; `scripts/fragment/fragment_compiler.py::FragmentCompiler` |
| `fragment-migration` | moving fragment/platform variants | research; `scripts/distributed/fragment_migration.py::FragmentMigrator` |
| `gpu-execution` | GPU execution isolation experiment | research; `scripts/gpu/gpu_execution.py` |
| `gpu-hybrid` | hybrid CPU/GPU protection-path measurement | default-on evidence lane in current non-final posture; `scripts/gpu/hybrid_protection.py` |
| `history-bound-decryption` | decryption material bound to execution history | research; `scripts/stages/stage12_history_bound.py::stage_execution_history_binding` |
| `hpc` | hardware performance counter experiments | research; `scripts/stages/stage18_hpc.py::stage_hpc` |
| `hpc-key` | keying material from hardware performance measurements | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `io-research` | input/output equivalence and indistinguishability experiments | measured-only research; `scripts/io_research/obfuscator.py::IndistinguishabilityObfuscator` |
| `kernel-assist` | kernel capability detection/execution/memory/trace experiments | default-on evidence lane in current non-final posture; `scripts/kernel_assist/detector.py::detect_kernel_capabilities` |
| `llm-fingerprint` | per-model fingerprint insertion/detection experiment | research; `obfuscator/llm_fingerprint.py::LLMFingerprinter` |
| `micro-fragment` | very small fragment execution experiment | research; `scripts/fragment/micro_fragment.py::MicroFragmentExecutor` |
| `microjit` | micro-JIT generation/execution experiment | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `multi-binary` | distributing encrypted fragments across multiple binaries | research/deployment-shape changing; `scripts/distributed/multi_binary.py::MultiBinaryDistributor` |
| `multi-host` | splitting function execution across hosts | research; `scripts/distributed/multi_host.py::MultiHostExecutor` |
| `oram` | position-shuffled array experiment; **not oblivious RAM access-pattern secrecy** | evidence-capped research; `scripts/build.py::_RESEARCH_CATALOG` |
| `payload-dispersal` | Shamir/share payload dispersal | research; `scripts/dispersal/payload_dispersal.py::PayloadDispersal` |
| `per-exec-recompile` | per-execution recompilation experiment | research; `scripts/stages/stage14_per_exec_recompile.py::stage_per_exec_recompile` |
| `poly-engine` | polymorphic engine generation | research; `scripts/poly/poly_engine.py::PolyEngine` |
| `proof-aware-optimizer` | optimizer using proof/cost annotations | research scaffold; `scripts/optimizer/proof_aware.py` |
| `recovery-prevention` | distributed recovery-prevention experiment | research; `scripts/distributed/recovery_prevention.py::ExecutionRecoveryPreventer` |
| `remote-unlock` | time-limited encrypted fragment unlock service/client | research; `scripts/distributed/remote_unlock.py::RemoteUnlockServer` |
| `rolling-keys` | rolling key evolution experiment | research; `scripts/binding/temporal_key.py::TemporalKeyChain` |
| `rop` | ROP-chain compilation output | default-on evidence lane in current non-final posture; `scripts/stages/stage08_rop.py::stage_rop_compile` |
| `self-healing` | self-healing/repair experiment | research; `scripts/stages/stage15_self_healing.py::stage_self_healing` |
| `sgx` | SGX/enclave experiment | research-only, no hardware guarantee; `scripts/build.py::_RESEARCH_CATALOG` |
| `simd-vm` | SIMD VM experiment | research; `scripts/build.py::_RESEARCH_CATALOG` |
| `ssa-mutation` | SSA-level mutation variants | IR research; `scripts/stages/stage13_ssa_mutation.py::stage_ssa_mutation` |
| `state-isa` | stateful/history-dependent ISA experiment | research; `vm/state_isa.py` |
| `struct-random` | struct/randomization mutation | research; `scripts/stages/stage17_struct_random.py::stage_struct_randomization` |
| `synthesis` | protection synthesis planner with hand-assigned costs | research scaffold, not measured optimization; `scripts/synthesis/engine.py` |
| `tee` | trusted execution environment experiment | research-only, not hardware attestation; `scripts/stages/stage25_tee.py::stage_tee` |
| `temporal-keys` | temporal key-window experiment | research; `scripts/binding/temporal_key.py::TemporalKey` |
| `uarch-diversity` | microarchitectural diversity measurements | default-on evidence lane in current non-final posture; `scripts/build.py::_RESEARCH_CATALOG` |
| `uarch-watermark` | microarchitectural timing watermark measurement; executes the user's payload during measurement | default-on evidence lane in current non-final posture; `scripts/build.py::_RESEARCH_CATALOG` |
| `zk-state` | Schnorr state-bound execution experiment | research-only zero-knowledge state binding; `scripts/zk_state/prover.py::StateBoundProver` |

---

## 15. Zero-knowledge state binding

The ZK-state lane implements a Schnorr sigma protocol, not a simulation. Group
parameters use RFC 3526 MODP groups 14/15 for 2048/3072-bit sizes through
`scripts/zk_state/sigma_protocol.py::_rfc3526_group`; the order-q subgroup
invariant is checked fail-closed rather than by a strippable assert.
`scripts/zk_state/sigma_protocol.py::SigmaProver` implements the three-move
commit/challenge/response prover in Fiat-Shamir form,
`scripts/zk_state/sigma_protocol.py::SigmaVerifier` validates range, subgroup
membership, challenge derivation, and `g^s = t*y^c`, and
`scripts/zk_state/sigma_protocol.py::SigmaProtocol` exposes the interactive
moves explicitly. Nonce binding to transcripts is implemented in
`scripts/zk_state/sigma_protocol.py::bind_nonce_to_transcript`.

Security posture: standard honest-verifier zero-knowledge proof of knowledge
under the discrete-log assumption; no UC-security proof and no post-quantum
resistance. Verifiers performing identity-sensitive checks must pass the trusted
expected public key; otherwise verification proves only algebraic consistency,
not prover identity.

---

## 16. Leakage, runtime truth, retirement, and false-confidence controls

These four subsystems encode the campaign's evidence discipline:

- **Leakage metrics.** `scripts/leakage/metrics.py::digraphs_isomorphic` uses
  exact VF2 digraph isomorphism within explicit node/step budgets. The
  insertion-order fast path and WL refinement are graded heuristics; heuristic
  divergence is capped below the reserved perfect-equivalence value so a
  heuristic cannot masquerade as proof. Beyond budget, labels are explicitly
  unverified.
- **Runtime truth.** `scripts/runtime_truth/monitor.py::StageTracer` records
  executed-stage events (`stage_entered`, `assertion_evaluated`,
  `validation_fired`, `exception_raised`, `stage_exited`) with `sys.settrace`.
  Static source shape can interpret where events came from but is never
  affirmative evidence that a stage executed.
- **Measured retirement.** `scripts/feature_retirement/analyzer.py` requires
  complete measured evidence before a feature can be deprecated. Partial or
  integration-proxy evidence can at most support monitoring; unknown feature
  names fail rather than silently falling through.
- **False-confidence detection.** `scripts/false_confidence/detector.py` uses
  AST/semantic patterns for always-true checks, empty verifiers, hardcoded
  proofs, skipped tests, and mock-security confessions. Strings/comments are
  position-preserving masked so prose cannot trigger code patterns; mock claims
  require the relevant semantic structure, not mere keyword presence.

These controls exist because the remediation campaign repeatedly found that
plausible-looking reports, static presence, and integration proxies had been
mistaken for protection evidence.

---


## 17. Packaging, native compilation, IR/LLVM, and reproducibility

The project has two artifact-producing paths whose roles must not be conflated:
the Python/source emitter orchestrated by `scripts/build.py::main`, and the
packed-loader emitter implemented by `obfuscator/core/pipeline.py::build_project`.
The latter emits hybrid loaders through
`obfuscator/core/pipeline.py::generate_hybrid_loader_script` and can embed
native blobs plus bytecode fallback. Packaging features change delivery form;
they are not automatically obfuscation strength.

| Feature | Mechanism | Evidence posture |
|---|---|---|
| Python source artifact | AST-transformed Python output copied into the build tree | `scripts/stages/stage06_package.py::stage_package`; baseline wired path |
| Packed hybrid loader | loader source embeds encrypted/sealed payload and native/bytecode material | `obfuscator/core/pipeline.py::generate_hybrid_loader_script`; wired packed path |
| `native` / `native-only` | Cython compilation to per-platform native extension with optional bytecode fallback | `obfuscator/core/pipeline.py::compile_payload_to_cython`, `scripts/stages/stage_pytoc.py::cythonize_obfuscated`; best-effort toolchain-dependent |
| Recursive layer packaging | nested encoded/zip/exec layers around payload material | `obfuscator/core/sources.py::recursive_package`; packaging shape, not cryptography |
| Reorder/substitution container | deterministic chunk reordering with substitution metadata | `obfuscator/reorder_pack.py::pack_container`; container diversification |
| Cloud/farm packaging | matrix build of native blobs on platform runners with downloaded-artifact verification | `obfuscator/core/pipeline.py::_make_farm` plus the farm-runner attestation surface; credential-dependent |
| Portable/no-native packaging | artifact form without a native core | pipeline packaging option; portability tradeoff |
| Stego/image packaging | payload hidden in an image carrier where enabled | packaging shape only; steganographic presence is not encryption |
| IR compilation | Python source lowered to typed SSA-like IR | `irgen/compile.py::compile_py_to_ir`; substrate for research and native paths |
| IR optimization/mutation | optimizer and mutation/variant passes over IR | `irgen/optimize.py::optimize`; correctness depends on downstream validation |
| LLVM lowering and OLLVM-style passes | LLVM IR generation plus bogus-CF, flattening, substitution, replay/speculation/checkpointing passes | `llvmgen/passes.py::apply_all`; native/toolchain-dependent |
| Post-link ELF encryption | ChaCha20-Poly1305 encryption of ELF `.text`/`.rodata` with authenticated container packing | `encrypt/encrypt.py::encrypt_binary`, `encrypt/container.py::pack_encrypted_payload`; standalone/native-path component |
| VM bytecode compiler/interpreter | custom bytecode compilation, encryption, authentication failure type, interpreter execution | `vm/bytecode_compiler.py::compile_to_bytecode`, `vm/interpreter.py::VMInterpreter`; research/native VM substrate |
| Native enforcement export | native blob re-applies dump protections after `dlopen` before module initialization | `native/enforcement.c::nx_apply_protections`; platform-dependent second enforcement |
| Seeded byte-reproducible builds | `NX_BUILD_SEED` routes every build-time entropy draw embedded in shipped artifact bytes through the seed-aware build-entropy authority — emitter, gate-embedding keys, native payload key material, packaging | seeded builds are byte-reproducible end to end (cross-process pinned); unseeded builds keep full per-build diversity by design; see [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) and [`SEED_ARCHITECTURE.md`](SEED_ARCHITECTURE.md) |

Native compilation can raise the cost of casual source recovery, but it also
changes platform/toolchain risk. A native backend that cannot compile must not
silently make the artifact more secure; it is either a packaging fallback or a
build degradation and must be labelled accordingly.

---


## 18. Build-service infrastructure, safety rails, and feedback loops

Not every important implementation is a transformation. The following systems
decide whether a build can be reproduced, whether a native carrier is genuine,
whether operator mistakes are visible, and whether measurements feed back into
subsequent builds.

| Feature | Mechanism | Evidence posture / implementation |
|---|---|---|
| CI-native provider abstraction | provider-independent GitHub/GitLab orchestration interface with typed run/artifact metadata | `obfuscator/cibuild/providers.py::CIProvider` |
| CI credential discovery | discovers `gh`/`glab` authentication without embedding credentials in artifacts | `obfuscator/cibuild/auth.py::discover_all` |
| CLI bootstrap | installs or locates provider CLIs using pinned, digest-verified, fail-closed bootstrap logic | `obfuscator/cibuild/bootstrap.py::ensure_cli` |
| CI workflow orchestration | deploys, triggers, monitors remote native-build workflows and retrieves artifacts | `obfuscator/cibuild/orchestrate.py::trigger_native_build`, `obfuscator/cibuild/orchestrate.py::retrieve_artifacts` |
| Remote artifact attestation verification | verifies attestation and sidecar provenance for downloaded native artifacts | `obfuscator/cibuild/orchestrate.py::verify_attestation`, `obfuscator/cibuild/orchestrate.py::verify_sidecar_provenance` |
| Native compatibility manifest | records OS/architecture/ABI/libc/build identity and validates artifact integrity | `obfuscator/cibuild/manifest.py::check_integrity` |
| Native-binary cache | local cache with explicit provenance rather than opaque reuse | `obfuscator/cibuild/cache.py::store`, `obfuscator/cibuild/cache.py::find` |
| Verified binary selection | distinguishes unavailable, incompatible, corrupted, authentication, workflow, and download failure types; `native-only` never silently downgrades | `obfuscator/cibuild/selection.py::acquire` |
| Pipeline cache integration | merges verified CI/cache blobs into the native-blob set | `obfuscator/cibuild/integrate.py::resolve_blobs_for_targets` |
| First-run onboarding | walks CLI bootstrap, provider authentication, TOTP, web3, and Docker state | `obfuscator/init_wizard.py::run_wizard`; operator convenience, not protection |
| Farm-attestation gate | controller-side gate that evaluates farm attestation evidence before accepting farm output | `obfuscator/farm_attest_gate.py::enforce_farm_attestation` |
| Secure temporary files | restrictive temporary writes, stale purge, and loader snippet support | `obfuscator/secure_temp.py::secure_write_temp` |
| Archive confinement | zip/tar member extraction confined against path traversal | `obfuscator/core/archive_safety.py::extract_zip_confined` |
| Per-build marker names | renames fixed runtime marker vocabulary and asserts no markers survive | `obfuscator/marker_names.py::rename_markers`, `obfuscator/marker_names.py::assert_markers_renamed` |
| `__all__` preservation | detects export lists that transforms must preserve | `obfuscator/all_preserve.py::extract_all_names`; correctness rail |
| Python-version matrix | gates code-object feature use by CPython version and emits version checks | `obfuscator/py_matrix.py::emit_version_gate` |
| NYSER code-object serialization | deterministic-ish code-object serializer with explicit roundtrip support check | `obfuscator/nyser.py::roundtrip_supported`; serialization substrate |
| Native core build helper | builds `nixon_core.so` and reports missing loader symbols | `obfuscator/core/c_core_build.py::build_c_core` |
| User macro expansion | AST-position-safe build-time expansion of `IS_OBFUSCATED`/`GET_HWID()`; destructive/runtime macros are runtime-only helpers | `obfuscator/macros.py::apply_macros`, `obfuscator/macros.py::emit_runtime_helpers` |
| Trial-spec parser | parses composite trial durations such as `1w2d` with minute/month disambiguation | `obfuscator/macros.py::parse_trial` |
| Function classification | classifies functions as standard/crown-jewel/JIT targets for selective protection | `obfuscator/classification.py::classify_functions` |
| Variant pools | generates multiple function variants and selects/injects seeded variants | `irgen/variant_pool.py::generate_variants`, `irgen/variant_pool.py::select_variant` |
| JIT templates | generates/encrypts JIT compilation templates for target functions | `irgen/jit_template.py::jit_pipeline`; research/evidence-capped |
| Post-build static attack | deterministic local probe detects re-leaked names/constants/markers in the exact artifact just built | `obfuscator/post_build_attack.py::static_probe` |
| Post-build feedback scoring | records post-build attack cells and feeds them into layer recommendations | `obfuscator/post_build_attack.py::score_artifact`, `obfuscator/bench_layers.py::recommend` |
| Honey/decoy algorithm templates | shared real algorithm bodies used by honey functions and semantic decoys | `obfuscator/algo_templates.py`; support library |

The cibuild taxonomy is deliberate: an unavailable native binary, an
incompatible binary, a corrupted binary, and a remote-build failure require
different operator actions. Collapsing them into "use Python instead" would be
a silent downgrade, so the selection layer makes the fallback decision explicit
at the caller.

---

## 19. What is deliberately not claimed

1. **No client-side gate is a trust boundary.** A host controlling execution can
   patch checks; gates raise cost and catch opportunistic tampering.
2. **No pure client artifact keeps secrets from its operator indefinitely.**
   Token-as-key and split execution improve the architecture, but a legitimate
   client that can execute the payload is not a permanent confidentiality
   boundary.
3. **ORAM is not oblivious RAM.** The implemented experiment is position/layout
   randomization; it does not hide logical access patterns.
4. **FHE/ZK/TEE/GPU lanes are research-only unless measured evidence says
   otherwise.** They are not default product guarantees.
5. **Synthesis planner gains are hand-assigned.** Optimizer output is a
   research scaffold, not a measured cost-optimal protection proof.
6. **Benchmark survival is lane-specific.** Provider failures, malformed
   answers, harness failures, and tool-limit exhaustion are invalid evidence;
   only real target execution records count.
7. **Documentation presence is not implementation evidence.** Reachability,
   runtime traces, artifact execution, and independent review exist precisely
   because prose and flags had drifted from behavior.

---

## 20. Coverage accounting

This catalog contains **280 feature/control/implementation rows**: all 121
registered `--verify`/`--research` lanes (64 + 57) plus 159 additional rows for
transform implementations, ladder controls, runtime/packaging/crypto domains,
counter-REA families, split execution, attestation, and native/IR/LLVM backends.
The count is row-level coverage, not a claim that every row is a disjoint
mechanism: lanes, ladder flags, and implementation families overlap by design.
The row count excludes the evidence-label legend and top-level domain map.

The catalog covers the complete verify and research control catalogs, the 17
ladder controls, the core transform implementations, semantic lowering, VM
dispatch, artifact cryptography/packaging, native/IR/LLVM backends, runtime
gates, licensing/access control, split execution, counter-REA families,
attestation/provenance, artifact-equivalence gates, and the post-campaign
evidence disciplines. Individual opcodes, all 140 lowering operations, and
per-line loader template details are intentionally documented in their owning
references rather than duplicated here.
