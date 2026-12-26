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
  execution; `polymorph_cpp_stub`, `load_tls_ca_bundle` support
  packaging;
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
classes driven by `obfuscator/core/sources.py::apply_ast_mutation`. Per-pass behaviour is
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

### `obfuscator/core/crypto_profile_v2.py` — built-in `nx-crypto-v2` profile (2026-12-21)

Implements the default native payload protection (no new CLI flag): RFC 5869
HKDF-SHA256 extract/expand key schedule, canonical context binding, fresh
random 96-bit nonces, NXAE2 ChaCha20-Poly1305 envelope sealing/parsing/opening
(build side uses `cryptography`; stdlib-only runtime reuses canonical
`artifact_aead.py` RFC 8439 source verbatim), metadata MAC, and profile alias
resolution. Native builds select it via existing `--package native` /
`--package native-only`; historical G2 artifacts remain NXS1. Locally tested
(`tests/test_crypto_profile_v2.py`, 62 tests, vectors in
`tests/fixtures/crypto_profile_v2_vectors.json`); independent cryptographic
review is NOT performed and the profile is not used in Campaign G2 evidence.
See `docs/CRYPTO_ARCHITECTURE_V2.md`, `docs/CRYPTO_ENVELOPE_V2.md`,
`docs/CRYPTO_KEY_LIFECYCLE_V2.md`, and `docs/CRYPTO_THREAT_MODEL_V2.md`.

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
All 20 families are unconditional since 2026-12-09 (io, scalar, string,
container, service, protocol, function, import, fusion, list, dict, set,
tuple, bytes, range, arithmetic, truth, slice, format, augassign) — the
`--lowering` selector was removed with the rest of the weakening surface.
Method-call lowering: `recv.<meth>(args)`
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

### `obfuscator/internal_rename.py` — proven-internal method analysis
A (class, method) pair is proven internal iff: defined in a class body;
not dunder (operator-protocol exempt); every use resolves inside the same
class body — no external attribute access, no getattr/setattr string
reference, no `__all__` export, no decorator implying external contract
(only plain staticmethod/classmethod keep eligibility). Conservative by
design: any doubt → not internal. Whole-module only — cross-file reasoning
impossible, documented as a necessary limitation. Wiring:
`apply_ast_mutation(..., {"rename_internal": True})`, default OFF.

### `obfuscator/classification.py` — three-category pipeline routing pass
Classifies functions into standard (90-95%), crown_jewel (5-10%), or
jit_target (<1%) routing: standard → Shadow IR/LLVM native path; crown
jewel → VM bytecode compilation; jit target → encrypted template + JIT
specialization. Explicitly documented as NOT the same taxonomy as
`scripts/classification/` (5-category AST triage driving per-pass
selection) — different consumer, do not merge. Supports `@protect(...)`
decorations as explicit overrides. CLI: `scan`/`classify` subcommands.

