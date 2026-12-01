# Module Reference — implementation-level

Companion to `ARCHITECTURE.md` §8.1 (the subsystem index). The index maps
every module in one line; this reference records what each module actually
implements, verified by reading the implementation — exact function and
class names, behaviour, interactions, and failure modes. Depth is
proportional to significance: security-critical and architectural modules
get full treatment; small helpers get accurate concise entries.

Entries cite symbols as `path::symbol` so `scripts/verify/citation_check.py`
can validate them. Where a module's primary content is generated-code
template text, the entry catalogues the templates and what the generated
component does inside the artefact.

## Core pipeline

### `obfuscator/core/pipeline.py` (9195 lines) — packed-artefact emitter, CLI, build orchestration

The largest module: the entire packed-emitter build path plus the operator
CLI. Regions:

- **CLI**: `build_parser()` constructs the 38-option argument surface with
  subcommands; `main()` dispatches. `apply_unified_specs` /
  `_parse_unified_spec` implement the repeatable `--set`-style unified
  option specs. `_AccumulateOpts` is the argparse action accumulating them.
- **Build orchestration**: `build_project(args)` is the top-level driver
  (see ARCHITECTURE §3.0); `build_core_once` compiles the payload core;
  `prepare_obfuscated_source` applies the AST ladder;
  `build_local_cython` runs the Cython compile path.
- **Loader emission**: `generate_hybrid_loader_script(...)` assembles the
  final loader script — enforcement prefix (memguard) first, fork-guard
  second (fail-closed at build time), then key derivation, blob decode and
  the state-machine body. `_licence_runtime_helpers`,
  `_stamp_hybrid_selfcheck`, `_key_binding_source` generate the licence and
  key-binding fragments embedded in that loader.
- **Payload compilation**: `compile_payload_to_cython` runs Cython;
  `_safe_compile_worker` / `process_file_safe` are the multiprocessing
  workers; `swizzle_bytecode` permutes marshalled bytecode;
  `Nixon_Enc_strings` / `blind_constants` / `register_string` implement the
  string-table encryption pass; `_merge_adjacent_string_literals` is a
  pre-pass normaliser.
- **Native blob handling**: `find_native_blobs`,
  `get_native_blob_for_build`, `native_blob_loadability`, `_object_kind`,
  `build_native_vm` — locate, validate and compile the optional native
  components; `_native_self_digest` hashes them into the key derivation.
- **Network egress safety**: `checked_url` / `checked_urlopen` /
  `_pinned_https_connection` implement host-allowlisted, IP-pinned HTTPS
  for the rare operator-facing network operations (farm, blockscout);
  `_CheckedResponse` wraps the result. `confined_path` confines names
  inside a root.
- **Farm (cloud build) support**: `_make_farm`, `_acquire_farm_repo_lock`
  / `_release_farm_repo_lock` (a lockfile preventing concurrent farm-repo
  corruption), `_farm_repo_cleanup_error`, `_farm_repo_lock_path`.
- **On-chain licence deployment** (operator-facing, optional):
  `compile_solidity`, `_pinned_web3_provider`, `deploy_contract`,
  `verify_on_blockscout`, `auto_deploy_contract` — compile and deploy the
  licence contract with pinned RPC. `CloudflareDeployer` drives the worker
  deployment API (`get_subdomain`, `get_kv_id`, `add_license`,
  `deploy_master`, `cleanup`).
- **Misc**: `generate_report` writes the build report;
  `test_protected_file` / `test_command` implement `--test` smoke
  execution; `generate_dummy_cert`, `generate_trust_launchers`,
  `polymorph_cpp_stub`, `load_tls_ca_bundle` support packaging;
  `ObfuscationTransformer` is the legacy transformer class with secret
  patch/unpatch handling. `_payload_uses_remote_marker` /
  `_prepare_remote_split_source` / `_run_loader_transforms` implement the
  `@remote` split-transform pre-pass.
- Failure mode: build-time emission failures (fork-guard, enforcement)
  raise and fail the build — they never ship a weakened artefact silently.

### `obfuscator/core/sources.py` (7785 lines) — emitter template library and onion packager

Two distinct contents:

**1. Generated-code template library** (~80% of the file). Large string
constants holding the Python source of components embedded into artefacts,
with `{FUNC_*}`/`{CLS_*}` placeholders filled at build time from the
per-build randomised name registry in `core/utils.py`. Catalogued by role:

- *Runtime memory/GC*: `MEMORY_PROTECTION_SOURCE` (`SEC_WIPE`,
  `PROT_EXEC` — exec-then-wipe), `GC_MANIPULATION_SOURCE` (`GC_SHIELD`,
  `GC_RESTORE`, `HIDE_OBJ`), `SECURE_MEM_SOURCE`, `HEAP_ENCRYPT_SOURCE`,
  `MEM_RANDOMIZER_SOURCE`, `GC_ANTI_DUMP_SOURCE`.
- *Decoy/anti-analysis*: `FAKE_CRYPTO_LAYER_SOURCE` (decoy transform that
  encrypts then decrypts with the same key — pure waste for an analyst),
  `DECOY_DECRYPT_SOURCE`, `HONEY_DECOY_SOURCE` and `SMART_DECOY_SOURCE`
  (honey-functions `_nx_validate_license`, `_nx_decrypt_master_vault`,
  `_nx_phone_home_telemetry` etc. — bait symbols a cracker is expected to
  patch, wired to alerting), `DECOY_VM_SOURCE`.
- *Integrity/self-protection*: `MERKLE_TREE_SOURCE`,
  `INTEGRITY_CHECK_SOURCE` (`_check_interpreter_integrity_reason`),
  `QUINE_CHECK_SOURCE`, `PROACTIVE_CORRUPT_SOURCE`,
  `TRIPLE_REDUNDANCY_SOURCE`.
- *Crypto/encoding*: `CIPHER_SOURCE` (built on
  `PURE_PYTHON_AEAD_SOURCE`), `WHITEBOX_CIPHER_SOURCE` +
  `WHITEBOX_AES_SBOX`/`INV_SBOX` + `generate_whitebox_tables`,
  `WHITEBOX_CRYPTO_SOURCE`, `WHITEBOX_ENHANCED_SOURCE`, `DUAL_CIPHER_SOURCE`,
  `IO_ENCODING_SOURCE`, `MULTIDIM_ENCODE_SOURCE`, `ISR_ENCODER_SOURCE`,
  `QUANTUM_CRYPTO_SOURCE`, `FHE_SOURCE`, `KEY_SHARD_SOURCE`,
  `CHIMERIC_JIT_SOURCE`.
