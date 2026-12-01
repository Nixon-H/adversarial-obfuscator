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