### `obfuscator/stdlib_verify.py` — stdlib function monkeypatch auditing
Build-time records sha256 for ~20 critical stdlib functions (source-hash
preferred, bytecode fallback for C builtins); runtime re-checks a cheap
bytecode-only subset, fails closed via `_nx_kill("stdlib-tamper")`.
False-positive discipline: only functions checked (never module file bytes
—that is frozen_snapshot's layer); `sys.addaudithook` **deliberately
excluded** because hook_detector legitimately wraps it — auditing its
identity would self-flag every artefact. Same version-binding as
frozen_snapshot: enforcement only on exact tag match, otherwise
report-only. Opt-outs `NIXON_STDLIB_AUDIT_OFF` / `--no-stdlib-audit`.

### `obfuscator/nyser.py` — marshal-free code-object serializer (NYS1)
Serializes code objects to bytes WITHOUT marshal and rebuilds at runtime
from a template captured from a freshly-defined lambda — unhookable via
attribute rebinding, no `marshal.loads` reference on the hot path. Wire
format versioned (magic NYS1, format version, producer py version, recursive
node stream with zigzag varints). Security properties: hooking marshal does
nothing; the template comes from a lambda inside the loader so payload
bytes alone never describe a full code object; SHA-256 of the node stream
verified before reconstructing; body size capped before parsing. Cross-
version payloads REFUSED (code-object fields drift per minor version);
supported 3.10–3.14 with 3.14 PEP 649/750 notes verified by golden tests.

### `obfuscator/section_split.py` — section-split sealed streaming
Wired for sectioned/hybrid profiles, with `--section-count` selecting the section count: the payload travels as N independently sealed sections instead of
one blob, so the full encrypted payload is never resident in a single buffer.
`_wants_sections` excludes `native_only`, so section splitting is **inactive in
the Campaign G2 `absolute-native-only` profile** (which uses the NXS1 stream
envelope); see `paper/main.tex` Table 2.
and a partial dump yields no complete code object. Same effective key the
loader already derives — no second key introduced. Wire format per section:
`{i, n, salt, nonce, data}`, data = XOR-stream over sha256(plaintext)+plaintext
(transport-only seal; HWID lock composes on top). Memory discipline:
join-then-wipe — caller must `_nx_wipe` after exec. RO-after-load (GAP #18):
`seal_joined`/`stream_join_sealed` copy plaintext into a dedicated anonymous
mmap and mprotect THAT mapping PROT_READ — the dedicated mapping owns its
pages so unrelated heap objects cannot be wedged. `pack_json` build half,
`emit_loader_snippet` runtime half; tampered/truncated/mis-keyed packs fail
closed through the kill ladder. Structural validation from `pack_state`.

### `obfuscator/anti_rea.py` — counter-REA shields (port of BLA)
Three layers acting on what an analyzer *extracts*: **Poison** —
authoritative-looking evidence text and canary credentials a
credential-redacting model blanks out (taking context with it); **Exhaust**
— high-salience bait procedures and decoy call chains spending analyzer
budget; **Muddle** — conflicting/truncated inventories. Everything inert:
decoys defined never called, no import-time work, payload behaviour
unchanged. Deliberate divergences documented: classifier-directed bait ON
unconditionally (it steers what a classifying analyser
does rather than what the artefact is); no URL-parsing exploits (would be a
dependency on someone else's defect); Python-only. `AntiReaInjector` +
`inject(source, intensity, seed, ...)` entry point.

### `obfuscator/native_harden.py` — emit-then-VERIFY platform hardening
The review constraint shapes the design: this machine is Linux and cannot
inspect PE/Mach-O, so the honest design is (1) drivers emit hardening flags,
(2) the RUNNER proves with platform-native tools what actually landed, proof
travelling in the run attestation. `verify_pe_bytes`/`verify_macho_bytes`
parse produced objects and report what headers ACTUALLY say — a compiler
ignoring a flag shows as `applied: False` not a reassuring log line. Windows:
/DYNAMICBASE /NXCOMPAT /GUARD:CF /CETCOMPAT /HIGHENTROPYVA /GS /guard:ehcont;
Authenticode NOT emitted (needs a real certificate — fake-signing worse than
not signing; recorded as operator step). macOS: PIE, stack-protector-strong,
dead_strip; Hardened Runtime applied by codesign not the compiler, verified
from the CodeDirectory when a signature exists.

### `obfuscator/driver_blocklist.py` — read-only BYOVD driver gate
Deliberately narrow defensive-only scope: pure enumeration + blocklist
comparison — no driver loading, no ring-0, no IOCTLs, no writes. Sources:
Linux `/proc/modules` first column; Windows `EnumDeviceDrivers` +
`GetDeviceDriverBaseName` via ctypes returning [] on any failure. ~20
known-vulnerable/malicious driver stems from public LOLDrivers knowledge;
legit AV/VirtualBox drivers deliberately excluded (false positives there
would be a fail-closed availability bug). **OFF by default**, armed by
`--driver-check` or live `NIXON_DRIVER_CHECK=1`; disarmed `driver_check()`
enumerates but never exits; armed hits fail closed via
`_nx_kill("driver-blocked")` plus a best-effort 60 s daemon re-check thread
(errors kill only the thread, never the app).

### `obfuscator/remote_exec.py` — split execution: removal, not hiding
Every other protection hides code; this **removes** it: an `@remote`
function is not compiled into the artefact — the artefact carries a stub
calling the operator's service; only the service holds the implementation.
Verified by test: the built artefact is grepped for the implementation's
distinctive constants, required absent. Fail closed: unreachable service
raises rather than returning a plausible default. Protocol-v1: HMAC over
(function name, typed canonical args+kwargs, nonce, binary64 timestamp);
server rejects stale timestamps and reused nonces. HTTPS JSON; plain HTTP
only for the loopback reference relay. Secret from environment never
source. Customer identity/TOTP are reserved transport fields, not
implementation kwargs.

### `obfuscator/provenance.py` — provenance-marker removal
Scans and removes/replaces identifying markers. Notable architecture: the
master gate is a module-level mutable global INITIALIZED from the canonical
`shadow_config.advanced_protection_enabled()` resolution layer (falling
back to the historical static True if unavailable) — this is what makes the
config file actually govern the module; tests rebind the name, so it stays
a plain module global rather than a per-call lookup.

## Counter-analysis and adversarial passes

### `obfuscator/adaptive_rewriter.py` — benchmark-feedback-driven rewriting
`AdaptiveRewriter.rewrite(profile, source)` applies replacement protections
based on `WeaknessProfile` feedback from benchmark results: homoglyph
renaming, opaque predicates, exec/eval injection, mimicking junk, decoy
APIs, misleading imports, safe duplication, string encoding. History
persisted in `build/feedback_history.json`; SyntaxError in source returns
the original with a warning (never breaks the build).

### `obfuscator/adversarial.py` — adversarial dead code + prompt-injection strings
`inject_adversarial_code` injects dead code patterns (AST level) and
prompt-injection strings/comments (source level) to derail LLM-based
analysis. Load-bearing historical correction documented inline: junk
templates are inert scalar arithmetic only — earlier versions called
numpy/torch, wrong twice over (numpy faults natively on 3.14/Windows
killing artefacts; the IR compiler cannot represent tensor expressions so
the shadow build failed). Decoder stubs and protected function ids are
respected; `_is_seal_literal` guards encrypted-string seals.

### `obfuscator/llm_resilient.py` — LLM-context-saturating passes
`ContextCollapseObfuscator`: deeply nested control flow (depth ~20), dead
variable chains, guard variables drawn from a pool of security-looking
names (`_nx_license_valid`, `_nx_tamper_protect`…), base64 string literals.
`HoneyFunctionInjector`: plausible dead functions with real algorithms but
zero data-flow — look essential to superficial inspection, never reached.

## Attestation, provenance and supply chain

### `obfuscator/build_manifest.py` — signed build manifest
Binds an artefact to the inputs that made it: sha256 of artefact and source,
compiler+linker identity (version strings), Python/Cython versions, transform
families actually applied, native module hash, seed *classes* (reproducible
vs diversified) without the seeds, timestamp and build id. Ed25519-signed
when a key is configured; without one the manifest is still written marked
`signed: false` — an unsigned manifest that verifies hashes beats none, and
claiming a nonexistent signature would be worse. `verify_manifest` returns
structured results so CI gates can fail on them.

### `obfuscator/authenticode.py` — real Authenticode signing mechanism
Gated on operator-supplied certificate (`NIXON_AUTHENTICODE_CERT/KEY/PASS`) —
a self-signed cert is not trusted by Windows and shipping one would make the
artefact look signed while changing nothing the OS enforces. Implements the
actual format: signature in the PE security directory as a WIN_CERTIFICATE
blob, digest computed with checksum field/certificate table entry/certificate
data zeroed — getting that wrong produces a file that carries a signature
and fails every verifier. Stated scope: structurally valid digest-correct
signature; TRUST depends on the operator's chain. No RFC 3161 timestamping
(operator should timestamp out of band — stated, not implied otherwise).
One signer, whole file, no page hashes.

### `obfuscator/authenticode_verify.py` — fail-closed CMS verification
Verifies the actual WIN_CERTIFICATE: bounded PE/DER structure, spcIndirectData
content type, signed attributes, signer signature, encapsulated PE digest,
optional exact signer-certificate pin. Cryptographic CMS verification
delegated to the OpenSSL `cms` backend; no substring/OID search; a missing,
failing or timed-out backend always returns `ok=False`. `-noverify` skips
PKI chain trust, NOT the signer signature or message digest.

### `obfuscator/secure_update.py` — update verification decision logic
Targets the attacks that matter against updaters: **downgrade** (monotonic
`sequence` persisted client-side + signed `minimum_sequence`); **freeze**
(not fully solvable without a trusted clock — `published_at` recorded,
verifier may supply max age, limitation stated); **cross-artefact
transplant** (artefact+channel+version signed together); **keystore
rollback** (`key_id` inside signed payload); **partial write**
(`stage_update` writes temp-then-renames in the same directory — destination
is either old or complete new). Does NOT fetch or run anything — fetching
and swapping are operator policy, and an auto-downloading updater is an RCE
surface by design. Everything is decision logic over bytes the caller
already has — testable without network.

### `obfuscator/rollback.py` — anti-rollback high-water mark
Monotonic integer `protection_level` recorded in the signed build manifest
(integer not marketing version — ordering cannot be gamed by string forms).
Runtime compares its level against a persisted high-water mark beside the
artefact: below → refuses to run; above → mark raised. Mark is HMAC'd with a
domain-separated rollback key preferring customer/licence lineage roots (so
payload-key rotation doesn't invalidate lineage); the raw payload key never
appears as a contiguous rollback secret. HONEST LIMITS in docstring: deleting
the file defeats it; freshly re-keyed artefacts start a new lineage; real
anti-rollback requires the issuer — raises casual rollback from "copy a file"
to "delete a file AND know you had to", useless against a determined local
attacker, and says so.

## Research and validation instrumentation

### `obfuscator/post_build_attack.py` — post-build self-scoring loop
Closes the measurement loop: after a build, runs a small attack against the
fresh artefact, records in the campaign JSON shape, re-ranks. Default
attacker is a deterministic static probe (no network/model — greps
ground-truth names, distinctive constants, plaintext markers; catches leak
regressions in milliseconds). Optional model attack via kern harness with
`--model`+`KERN_API_KEY`. **Never fails the build** — a scoring error records
an error cell.

### `obfuscator/bench_layers.py` — measurement-driven layer selection
Turns benchmark measurements into build recommendations: resistance =
1−recall, cost = surface_chars, value = resistance/cost — a layer adding 2 MB
stopping nothing scores ~0. Honesty rules baked in: single-model measurement
is weak evidence (report says how many cells back each number, refuses to
rank with none); cracked is primary, recall refines; unmeasured layers
reported as unmeasured never assumed; recommendations advisory only.

### `obfuscator/py_matrix.py` — CPython version-matrix registry — **registry-only, unwired**
Centralizes minor-version knowledge (3.10–3.14, `FEATURES` per-feature
min-version metadata). **Wiring status verified by deep trace: the module is
not imported by the pipeline** — `emit_version_gate` has no non-test callers;
the loader's actual version gate lives directly in the `LOADER_HEAD` template
in `core/sources.py` (`_REQUIRED_VERSION` + the same CI-scoped bypass pair).
The module is the canonical version-knowledge registry whose *convention* the
template follows: the bypass `NIXON_VERIFY_SKIP_VERSION_CHECK` requires BOTH
itself AND a CI gate var (`NIXON_CI`/`NIXON_ALLOW_SKIP`) — SKIP alone holds
the gate. CI-only by rule: loading a cross-minor-version payload misbuilds
code objects; "new version-gate bypasses require the CI scope".

### `obfuscator/algo_templates.py` — shared real-algorithm templates
The `_REAL_ALGO_SOURCES` pool (base64_decode, crc32, …) extracted from
llm_resilient — genuine working algorithm implementations used to make
honey-functions and decoy APIs plausible rather than stub-like.

### `obfuscator/function_intent.py` — semantic-purpose obfuscation
`FunctionIntentObfuscator` renames functions misleadingly (a curated
`_MISLEADING_MAP` — encrypt→compress/serialize, validate→derive_key…),
swaps signature parameter order, injects fake docstrings (LZ77 compression,
CRC-64, S-box tables…), wraps bodies in unrelated-looking code so an LLM
misreads the function's real purpose.

### `obfuscator/attestation.py` — artefact self-signature verification
Closes the double-stamp attack measured 2026-11-19: Merkle root and HMAC
are both recomputable from artefact-carried material, so they prove internal
consistency not origin. The artefact carries a PUBLIC key and verifies a
signature over its own bytes — the private key never ships. Scope stated:
binds file to key holder; does NOT stop an interpreter-controlling attacker
(point-of-use redundancy — CFI/late self-check/kill ladder — answers that);
does not verify the native blob separately (it travels inside the signed
text). The inline verifier is the same RFC 8032 construction as
`ed25519_verify.py` cross-checked against `cryptography` — that cross-check
is what makes the inline copy trustworthy. Both slots excluded from the
file hash: a value cannot be part of what it describes.

### `obfuscator/remote_attest.py` — challenge-response build provenance
Honest scope stated before any code: NOT hardware attestation — no TPM, no
enclave; a host controlling CPU+OS can lie to any process. What it provides:
the artefact proves possession of a build-specific secret and states the
identity of its running code in one signed statement with a fresh nonce —
defeating stale-response replay, cross-build substitution, and post-signing
payload swaps. `verify_response` requires the challenge passed in and
refuses mismatches (a verifier not checking its own nonce has implemented
a log line, not attestation). Threat model stated: in-process attackers can
extract the signing key and forge statements — raises the cost of
impersonating a build you do not have; cannot make a compromised host honest.

## Runtime protection core (deep architecture in SECURITY_FEATURES §3.3–3.4)

### `obfuscator/memguard.py` — anti-dump policy emission
Measured problem driving the design (PyDeObsBench 2026-11-18): payload
secrets readable in `rw-p [anon]` pages for 91% of artefact lifetime — 4/4
secrets recovered including a production database password. Cannot fix that
(CPython gives no guaranteed erasure — the review says so); what it does is
remove the cheap channels: `PR_SET_DUMPABLE=0` (measured: makes
`os.open("/proc/<pid>/mem")` fail EACCES even for the parent — the channel
the probe itself uses), `RLIMIT_CORE=0` verified by read-back. NOT attempted
and stated: MADV_DONTDUMP on the interpreter heap (Python exposes no portable
heap range — a guess would be a false claim), swap beyond mlock scope.
`emit_fork_guard` implements the stage-0→pivot→worker chain documented in
SECURITY_FEATURES §3.3b. `_strip_shipped_comments` removes full-line comments
from emitted code — the enforcement is intentionally readable (operator
decision) but the artefact does not ship a tutorial on its own mechanism.
Self-reporting under `NIXON_MEM_REPORT` so benchmarks check the control
rather than trusting the build log.

### `obfuscator/split_bootstrap.py` — Shamir threshold key + fragmented decoder
Reuses the EXISTING Shamir implementation in
`scripts/dispersal/payload_dispersal.py` — no reimplementation. GF(251)
criticality: secret bytes ≥251 do not roundtrip (verified 2026-09-22: ~10/20
random keys failed), so the raw key is hex-encoded first (hex bytes < 251,
lossless for any key) and the hex bytes are what get split — documented, not
hidden, in every fragment helper. Fragmented decoder: `_nx_sb_collect` knows
WHERE shares live never the combine math; `_nx_sb_combine` knows HOW never
the locations or salt (fails closed on wrong share count); `_nx_sb_activate`
collect→combine→apply build-id salt (same derivation as
`key_emit.derive_effective_key` so the split path yields the SAME effective
key)→cache in `_NX_SB_KEY`→wipe holders. Lazy first-use only.

### `obfuscator/core/c_core_build.py` — nixon_core.so build helper
Builds the C core the FHE/ORAM bootstrap loads from the artefact's own
directory. **Critical honest status**: `LOADER_SYMBOLS` (FHE_new,
FHE_encrypt_batch, FHE_dec_batch, ORAM_new, ORAM_access) are NOT implemented
in the C sources — the loader's FHE/ORAM bootstrap always takes the
pure-Python fallback where encrypt_batch/dec_batch are **no-ops**. The build
reports which symbols are present rather than implying the accelerated
backend is in play — documentation must never claim active FHE/ORAM
protection. One helper so both build paths put the library where the loader
looks.

### `obfuscator/all_preserve.py` — `__all__` export preservation
Read-only AST analysis: `extract_all_names(tree)` returns (names, dynamic) —
statically known exports, plus whether `__all__` is computed (call/
comprehension/concat/star-unpack — unresolvable without executing, callers
leave source untouched and warn). Wired in `apply_ast_mutation`: names added
to both renamers' reserved sets before they run. The `__all__` name itself is
already renamer-reserved; the names inside it are what this protects.

### `obfuscator/dep_guard.py` — build-time dependency verification
Closes the gap between declared pins and the actual build environment —
measured motivation (2026-11-18): requests 2.33.0→2.34.2 and cython
3.0.12→3.2.1 mismatches on the dev machine itself, both silent, neither
breaking the build — a different Cython emits different C. Deliberate scope
split: versions fully checkable (`importlib.metadata` vs lock, no network);
wheel hashes NOT checkable after install (the lock's hashes describe
distribution artefacts — RECORD holds different-format per-file hashes;
artifact-hash verification is the installer's job, hence CI's
`--require-hashes`); per-file integrity checkable and done — RECORD hashed
per installed file, catching edited modules even when version strings match.

### `obfuscator/hwid_lock.py` — HWID-locked payload encryption
AES-CTR-like stream via SHA-256(key+nonce+counter) XOR; encrypt-then-MAC
keyed HMAC-SHA256 over salt+nonce+ciphertext with a domain-separated PBKDF2
derivative — wrong HWID or tampered data raises ValueError before any
decryption. Fingerprint formats: dynamic (default, runtime-collected) or
static canonical `HWID:<64 hex>` embedded as `_NX_HWID_STATIC` — binds the
artefact to a known value instead of dynamic collection; PBKDF2 derivation
unchanged downstream, non-static strings pass through byte-identical.

### `obfuscator/runner_attest.py` — farm-runner integrity verification
Pure decision logic (no I/O — testable without a farm): the controller
checks `runner-attestation.json` (schema nx-runner-attestation/v1) stating
runner environment, payload sha256 (bytes the runner was GIVEN), C hash,
seed classes, transforms, and per-artifact hashes. Catches a runner that
diverged from the expected payload or hands back bytes different from what
it attested. HONEST LIMIT: does NOT catch a runner that attests honestly
while compromising the compiler with unchanged hashes — that needs
reproducible builds or signed toolchains, out of scope, stated in-module.

## Split execution service backend

### `obfuscator/cloudflare_remote.py` (3149 lines) — the serverless remote-execution target
Generates a self-contained Python Worker keeping `@remote` implementations
in Cloudflare. Architecture:

- **Credential derivation, never embedded secrets**: worker-only master
  secret derives per-customer HMAC/TOTP credentials
  (`derive_customer_credentials` — purpose-separated `_customer_material`);
  a legacy shared-secret mode survives only as explicit compatibility
  opt-in. `write_master_provisioning`/`write_customer_provisioning`/
  `write_totp_provisioning` emit operator-side enrolment material
  (8 single-use enrol tokens per customer, otpauth URIs).
- **Protocol**: the same protocol-v1 HMAC envelope as the Rust relay, plus
  **two independent authenticator TOTP codes** per request; verified-code-
  pair replay limitation (default single-use pairs, TTL 120 s); timestamp
  skew bounded at 300 s; nonces rejected with strong consistency via a
  SQLite-backed Durable Object (`SecurityRegistry`).
- **Abuse surfaces bounded**: per-minute rate limits, per-day quotas,
  TOTP-failure throttling, anomaly detection on approval bursts, pending-
  approval caps, metadata-only audit events.
- **WebAuthn phone-approval path**: CBOR decoding, attestation parsing,
  ES256 signature verification (pure-Python P-256 — same construction as
  webpush.py), origin/rp-id validation, enrol/pending/approval message
  binding — phone approval implemented without compiled dependencies.
- **Web Push**: the embedded `_wp_*` VAPID implementation mirrors webpush.py
  (the worker cannot import the package).
- **Build side**: `cloudflare_worker_source`/`write_cloudflare_worker`
  emit the deployable project (`worker.py` + `remote_impl.py` + wrangler
  config), permissioned private (`_write_private`/`_chmod_tree_private`);
  `admin_call`/`main` provide the operator CLI for customer administration.
  The generated file is marked DO NOT SHIP TO CUSTOMERS — it is the
  operator-side service runtime.

### `obfuscator/cloudflare_remote.py` — request-handling internals (deep trace)

The generated Worker's runtime architecture, traced through the template body:

**`SecurityRegistry(DurableObject)`** — strongly-consistent security state in
SQLite. Tables: `nonces`, `usage_windows` (rate/quota/TOTP-throttle counters),
`approval_keys` (with `cred_id` column migration — CREATE TABLE IF NOT EXISTS
never adds columns, so upgraded deployments ALTER once; pre-existing WebCrypto
rows keep empty cred_id and remain unusable for passkey ceremonies, the
intended fail-closed outcome), `enrol_tokens` (single-use, hash-keyed),
`pending_requests`, `customer_state` (disable flag), `decision_log`,
`approved_functions`, `push_subs`. Key semantics:

- `check_and_store` — nonce replay rejection, rate-limit, quota, and
  verified-TOTP-pair replay limit in one serialisable unit: Durable Object
  storage is synchronous within one object, so no request can interleave
  between the quota checks and the inserts (the consistency argument).
- `begin_totp_attempt`/`finish_totp_success` — throttling counts only
  HMAC-valid attempts: success decrements the provisional count, failure
  leaves it — online six-digit guessing is throttled without charging
  HMAC-invalid spam to a victim.
- `enrol_key` — token consumption and key insertion are serial within the
  object so two enrolments of the same token cannot interleave; the
  column migration is repeated inside enrolment because a constructor that
  ran before the upgrade must never strand a consumed token.
- `create_pending` — per-customer pending-approval backlog cap
  (`backlog-full`), expiry sweep on every creation.

**`Default(WorkerEntrypoint)`** — typed request dispatch:
rpc/enrol/pending/approve/poll/subscribe/admin. GET serves the approval page
(CSP-locked, no-store) and service worker. Request hardening: body capped at
1 MB, protocol version pinned, `json.loads` on raw text (JavaScript
`request.json()` would lose the int/float lexical distinction protocol-v1
requires). Policy from env bindings with positive-int validation; malformed
policy fails closed.

**`_handle_rpc` security ordering** (verified sequence): customer identity
validated → **a configured-but-malformed master secret refuses rather than
falling through to shared-secret mode** → shared-secret mode requires the
explicit `NIXON_REMOTE_ALLOW_SHARED` compatibility opt-in → master mode
derives per-customer credentials → **the two TOTP seeds are compared and a
matching pair refuses the service** ("authenticators are not independent")
→ HMAC verified before any state operation → revocation checked → approval
mode resolved (`enrolled`/`required`/`off`) → TOTP throttling and pair
verification (required when approval is not in use, or additionally with
`NIXON_REMOTE_TOTP_WITH_APPROVAL`) → approval path: the stored request copy
**strips the short-lived TOTP codes**, keeping only their HMAC fingerprint
so approval execution enforces the same pair replay limit; nonce and usage
budget are consumed at execution time inside the approval handler, not at
submission → push tickles sent best-effort (failure never affects execution)
→ direct path: `check_and_store` consumes nonce/quota atomically → function
dispatched from `_FUNCTIONS` against `remote_impl`.

### `obfuscator/core/pipeline.py` — middle regions (deep trace supplement)

- `_make_farm` — GitHub is the only implemented farm; unknown platform raises
  rather than silently falling back. Documented incident: Nuitka was removed
  (operator decision 2026-11-17) and `GitHubBuildFarm.__init__` takes
  `(token, use_tor, tor_proxy)` ONLY — passing the Nuitka farm's `is_public=`
  raised TypeError and **the farm trigger silently degraded on every build**
  until caught by the live ABSOLUTE run (2026-11-18). `is_public` is a
  Nuitka-farm concept; the native farm repo is always private.
- `_LOADER_TX_FIELDS`/`_LOADER_TX_BOOLEAN` — the loader-side opt-in transform
  wiring: `data`/`function-intent`/`speculation`/`remote` AST passes run
  BEFORE packing; `struct` stays native-only (it generates config for the
  LLVM/IR flow — there is no AST pass to run). Failure of an opt-in pass
  fails the build (fail closed). `string-key-env` lives here rather than as a
  standalone build flag to respect the CLI consolidation rule.
- `_payload_uses_remote_marker` — AST-verified marker detection: requires
  BOTH the explicit `from obfuscator.remote_exec import remote` import AND an
  actual `@remote` decorator use; either alone is insufficient.
- `_prepare_remote_split_source` — the split pre-pass runs before native
  compilation, AST mutation, farm upload and loader embedding, because every
  one of those paths reads the payload source: a late split would still
  compile the confidential implementation into the shipped blob. Fail-closed
  design verified: refuses a fully-local artefact as a silent no-op split;
  requires `remote-bundle=PATH` explicitly (without the operator bundle the
  implementation would be lost — or worse, shipped); the client stub is
  written to a mode-0600 tempfile.

### `obfuscator/core/utils.py` — farm infrastructure internals (deep trace supplement)

- `render_farm_driver`/`render_farm_yaml` — inspection renderers existing
  because `create_workflow` builds the driver as an f-string inside a method:
  the f-string context had already produced two syntax bugs where literal
  braces were read as format specifiers, so the renderers exist for tests to
  compile the output and assert attestation fields BEFORE a real farm run.
- `FARM_DRIVER_MODULES = ("c_transform", "native_harden", "authenticode")` —
  the runner only receives files uploaded to the farm repo, so every import
  must be listed. `FARM_DRIVER_DATA` carries non-import files the driver
  references by path — a missing file degrades the artefact silently instead
  of raising ImportError. Notable entries: `requirements-farm.lock` (the
  generated workflow installs with `--require-hashes` — part of the
  supply-chain control, not a convenience copy); exact-byte attestation
  protection (without the checkout-control file a Windows runner converts
  payload.py to CRLF, honestly attests different bytes from the controller
  upload, and the build must fail); `native/pe_load_config.c` — measured:
  288-byte load config, GuardFlags 0x100 — is what turns the Windows CFG flag
  into a mechanism; without it the object keeps the bit and loses the
  enforcement, and the attestation reports `inert: ['cfg']`.

### `obfuscator/core/sources.py` — LOADER_BODY bootstrap internals (deep trace supplement)

The emitted loader's `{FUNC_BOOT}` sequence, verified from the template body:

1. `{FUNC_SELF}()` — loader self-integrity check FIRST, before anything else
   runs: a tampered loader must not divert the state machine and exit 0.
   Exits 137 on mismatch. Runs at module level, not inside the entrypoint
   guard, so disabling `__main__` handling cannot dodge it.
2. GC shield engage → nanomite check → one-shot cleanup registration when
   armed: wipes and unlinks the artefact origin (argv[0]/NX_ORIGIN) at exit,
   but **`__file__` is deliberately NOT a target** — in a packed artefact it
   is the temp file the outer loader extracted and deletes anyway; wiping it
   made the loader's own re-entry fail its self-check (ENOENT) and kill clean
   runs. Wipe is conditional on the build-id token being present in the file
   bytes (a file not containing it is not ours to destroy), size-capped at
   128 MB, O_NOFOLLOW against symlink races, over symlinks and non-files
   skipped.
3. `{FUNC_MASK}()` → `{FUNC_ANTMAN}()` → attrition-warfare methods (log
   explosion, rdtsc flood) → the state-machine dispatch loop documented in
   ARCHITECTURE §5.0.
4. `{FUNC_STAGE0}` — payload reassembly: joins `VAR_TOTAL_PARTS` fragments
   from globals by prefix, any missing part is fatal; base64 decode then
   XOR with the two-part stage key.
5. `{FUNC_FETCH_CRITICAL}` — the optional network keying path: the session
   key is ChaCha20-encrypted AND lattice-wrapped (an N=509, Q=2048
   NTRU-style polynomial convolution over the public key with ternary random
   blinding), POSTed over a pinned TLS context; the response decrypts to
   `_RUNTIME_KEY`. Any failure returns False — network keying is additive,
   never the only path.

Template-body catalog note: the ~80 protection-component templates
(`GORDIAN_KNOT_SOURCE`, `METAMORPHIC_SOURCE`, …) are generated-code
components catalogued by name and role in the main entry. Their internal
mechanisms are not individually expanded here — each is a small embedded
program and the catalogue records what is verifiable about their inclusion;
the security-critical ones that the loader depends on structurally (cipher,
VM bootstrap, hardening, loader head/body) ARE traced in this reference and
SECURITY_FEATURES §3.3–3.4.