- *Environment keying/gates*: `ENHANCED_ENV_KEYING_SOURCE`,
  `GEOFENCE_SOURCE` + `GEOFENCE_GATE_CODE`, `BLOCKCHAIN_LICENSE_SOURCE` +
  `BLOCKCHAIN_GATE_CODE`, `KEY_SHARD_GATE_CODE`, `TOTP_SOURCE`.
- *Anti-instrumentation*: `ANTI_EMULATOR_SOURCE`, `ANTI_DECOMPILER_SOURCE`,
  `ANTI_SANDBOX_SOURCE`, `ANTI_FRIDA_SOURCE`, `FRAME_ANTI_DEBUG_SOURCE`,
  `NANOMITE_SOURCE`/`NANOMITE_GUARD_SOURCE`, `EXECUTION_TRACE_SOURCE` /
  `EXEC_TRACE_SOURCE`, `HOOK_SOURCE`, `TIMING_SIDECHAIN_SOURCE`,
  `CROSS_PLATFORM_GUARD_SOURCE`, `ATTRITION_WARFARE_SOURCE`.
- *Metamorphic/runtime mutation*: `RUNTIME_MUTATION_SOURCE`,
  `DYNAMIC_MORPH_SOURCE`, `METAMORPHIC_SOURCE`, `SHAPESHIFTER_SOURCE`,
  `SELF_MORPH_GRAPH_SOURCE`, `JIT_AST_SOURCE`, `BYTECODE_PATCHER_SOURCE`,
  `BYTECODE_PAGING_SOURCE`, `ROLLING_ISA_SOURCE`, `CUSTOM_VM_SOURCE`,
  `GHOST_FUNC_SOURCE`, `NON_DETERM_SOURCE`, `TEMPORAL_LOGIC_SOURCE`,
  `TEMPORAL_DEGRADE_SOURCE`, `POLY_CONST_SOURCE`, `TIMING_KEY_SOURCE`,
  `COMMITMENT_SOURCE`, `GORDIAN_KNOT_SOURCE`, `LOGIC_ENTANGLE_SOURCE`,
  `CODE_BLOAT_SOURCE`, `SEMANTIC_SYNTH_SOURCE`, `ORAM_SOURCE`,
  `QUANTUM_ENTANGLE_SOURCE`, `NN_OBFUSCATION_SOURCE`.
- *Platform loaders*: `WINDOWS_REFLECTIVE_LOADER_SOURCE` (in-memory PE
  loader: parses headers, `VirtualAlloc`s, copies sections, processes
  relocations — returns entry point; Windows-only, failure returns None),
  `NATIVE_LOADER_SOURCE` (`{NATIVE_BLOB}_Loader`), `IMPORTER_SOURCE`
  (a `MetaPathFinder`/`Loader` implementation).
- *Network*: `DOH_SOURCE` (DNS-over-HTTPS resolver), `TLS_CTX_SOURCE`,
  `TOR_CLIENT_SOURCE`, `CANARY_SOURCE`.
- *Watermarking/tracking*: `WATERMARK_SOURCE`, `TRAITOR_TRACE_SOURCE`.
- *VM bootstrap*: `generate_poly_vm` emits the polymorphic VM interpreter;
  `VM_FACTORY_SOURCE`, `CYTHON_VM_SOURCE`; `encode_vm_bytecode`,
  `compile_vm_stage2_Nixon_Enc`, `compile_vm_stage1_decryptor` produce the
  three embedded VM bytecode stages (`VM_BC_1` plaintext stage-1,
  encrypted stages 2/3); `generate_recipe` /
  `generate_polymorphic_map` / `generate_mba_add` / `generate_mba_xor`
  randomise encoding recipes and MBA identities.
- *The artefact loader itself*: `LOADER_HEAD` (bootstrap prelude:
  version gate with `NIXON_VERIFY_SKIP_VERSION_CHECK`/CI escape, build
  constants `BUILD_TIMESTAMP`/`_BUILD_ID`/`MORPH_MAP`/`VM_OP_MAP_*`/
  `SWIZZLE_KEY`/`BLOB_KEY`, string-table session key, `_nixon_getattr_hook`
  attribute indirection, `inject_entropy_tlv`/`remove_entropy_source`),
  `INTEGRITY_CHECK_SOURCE`, and `LOADER_BODY` — the fail-closed state
  machine: `{FUNC_SELF}()` verifies loader integrity **at module level**
  before anything else; the state machine dispatches through
  `{FUNC_STATE_*}` stages; any stage crash reports via
  `{FUNC_TRIGGER_ALERT}` then `os._exit(137)` (a tampered artefact must
  never exit 0 — documented inline); after the machine, a
  `_nx_payload_ran` global check fails closed the same way if the payload
  never executed. `HARDENING_SOURCE`, `MASK_SOURCE` and the gate-code
  fragments wire in per-build.

**2. Packaging machinery** (the executable code):

- `recursive_package(initial_source, final_output, layers, zip_count,
  bind_paths_list, ...)` — the onion packager: layer 1 is the payload
  zipped (`create_initial_layer`); layers 2..N wrap it alternately in
  exec-layers (lzma-compressed, encoded: `create_exec_layer`) and zip
  layers (`create_intermediate_zip_layer`). Zip-layer indices are randomly
  selected from slots `range(2, layers)`; the outermost layer is always
  `base64`, consecutive layers never repeat an encoding, and `base64` is
  reserved out of layer N-1. Bind files ride zip layers: each becomes a
  `_sys_<hex>` module inside the archive run in a daemon thread via
  runpy. If binds exist but `layers<=2`, layers is bumped to 3 so slot 2
  exists; binds force `zip_count>=1`.
- `ENCODINGS` — 12 reversible codecs (base64/b85/a85 variants, rot13,
  swapcase, xor-101, reverse, zlib), each an `(encode, decode-source)`
  pair where the decode half is emitted as source text into the layer.
- `_finalize_zip_layer`/`ZIP_LOADER_TEMPLATE`/`EXEC_TEMPLATE` — emit the
  per-layer bootstrap with randomised variable names; both include
  `IDENTITY_GATE_STAGE`. Identity gates: the TOP gate requires
  name/`__file__`/argv agreement (shipped loader), the STAGE gate only a
  name check (interior layers run exec'd inside artefact globals where a
  file check is impossible) — rationale documented inline.
- `apply_ast_mutation(source_code, options, strict)` — the AST-transform
  driver: wraps `_apply_ast_mutation_inner` in `deep_recursion()`. The
  inner driver first applies semantic lowering self-contained
  (`lowering.lower_source_self_contained`, unknown families fail closed),
  derives ASCII-identifier mode from `unicode_ids is False` (native
  builds — measured Cython latin-1 failure, comment cites the date),
  validates `mba_level` ∈ {1,2,3} early (must raise, not be swallowed),
  validates the KEK shard for `fragment_strings`+`string_key_env` **before**
  the broad except (a missing shard must fail loud — silent return of
  un-obfuscated source is a security downgrade), warns on extreme AST
  depth (>750), and runs name-echo detection advisedly.
- `OpcodeMorpher` — bytecode-permutation obfuscator: shuffles a 256-entry
  opcode substitution map (seeded, optionally combined with runtime
  entropy), rewrites `co_code` opcode bytes at instruction offsets
  recursively through nested code objects. **No-op on Python ≥3.11**
  (returns the code object unchanged — adaptive opcode format);
  depth-capped at 20; any failure returns the input unmodified.
- `ExceptionFlowTransformer` — AST rewrite of function bodies into
  exception-driven control flow. `find_name_echoing_strings` — detector
  for strings echoing identifier names (exact/stem classification).
- `set_structure_rng` + `_struct_choice`/`_struct_randbelow`/`_struct_hex`
  — emitter-only randomness routing: default OS entropy (`secrets`),
  optionally pinned per-build so reproducible builds stay in sync
  (pinning cannot desynchronise pack from run because decisions travel
  into the artefact as literal data).

### `obfuscator/core/utils.py` (2799 lines) — shared utilities, name registry, farm infrastructure

- `deep_recursion` — context manager raising the recursion limit only
  around work needing it (never at import: Windows' 1 MB native stack
  turns a global high limit into an uncatchable ACCESS_VIOLATION).
- `UI` — console output class with levels; `enable_log_redirect` —
  explicit console-to-file redirection (never at import time, which would
  create/truncate files as a side effect).
- **Per-build randomised name registry**: `get_random_var_name(prefix,
  ascii_only)` generates the babel/ascii identifier pool; the `FUNC_*`
  constants (`FUNC_SEC_WIPE`, `FUNC_STATE_*` stage names, etc.) are the
  canonical names templates reference — regenerated per build so artefact
  internals never carry stable symbol names.
- `stream_xor_bytes` / `stream_xor_envelope` / `stream_xor_open` /
  `fast_xor_bytes` — the build-time reversible byte transforms (envelope
  form carries context binding).
- **Farm infrastructure**: GitHub-Actions cloud-build driver support —
  `_github_retry_after`/`_github_backoff` (bounded backoff, per-request
  timeouts, overall deadline defaulting to 90 minutes because runner
  allocation latency alone measured 20-45+ min; `NIXON_FARM_WAIT_DEADLINE`
  overrides), `_extract_zip_confined`/`_extract_tar_confined`/
  `_confined_member_path` (archive extraction confined against traversal),
  `_artifact_sign_key`/`_verify_download_zip` (artefact download
  verification), `resolve_tor_proxy`/`tor_proxies` (Tor SOCKS config via
  `NIXON_TOR_PROXY`).
- `ConfigManager` — operator config persistence. `check_dependencies` —
  dependency presence verification. `_probe_numpy` — lazy numpy probe
  (import-time probing avoided deliberately).

### `obfuscator/core/transforms.py` (3607 lines) — the AST transform library

The obfuscation-pass implementations, all `ast.NodeTransformer`/`NodeVisitor`
classes driven by `sources.py::apply_ast_mutation`. Per-pass behaviour is
catalogued in `TRANSFORMS.md` by attacker-visible representation class; this
entry records implementation-level facts the catalogue does not:

- `SymbolRenamer` (299–875) — the identifier renamer. **Its `reserved` set
  is the load-bearing runtime-integration contract**: every `_NX_*` build
  marker (`_NX_TRIAL_*`, `_NX_HWID_*`, `_NX_SB_*` split-bootstrap fragments,
  `_NX_SNAPSHOT_*`/`_NX_STDLIB_*` gates, `_NX_DRIVER_*`, `_NX_WATERMARK_*`),
  every runtime helper (`_nx_kill`, `_nx_sb_collect/combine/activate`,
  `_nx_snapshot_gate`, `vm_check`, `vm_score_percent`,
  `_load_native`/`_exec_fallback`/`_xor_decrypt`), and `NATIVE_BLOBS`/
  `FALLBACK_BLOB`/`BLOB_KEY` must survive renaming or the corresponding
  armed gate silently breaks at runtime. Renames are keyed per-build
  (`_new_rename_key` — a bare hash of the original name would be
  invertible; the keyed tag is stable within a build across passes but
  non-invertible). Parameters and kwargs are never renamed by default
  (call-site contracts; `rename_params` exists but whole-program caller
  rewriting is explicitly not implemented). Internal method rename is
  opt-in via `allow_internal_rename_names` with the proof set from
  `internal_rename.find_internal_methods`. `ascii_ids` mode exists because
  Cython writes latin-1 intermediates (measured failure documented
  inline). `nonlocal` correctness uses a per-function param stack.
- `UnicodeIdentifierEncoder` (2104–2488) — the babel-range identifier
  encoder (the visual confusion layer), with the same internal-rename
  discipline.
- `StringLiteralObfuscator` (876–1131) — XOR-encodes string constants,
  emits the decoder preamble; skips join strings, compare/match literals
  where semantics would change; `_seal_bytes` marks protected literals.
- `InstructionSubstitutor` (1546–1725) — MBA (mixed boolean-arithmetic)
  expression substitution with three intensity levels; `_maybe_validate_mba`
  validates identities at build time; `mba_level` outside 1–3 must raise.
- `ControlFlowFlattener` (3131–3284) — the CFG pass: function bodies into
  state-dispatch loops.
- `OpaquePredicateInjector` (1293–1545) — twelve mathematical predicate
  families (modular arithmetic, quadratic, EC-flavoured, involution…).
- `TemporalRedundancyWrapper` (3567–3607) — wraps **provably pure**
  module-level functions in a three-call agreement check (impure functions
  would change behaviour if tripled; purity analysis is deliberately
  conservative — anything unproven is treated impure) via
  `is_pure_function`/`_callee_is_pure`/`_free_names` analysis helpers.
- `CodeChecksumInjector` (2589–2682) — emits a runtime guard baselining
  each function's code object, detecting post-import replacement.
- `ConstantUnfolder` — arithmetic unfolding of small integer constants;
  its own docstring carries an **honest efficacy note**: source-level
  cosmetics only, CPython's peephole optimiser folds them back at compile
  time — documenting cosmetics as cosmetics, not protection.
- Others: `TypeHintStripper`, `FStringLowering`, `MetadataStripper`
  (LEX class); `BuiltinAliaser`, `CallGraphObfuscator` (indirection
  tables), `BogusExceptionHandler`, `VariableSplitter`,
  `DynamicCodeGenerator` (Python/Rust JIT wrapper emission),
  `EnhancedJunkInserter` (crypto/network/db-flavoured junk),
  `ReflectionObfuscator`, `ExtendedArgBreaker` (decompiler-hostile dead
  jumps/try mazes), `FunctionTransformer`, `ASTMutator` (dead code +
  sandbox checks). `ScopeAnalyzer`/`UnsafeCollector`/`VariableCapture` are
  the safety-analysis helpers other passes consult before rewriting.
- `DependencyScanner` — scans imports for packaging dependency lists.
- `stego_encode`/`stego_wrap_output` — whitespace steganography channel.
- Safety infrastructure: `_scope_safe_insert_index` (nonlocal/global must
  precede assignments), `_scope_declared_names`, `_module_bound_names`,
  `_all_bound_names` (deliberately conservative over-approximation),
  `_builtin_exception_names` (derived, not hardcoded — a hardcoded list
  had missed `ZeroDivisionError`).

### `obfuscator/core/__init__.py` (693 lines) — generated public facade

Explicit re-export surface of the four core modules. **Generated file** —
regenerate with `scripts/lint/generate_core_facade.py`, checked in CI with
`--check`. Exists so the lint gate can verify the compatibility surface
(F401/F403/F405 enforced) and a disappearing name fails loudly at the
facade instead of silently vanishing from consumers. The conversion to
explicit imports historically found a dead `return` referencing undefined
names in `generate_poly_vm` — documented in the module docstring.

## Support libraries

### `obfuscator/version.py` — single version source of truth
`VERSION = "2.0.0"`, `PROGRAM_NAME = "shadow-compiler"`, `version_string()`.
Consolidated from three disagreeing copies; `config/default.json`'s copy is
checked against it by `tests/test_version_consistency.py`.

### `obfuscator/core/np_safe.py` — crash-safe numpy import
numpy faults **natively** (ACCESS_VIOLATION) on Windows+CPython 3.14 while
importing — not an ImportError, so `try/except ImportError` cannot protect
against it. This module is the only import path: where unsafe/unavailable it
returns a stub whose attribute access raises a clear error, so module import
always succeeds and only actual numpy use fails, saying why.

### `obfuscator/core/ast_prologue.py` — legal module-insertion-point computation
`module_prologue_index`/`insert_module_prologue`: prologue nodes must go after
the module docstring (else `__doc__` is lost) and after all
`from __future__` imports (else SyntaxError). Shared by every transform that
prepends helpers.

### `obfuscator/cross_module.py` — sibling-import narrowing for the renamer
`sibling_imports(module_path)` scans the module's own directory for names
other files import from it (`from ._mod import x` breaks at runtime if `x`
was renamed). The result feeds `options["imported_names"]` — a **narrowing**
of what gets renamed, never an expansion. Fails soft (empty set) on any
read/parse error.

### `obfuscator/core/archive_safety.py` — the one archive-confinement check
`confined_member_path` (resolved-destination check, raises ValueError on
escape), `extract_zip_confined`, `extract_tar_confined`. tar uses the
stdlib `data` filter where available (3.12+/backports; explicit because 3.14
changes the default silently); on older Pythons link members are refused
outright because the path check cannot see where a symlink points.
Deliberately dependency-free so both library and scripts can use it.

### `obfuscator/hwid.py` — shell-out-free hardware identity
`machine_mac()` reads `/sys/class/net/<iface>/address` directly (a syscall,
no subprocess). Exists because `uuid.getnode()` falls back to **running
commands** (`ip link`/`ifconfig`/`arp` via subprocess) — which blocked ~500 s
from the loader's many-threaded state on 3.13/3.14 CI runners — and failing
that returns a *random* multicast-bit 48-bit value re-drawn per process,
making any fingerprint built on it unmatchable across runs (the trial gate
then fails closed as "tampered"). Returns "" when sysfs is unavailable —
callers decide; nothing is invented. Skips loopback and the all-zeros
placeholder.

### `obfuscator/compress_contest.py` — best-of-N compression for fallback blobs
`best_compress` tries zlib/bz2/lzma (+pyzstd if importable) and keeps the
smallest; `pack` prefixes a single backend-ID byte (zlib 0x00, bz2 0x01,
lzma 0x02, zstd 0x03 — chosen to never collide with legacy zlib's 0x78
lead byte); `unpack_and_decompress` auto-detects, treating prefix-less
blobs as legacy zlib. Runtime failure: unknown backend raises ValueError.

### `obfuscator/pack_state.py` — section-pack structural-state validation
Closes a cheap attack the per-section HMACs cannot: the tags prove the
ciphertext authentic but not that the loader interprets the pack under the
builder's structural claims (count/total/index ordering/salts) — editing
those fields changes no authenticated byte, only what the bytes are taken
to mean. `state_digest` hashes the declared structure (`STATE_SCHEMA =
"nx-pack-state/v1"`); `emit_state_check_snippet` emits the runtime verifier
`_nx_pack_state_ok` which additionally rejects duplicate/missing indices,
verifies `carried == total` (ciphertext minus 32-byte tags), and **fails
closed on a missing `state` field** — the pre-2026-11-18 format is rejected
because "this is an old pack" is exactly what an attacker would assert.
Emitted once and shared by all loader variants.

### `obfuscator/wrapper_jit.py` — per-wrapper JIT emit convention — **RESERVED-UNWIRED**
Convention + mapping only; **no callers in the pipeline** (tests only).
Documents the emit-side contract for the future Rust-side per-wrapper
specialisation path (`runtime/src/jit.rs::specialize_template_with_class`):
`assign_class_ids` maps each FunctionDef qualified name to a stable u32 id
(SHA-256, deterministic); `emit_wrapper_call` shapes the per-wrapper
specialisation snippet. Must not be wired blindly — wiring requires
matching the loader's `runtime_values` contract first.

### `obfuscator/memlock.py` — swap-pinning of key/plaintext pages (Linux)
Closes the gap `PR_SET_DUMPABLE`/`RLIMIT_CORE` cannot: neither prevents the
kernel writing a secret page to **swap**, where it outlives the process on
disk. `emit_snippet` generates `_nx_mlock`/`_nx_munlock_all`/
`_nx_mlock_report`: page-aligned span widening (stated honestly: locking a
page protects its neighbours), fail-soft by design (a restricted container
must not stop the artefact) but never silent — refusals are counted in the
report an operator reads. Deliberately narrow scope: only loader-allocated
buffers; the CPython heap cannot be locked (RLIMIT_MEMLOCK 8 MB vs a far
larger interpreter heap), and interpreter copies of secrets are fresh
uncovered pages — the CPython-erasure limit, stated not hidden.

### `obfuscator/llm_fingerprint.py` — model-specific AST fingerprints
`LLMFingerprinter.embed_fingerprint` inserts a constant assignment +
self-check + hashed sentinel for one of five model profiles
(gpt/claude/gemini/deepseek/copilot, each with distinct opaque constants);
`detect_fingerprint` recovers which is present by constant lookup. Insertion
respects import position and uses `ast_prologue` for non-module trees.

### `obfuscator/totp.py` — RFC 6238 TOTP for server-side access gates
Implements only the interoperable authenticator profile: base32 seed,
SHA-1, 30 s steps, 6 digits. `verify_totp` accepts window ±1 step for clock
skew with `hmac.compare_digest`; malformed input returns False rather than
raising (verification path) while `TOTPError` surfaces malformed
seeds/codes at normalization. `new_base32_secret` (160-bit),
`otpauth_uri` for enrolment. Documented in-module as an additional gate,
not a substitute for keeping implementations off the customer machine.

### `obfuscator/opt_levels.py` — the O0–O5 ladder
17 canonical flags: 6 base (`cfg_flatten`, `opaque_predicates`,
`bogus_exceptions`, `mba_subs`, `fragment_strings`, `unicode_ids`) + 11
extras (`junk`, `decoys`, `minify`, `const_unfold`, `call_indirection`,
`reflection`, `dataflow`, `watermark`, `variant_pool`, `fragmentation`,
`provenance`). Levels are monotonic supersets: O0 none; O1 base+minify;
O2 +junk/const_unfold/call_indirection/reflection; O3 +decoys; **O4
(default)** +dataflow/provenance; O5 everything (adds watermark,
variant_pool, fragmentation). `resolve` rejects non-int/bool/unknown
levels; `apply_to_args` writes the flags onto the argparse namespace.

### `obfuscator/name_gate.py` — privileged-call name indirection
Resolves privileged runtime call names (`marshal.loads`, `ctypes.CDLL`,
`subprocess.*`, `sys.settrace`, `gc.get_objects`…) through a per-build
token→path mapping instead of literals at call sites. Own docstring states
the honest limitation: the mapping table itself is recoverable from the
artefact — what this defeats is grepping call sites, not the registry.

### `obfuscator/hostguard.py` — host-namespace binding and builtin-patch detection
`emit_hostguard_snippet` generates `_nx_hostguard_exec` (published as
`_NX_HOSTGUARD` so the loader template stays free of hostguard-specific
names), `bind_host`/`check_host` (id(ns) + sorted-key digest — same object
identity AND key-digest or RuntimeError), `verify_builtin` (import-time
snapshot comparison, never raises), `isolated_exec` (host + exec/eval/
compile unpatch check + optional bytecode-hash match, then exec). The
snippet self-verifies with `compile()` at emit time.

### `obfuscator/webpush.py` — payload-less Web Push (VAPID-only) in pure Python
Sends empty-body "tickle" pushes: all sensitive data flows through the
authenticated approval page instead, so no aes128gcm payload encryption is
needed — only the VAPID ES256 JWT. Implements P-256 ECDSA **in pure Python**
(`_add`/`_mul` curve arithmetic, RFC 6979 deterministic nonces, low-S
normalisation) so the Cloudflare Python worker needs no compiled
dependencies. `send_tickle` never raises: non-2xx means dead/transient
subscription and push failure must never affect execution (returns 0).

### `obfuscator/attention_poison.py` — attention-saturating dispatcher fan-out
`AttentionPoisonInjector` wraps function bodies in N parallel dummy
branches with cancelling noise (`_nx_d`/`_nx_c` pairs) behind opaque
predicates. Semantic-safety guards verified in implementation: skips bodies
containing `nonlocal`/`global` anywhere (the declaration would move inside
an `if` — SyntaxError), skips bodies with non-tail/multiple Returns
(hoisting would change early-exit semantics), deep-copies rather than
unparse→parse round-trips (no location-loss warnings).

### `obfuscator/cfi.py` — control-flow integrity checkpoint chain
Closes the gap content/state checks cannot: replacing a check with `pass`
leaves every hash intact — only **which code runs** changed. `CFI_TAGS =
("id","enter","use")` sit on the common path both execution modes converge
on; `expected_chain` folds tags into a per-build-HMAC-key-seeded digest
(single source of truth — both sides read the same tuple; the expected
value lives in its own slot excluded from the file hash). Runtime
`_nx_cfi_mark`/`_nx_cfi_verify`: one-shot by design (re-entrancy must not
self-trip; a re-evaluable gate could be replayed to probe the expected
value), count must match exactly (fewer = skipped, more = duplicated/
reordered), failures route through `_nx_self_fail`. Fallback seed chain:
`_NX_CFI_SEED` else `_NX_SELF_HK` else "" — a gates-off loader has no
`_NX_SELF_HK` (measured regression documented inline). HONEST LIMIT in the
docstring: a file-reading attacker can forge the chain — raises coordinated
edits from one to several; not a wall.

### `obfuscator/ed25519_verify.py` — pure-stdlib RFC 8032 verification
Exists because the artefact cannot import `cryptography`; closes the
double-stamp attack (Merkle root and HMAC are both recomputable from the
artefact — neither binds the file to the publisher; a signature against an
embedded public key does). Verification only, no signing or private keys.
Extended-coordinate arithmetic, MSB-first double-and-add; both point-decode
and the S-range check enforced (skipping the range check admits malleable
signatures). Not constant-time — fine for public-data verification, never
for signing. ~30 ms per verification (measured), paid once per load.
Malformed input returns False, never raises — the loader's only options
are "verify" and "die quietly".

### `obfuscator/flow_entangle.py` — whitebox-flow entanglement
`WhiteboxFlowEntangler.entangled_sbox_lookup`: AES S-box lookups whose
index is modified by data-dependent branches fed by a feedback hash of
previous outputs, creating an entangled data-flow graph between rounds and
program state; `process_round` runs full rounds. Research instrumentation
rather than a pipeline pass.

### `obfuscator/timing_traps.py` — execution-timing tripwires
`_TimingInjector` wraps bodies in `perf_counter_ns` delta checks against a
threshold (default 1 ms); `hard_exit` selects the failure action.
Anti-single-stepping instrumentation.

### `obfuscator/marker_names.py` — per-build renaming of fixed runtime markers
Closes a cross-artefact signature: every build used to ship the same
identifier vocabulary, so an analyst could locate `_nx_kill` (the choke
point every gate funnels through — the exact function to patch) and the
`_NX_AUDIT_*` observer state without running anything. Renamed once per
build on the assembled loader source immediately before the string pass —
one substitution table so a partial rename (runtime NameError instead of
exit 137) is impossible. Emitters keep readable names in-repo so unit tests
keep asserting on `_nx_kill`. Covers both identifier uses and
`globals().get("<name>")` string literals via name-boundary regex.
Replacement token is ASCII underscore-prefixed: underscore so the renamer's
guard leaves it alone, ASCII so string tables/repr/bytecode cope.

### `obfuscator/reasoning_traps.py` — circular-dependency reasoning loops
`ReasoningLoopInjector` generates A→B→C→A call chains behind opaque
predicates that break the cycle at runtime: static analysis sees infinite
loops, execution completes. Insertion-point correctness documented inline:
trap defs must precede the first non-import executable statement
(provenance poisoning legally appends late imports — the old
last-import rule produced def-after-use NameErrors); circular references
still resolve only when the chain runs, so earlier placement does not
weaken the loop.

### `obfuscator/replay_poison.py` — entropy-dependent branch injection
`_EntropyBranchInjector` adds branches reading `os.urandom`-seeded entropy
buffer state with rotating indices — execution traces diverge per run,
poisoning replay/record-replay analysis.

### `obfuscator/residue_random.py` — per-build randomisation of fixed literals
Fixed literal tokens (`_NX_BUILD_ID`, version tags `NYS1`/`NX-ARTIFACT-1`,
separator/padding/header constants — 8 families) are a cross-build
signature: identical literals in two artefacts prove common provenance.
`build_residue_map(seed)` deterministically derives replacements from
SHA-256(seed); `apply_residue` does whole-token replacement on assembled
payload text (word-boundary — no substring corruption). Wired in
`build_pipeline` post-AST-mutation, default ON, guarded so it never breaks
the build; `enabled=False` or empty source is a no-op.

### `obfuscator/reorder_pack.py` — deterministic chunk-reorder + substitution container
Splits blobs into chunks, Fisher-Yates-shuffles chunk order via a
SHA-256-seeded counter PRNG (no `random` module — builds reproducible per
seed), applies a seeded 256-byte substitution table. `_SeededRng.randbelow`
uses rejection sampling with a two-byte path for n ≤ 65536 and a general
k-byte path beyond — the single-byte loop could never terminate for n>256
and the old two-byte path computed limit=0 for n>65536 (infinite loop);
both documented inline.

### `obfuscator/rep_diversify.py` — representation diversification (R1–R3)
Semantics-preserving rewrites, each with its exactness argument documented:
int-literal forms use only +/- over ints (no rounding); comparison flips
exact for all types including NaN; De Morgan only over side-effect-free
operands (Name/Constant — evaluation order of effectful operands would
change); `not not x`→`bool(x)` coerces identically; literal splits preserve
value and evaluation order; docstrings never rewritten; bool never treated
as int. Deterministic per seed, self-contained random.Random.

### `obfuscator/string_crypto.py` — ChaCha20 string encryption with allowlist
Additive companion to the legacy XOR path (`string_crypto` option:
`"chacha20"` default, `"xor"` legacy). `encrypt_string` produces hex seals
(None when allowlisted); `emit_decoder_source` emits the runtime stub built
on `chacha20.py`'s AEAD. Allowlist order: exact entries, `re:` regex
entries, then built-in safety nets (`_NX_PART_` prefix, `PLACEHOLDER`,
`__NX_STR_` — pipeline sentinels that must never be encrypted).

### `obfuscator/speculation_obfuscation.py` — Spectre-style training-sequence obfuscation
`SpeculationObfuscator` inserts branch-training gadget sequences
(8-step training length) that shape branch-predictor-visible behaviour;
research-family instrumentation.

### `obfuscator/chacha20.py` — pure-Python RFC 8439 ChaCha20 + HMAC-SHA256 AEAD
For **build-time string encryption** (see `string_crypto.py`). AEAD-equivalent
construction: random 96-bit nonce, stream counter starting at 1, 128-bit tag
= HMAC-SHA256(mac_key, nonce‖ciphertext) truncated, mac_key domain-separated
(`NX-CHACHA20-MAC-v1`) so key material is never reused between stream and
MAC. Wire format `nonce(12)‖ciphertext‖tag(16)`, tag verified with
`hmac.compare_digest`. Why not Poly1305: HMAC-SHA256 is stdlib-obviously-correct
and the goal is per-build authenticated string seals, not TLS interop. Why not
`cryptography`: not a project dependency, auditor builds may be offline. The
same core is emitted verbatim as `STUB_TEMPLATE` into payloads.

### `obfuscator/core/artifact_aead.py` — ChaCha20-Poly1305 for artifact core blobs
A **different construction** from `chacha20.py`: true RFC 8439
ChaCha20-Poly1305 (Poly1305 tag with proper clamping, not HMAC). On-artifact
format: nonce 12 B stored beside the payload key, body = ciphertext‖16-byte
Poly1305 tag, AAD `nixon-artifact-core-v1`. The plaintext inside the AEAD is
the LZMA-compressed packed payload — **order matters**: every byte the loader
later decompresses has already been authenticated. `PURE_PYTHON_AEAD_SOURCE`
is the canonical implementation string: exec'ed in-module for tests AND
embedded verbatim in the loader template, so the tested implementation is the
shipped implementation. Build side uses the `cryptography` package; tests
cross-check the pure-Python implementation against it.

### `obfuscator/key_emit.py` — XOR-split key emission
The fallback `BLOB_KEY` never appears as a contiguous hex literal (trivially
greppable): `split_key` emits two base64 XOR shares reconstructing at runtime;
`derive_effective_key` applies the per-build `_NX_BUILD_ID` salt —
`xor(raw_key, sha256(build_id))` cycled — so identical payload+key pairs still
produce different blobs per build. `_keystream` is a deterministic SHA-256-CTR
stream (stdlib only). `emit_key_loader` generates the runtime recomputation
snippet.

## Virtualization and native lowering

### `obfuscator/kernel_fast.py` — hand-optimized C fast tier for the lowering kernel
Exists because the default kernel passthrough compiles to one thin frame +
full Python call — measured native geomean ~2.95x of plain CPython, far
above vendor bands, because the passthrough does no real C work. The fast
tier emits Cython bodies with real specialization for curated pure-compute
ops: fixed-arity signatures (hot path avoids tuple/dict packing), direct
CPython C-API calls hitting type slots directly, and **exact semantic
fallback** — every fast body checks preconditions and delegates to the real
builtin on any deviation, producing the builtin's own TypeError with
identical message/type. `print` deliberately excluded (I/O side effects);
`getattr`/`setattr` stay passthrough (descriptor-protocol subtleties).

### `obfuscator/kernel_gen.py` — native lowering kernel generator
Generates the Cython `.pyx` kernel implementing the same call shapes as
`lowering_shim` but compiled to machine code with per-build renamed
symbols: module name `_nxk_<12hex>` + per-op salt derived from
SHA-256(build_seed) — two builds share no stable kernel symbol names.
`build_kernel`/`cythonize_kernel`/`emit_native_import`; graceful
degradation (missing Cython/compiler → (None, reason), never raises);
`NIXON_KERNEL_FAST_DEBUG=1` reports fast-tier non-engagement (a silently
never-engaged fast tier was indistinguishable from never-requested).

### `obfuscator/vm_score.py` — VM confidence scoring
14 weighted signals (cpuid_hypervisor 25, vm_processes 25, registry_keys
20, mac_prefix 20, wmi_bios 20, drivers 20, dmi_strings 20, fs_artifacts
15, net_adapters 15, services 15, timing 10, sysinfo 10, hw_constraints 10,
clock_bias 10; total 235). `emit_loader_snippet` produces the runtime
subset — registry-free/Linux-safe, excluding the two Windows-only signals;
embedded weights serialized via json.dumps so they match by construction.
`clock_bias` is the clock-interrupt-bias side-channel detector: tight-loop
delta distribution, flag iff p99/median > 50x AND tail fraction > 0.5%
(algorithm in `clock_bias.py`, native counterpart `runtime/src/timing.rs`).
Loader-wired ON by default at monitor tier — no kill path unless NIXON_KOD
armed.

### `obfuscator/vm_dispatch.py` — function-level virtualization, two dispatcher families
Compiles eligible Python functions to stack-VM bytecode executed by an
emitted interpreter. VM-A: while-loop if/elif switch dispatcher; VM-B:
threaded table of handler closures — materially different handler layouts
(VM-B routes all six comparisons through one parametrized helper, VM-A
inlines each). Per-build diversification: opcode numbers shuffled, elif
order shuffled, handler table order shuffled. **Eligibility is a
conservative allowlist** with documented soundness conditions: posonly/
pos-or-kw params only; no decorators/nested/global/nonlocal/yield/try/
import; no calls except range() in For headers (executed by real range()
so exact bounds/int-validation/zero-step errors come from CPython itself);
no Attribute/Subscript. AND/OR short-circuit exactly like CPython and
return the deciding operand — even call-free operands can raise (division
by zero) so eager evaluation would be observable. Signature/docstring
preserved exactly; deterministic per seed.

### `obfuscator/lowering.py` — semantic lowering registry + AST pass
Rewrites call sites for covered operations to `_nxk_<op>(...)` kernel calls.
20 families: 15 default-ON (io, scalar, string, container, service,
protocol, function, import, fusion, list, dict, set, tuple, bytes, range) +
5 opt-in (arithmetic, truth, slice, format, augassign). `--lowering` CSV
syntax: "all"/"none"/"+arithmetic"/"-io"/bare names add to defaults;
unknown names raise ValueError. Method-call lowering: `recv.<meth>(args)`
with plain-Name receiver routes to the kernel with receiver prepended
(`s.split(",")` → `_nxk_str_split(s, ",")`); explicit dotted roots keep the
no-prepend rewrite.

### `obfuscator/lowering_shim.py` — Phase-1 pure-Python reference kernel
Every `_nxk_*` name the AST pass emits, with identical call shapes to the
future native kernel — lowered output runs without any native artifact and
the --pytoc swap is import-only. Each shim delegates to the real builtin:
**no behavior change by design** — the obfuscation value is the call-shape
change; native helpers are Phase 2 (`kernel_gen`/`kernel_fast`).

### `obfuscator/macros.py` — user macros + trial parsing
Build-time macros expanded without executing: `IS_OBFUSCATED`→True,
`GET_HWID()`→hwid string literal. Runtime macros left for runtime with
helpers from `emit_runtime_helpers`: `SELF_DELETE()`, `SECURE_DELETE(...)`,
`CRASH()`, `DETECT_FILE_TYPE(path)`. `collect_macros` is a pure AST scan —
never executes; dotted forms deliberately not collected because the
expander only rewrites bare forms.

### `obfuscator/dataflow.py` — data-flow obfuscation
Obscures variable definition-use relationships to defeat symbolic
execution. Config-gated through `shadow_config.advanced_protection_enabled`
—the canonical resolution layer (union semantics documented in
shadow_config.DOCUMENTED_PRECEDENCE); the module-level wrapper exists
because tests and needle tooling patch that name.

## Licensing and access control

### `obfuscator/licensing.py` — offline-signed licence tokens
Token = small JSON document + Ed25519 signature over the canonical form
(`json.dumps(payload, sort_keys=True, separators=(",", ":"))`). Asymmetric
on purpose: a customer extracting the public key can check but never mint —
the reason this does not use the shared HMAC key. Offline-first because a
signed expiring token works air-gapped today and is the same token a server
would issue later. Explicitly not done here (documented in-module): issuing
service, revocation infrastructure, per-customer accounts. CLI:
`python3 -m obfuscator.licensing {issue,verify,pubkey}`.

### `obfuscator/trial_bind.py` — trial deadline MAC-binding + rollback detection
`trial_token = HMAC-SHA256(build_key, hwid_fp‖"|"‖deadline_iso)`. With
`--hwid` the fingerprint is the HWID string (moving machines breaks the
trial rather than extending it); without, a machine-stable composite
fallback (`platform.node()`, MAC via `hwid.machine_mac`, machine-id,
system/machine) — documented caveat: OS-surface-derived, spoofable; pass
`--hwid` for a strong binding. Runtime: constant-time re-verify, absolute
deadline check, and rollback detection via a sealed last-seen timestamp in
a platform-appropriate dotfile (XDG_STATE_HOME/LOCALAPPDATA/
~/Library/Application Support); `now < last_seen - 300s` → refuse.
`build_key` is a fresh 32-byte secret per build embedded only as an opaque
literal. Honest residual: deleting the dotfile restarts last_seen — stated.

### `obfuscator/licence_replay.py` — replay protection + key versioning
`key_version` is a signed payload field (a loader built for generation N
refuses generation M — unsigned, an attacker would just edit the number);
`nonce` gives every token distinct identity so replay is detected by
identity not timing. `ReplayLedger` (sqlite) records seen token identities;
a second presentation inside the window is refused; window bounded by both
`expires_at` and optional `max_age`. HONEST LIMIT in the docstring: a
client-side ledger is only as trustworthy as the client — raises replay
from free to requires-a-local-step, same class of improvement as CFI, not
a server-side guarantee.

### `obfuscator/key_lifecycle.py` — key rotation policy + revocation lists
`KeyPolicy` (signed, `nx-key-policy/v1`): current + minimum accepted
generation — a token for a retired generation is refused even though its
signature verifies ("validly signed" vs "currently accepted" — the point of
rotation). `RevocationList` (signed, `nx-revocation/v1`): licence ids +
optional nonces, ordered by `issued_at` so a stale list cannot un-revoke.
Both checked inside `licensing.verify` so callers cannot skip them.
`rotate_keys` models derivation so rotation is testable without deployment.
Honest limit: enforcement by an honest client — genuine revocation needs
issuer reachability.

## Runtime integrity and memory protection

### `obfuscator/kill_ladder.py` — the single-failure-path choke point
Every migrated tamper gate (vm_score, driver_blocklist, hook_detector,
trial/watermark enforcement) funnels through `_nx_kill(reason, holders)`:
(a) overwrites bytearray/memoryview key holders in place (immutable bytes
can only be dropped via `del`); (b) wipe + exit only — detached
self-corruption stays a separate opt-in; (c) exit 137 ALWAYS via
`os._exit` — never `sys.exit`, because cleanup handlers (atexit/finally/
flush) could dump state; (d) silent by default (crash_suppress
philosophy); `NIXON_LADDER_DEBUG=1` prints the reason. Documented non-tamper
variances (not ladder violations): CRASH user macro (exit 1 — explicit
caller-visible failure), timing-traps hard_exit, py_matrix version gate.
No warn tier in the ladder itself — Monitor tiers live in
`runtime/src/hydra.rs`; the ladder is the Enforce end.

### `obfuscator/frozen_snapshot.py` — stdlib file-snapshot integrity
Build-time records `{module: sha256(file bytes)}` for a curated stdlib
list; runtime re-hashes on the target, fails closed via
`_nx_kill("integrity-snapshot")`. **Version binding is critical**: stdlib
bytes differ across CPython releases/distro patches, so enforcement only
when the embedded `_NX_SNAPSHOT_TAG` equals the runtime version — any
mismatch is report-only never-kill and callers must emit the DISABLED
literal path. Missing files SKIPPED never failed (frozen/zipimport/builtin
modules lack .py paths — documented not hidden). Opt-outs: runtime
`NIXON_SNAPSHOT_OFF`, build `--no-snapshot`.

### `obfuscator/secure_temp.py` — secure temporary-file primitives
`secure_write_temp`: O_EXCL|O_CREAT|O_RDWR|O_NOFOLLOW mode 0o600 with
explicit fchmod against umask; O_NOFOLLOW redundant on POSIX (O_EXCL
already refuses symlinks) but makes the property explicit and portable;
100 collision retries with fresh random names. Plus stale-file purging,
multi-pass secure unlink, and a runtime loader snippet counterpart.

### `obfuscator/watermark_gate.py` — refuse-to-run watermark enforcement
`tag = HMAC-SHA256(build_key, b"nx-watermark-v1|" + watermark_bytes)`;
runtime re-verify is constant-time. A sealed presence marker must exist
verbatim in artifact globals — absence means the watermark block was
stripped. Failure routes to `_nx_kill("watermark-" + verdict)`. No
watermark configured → literal `_NX_WATERMARK_GATE = "DISABLED"`, artifact
runs unchanged (never break unmarked builds). Deliberately no machine
binding — copying is the trial/HWID layer's job.

### `obfuscator/honeypayload.py` — decoy payload at a shallower layer
A second plausible payload sealed at a shallower layer under a **different**
key: an analyst breaking the outer layer finds a complete self-consistent
program with no signal it is not the deliverable. Design constraints are
tests: plausible (real-looking logic, working main), self-consistent
(sensible output when run), cheap, **inert with respect to the real payload**
— the decoy key derives from operator-held build secret material, never from
licence or artefact-public values, so breaking it teaches nothing about the
real key chain. Emitted as `_NX_HONEY_PACK`; the loader ignores it on the
normal path — a static analyst finds two candidates and cannot tell which
without doing strictly more work than recovering the real one.

### `obfuscator/decoy_apis.py` — semantic decoy API injection
Injects convincing decoy functions (validate_license, decrypt_license,
verify_customer…) with typed signatures, docstrings, real-looking algorithms,
error handling and return values — plausibility-crafted bait distinct from
the honeypayload mechanism.

### `obfuscator/clock_bias.py` — clock-interrupt-bias side-channel detector
Tight-loop `perf_counter_ns` delta distribution: bare metal clusters tightly;
hypervisor/debugger/emulator clock-interrupt exits create a recurring
bimodal tail. Flag iff BOTH p99/median > 50x AND fraction of deltas >10x
median exceeds 0.5% — a single slow iteration can move neither, so one-off
scheduling noise cannot flag; degenerate timers never flag. Mirrors
`runtime/src/timing.rs` over integer nanoseconds with shared-vector parity
tests. **Live verdicts are DIAGNOSTIC/NON-GATING permanently**: scheduler
preemption, CI load, power management and steal time widen tails on clean
metal — a live verdict never gates execution and never contributes more
than Monitor-tier confidence weight. Deterministic verdicts only from
explicit delta vectors. Loader fragment `_nx_has_clock_bias` wired into
vm_score by construction, default ON.

### `obfuscator/hook_detector.py` — site-packages audit-hook plant detection
An attacker writing into site-packages can plant a .pth/sitecustomize whose
import-time code calls `sys.addaudithook`, observing every audit event of
the protected process. The bootstrap snippet wraps `sys.addaudithook` so
future additions are attributed by walking caller stack frames: any frame
inside site-packages (while the protected entry module is not) is a plant →
`_nx_kill("audit-plant")`, opt-out `NIXON_AUDITHOOK_PLANT_OFF`. Legit
in-tree hooks pass through; frozen/builtin frames skipped never flagged.
V10 timing additions: passthrough counting, wrapper-identity re-verification
(`_nx_audit_verify` — replacement fails closed), bootstrap canary registered
via the ORIGINAL addaudithook so bootstrap never self-flags. Honest
limitation documented: CPython exposes no API to enumerate installed hooks.
