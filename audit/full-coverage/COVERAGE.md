# Full-codebase audit coverage tracker — started 2026-11-28

Scope: every project source file in C, Rust, Python. Exclusions (generated/
vendored/data, not project code): native/payload.h (generated blob arrays),
scripts/transfer/corpus/ (vendored third-party), re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds
(fixed-hash evidence), runtime/target/ (build artifacts), __pycache__, archive
generated obfuscation samples, build/ + build.loop/ (output dirs).

Rules: subagents read every line (no lint-only passes), fix confirmed bugs in
their disjoint shard, write regression tests in tests/test_audit_<shard>.py,
do not commit (orchestrator commits after verification).

| shard | scope | lines | status | findings |
|---|---|---|---|---|
| A1 | obfuscator/core/pipeline.py | 9178 | DONE committed | 11 fixed: http-status-as-success, kill-ladder ordering, unsafe mprotect, wipe-copies-not-live, KeyboardInterrupt swallow, self-check token bypass, non-constant-time HMAC, template re-substitution, hwid fail-open, geofence wiring, mutation fail-open |
| A2 | obfuscator/core/sources.py | 7721 | DONE committed | 9 fixed: exception-flow capture, crypto downgrade, OP_HASH stale operand, Shamir NameError, non-ASCII MIME, fragmented string corruption, ORAM OOB, hwid binding broken paths |
| A3 | obfuscator/core/transforms.py + utils.py | 5952 | DONE committed | 25 fixed: dataclass fields dropped, fstring/fstring lookup, import ordering, builtin shadowing x4, namespace pollution x3, opaque-predicate shadow, reflective splitting, match-pattern rewrite, mutable defaults, zero-arg super, flattener collisions, Constant(list) AST, purity-proof holes, retry-after, parse_ts, pack naming, xz loader corruption+members |
| A4 | obfuscator/cloudflare_remote.py + remote_exec.py + webpush.py | ~4400 | DONE committed — WORKER REDEPLOY PENDING | 7 fixed: revocation bypass, WebAuthn origin unchecked, TOTP replay, push tickle broken since deploy, impl exception leak, inf timeout, tickle exceptions |
| A5 | obfuscator/: section_split, anti_rea, native_harden, driver_blocklist, vm_dispatch | ~4900 | DONE committed | 12 fixed: eager and/or, iadd aliasing, unbound-local None, range shadow, posonly sigs, zstd dispatch missing, plaintext discard, unwiped buffer, PE32 GuardFlags, Mach-O types, VS_FIXEDFILEINFO, AWS canary length |
| A6 | obfuscator 13 core crypto/licensing files (~8.6k) | 8600 | DONE committed — bonus files carried to shard A7 | 17 fixed: prompt-injection strings, RHS multi-eval, affine corruption, u64 wrap, MBA nondeterminism, constants, truncation, prologue SyntaxError x2, receiver proof, nyser surrogates, NaN verdict, short writes, inverse-map swallow |
| C1 | native/*.c *.h (excl payload.h) + encrypt/ | ~3600 | DONE committed | 5 fixed: sa_flags uninit, rlim fail-open, SSE dispatch divergence, key not wiped, platform.h self-containment |
| R1 | runtime/src/*.rs (Rust crate) | 6875 | DONE committed | 15 fixed: broken AES key schedule/shift_rows, keystream-reuse XOR, CTR nonce reuse, dead-store scrub elimination, unsafe fn soundness, JIT machine-code corruption x2, ledger layout mismatch, zero-layout UB, CPUID constants, rdrand #UD, perf syscall, Arc cycle leak, transient erasure |
| R2 | archive/relay_net/*.rs + relay/ | ~4000 | QUEUED | - |
| D1 | irgen/ + llvmgen/ + vm/ | ~15900 | QUEUED | - |
| D2 | pydeobsbench/ + re-bench/tools/ | ~11900 | QUEUED | - |
| D3 | audit/ + examples/ + config | ~900 | QUEUED | - |
| B1 | scripts/phases/ | 8744 | QUEUED | - |
| B2 | scripts/transfer/ (excl corpus) | ~6463 | QUEUED | - |
| B3 | scripts/distributed + benchmark + evaluation | ~10700 | QUEUED | - |
| B4 | scripts/proofs + artifacts + lint + reachability | ~7800 | QUEUED | - |
| B5 | scripts/metrics + validation + ci + remaining subdirs | ~8000 | QUEUED | - |
| B6 | scripts/*.py root files incl build.py | ~45000? | QUEUED | - |


## scripts/ partition (B1–B8, ~90k lines, corpus vendored code excluded)

- B1: top-level scripts/*.py (12,217) + payload/ + environment/ + dispersal/ + whitebox/ + poly/ (~13k)
- B2: phases/ + artifacts/ + fragment/ + synthesis/ (~12.1k) — build-phase machinery
- B3: transfer/ (ex-corpus) + distributed/ + rop/ + kernel_assist/ + gpu/ (~12.5k) — native/transfer/distributed
- B4: benchmark/ + evaluation/ + adversarial_bench/ + benchmark_integrity/ + reproducibility/ + longitudinal_tracking/ + io_research/ (~9.4k) — benchmark tooling
- B5: proofs/ + proof_soundness/ + proof_coverage/ + zk_state/ + fhe_vm/ + invariant_engine/ + verification_bundle/ + verification_diversity/ + verifier/ + certificates/ (~10.2k) — proof/verification machinery
- B6: metrics/ + validation/ + ci/ + lint/ + reachability/ + redteam/ + attack_replay/ + attack_corpus/ + attack_surface/ + exposure/ + leakage/ + manipulation_detector/ + threat_coverage/ (~12.8k) — analysis/redteam/CI
- B7: self_audit/ + independent_audit/ + audit_drift/ + claim_auditor/ + security_regression/ + security_debt/ + trust_boundary/ + runtime_truth/ + false_confidence/ + silent_fallback/ + assumptions/ + reality/ + confidence/ + coverage/ + evidence/ + evidence_completeness/ (~6.5k) — evidence-confidence cluster
- B8: knowledge_graph/ + knowledge_base/ + data_obfuscation/ + diversity/ + evolution/ + optimizer/ + binding/ + conflicts/ + classification/ + feature_effectiveness/ + feature_retirement/ + protection_roi/ + dependency_graph/ + release_confidence/ + preservation/ + runtime/ + self_critique/ + fuzz/ + watermark/ + provenance/ (~13.4k) — knowledge/feature-optimization cluster


## Follow-up shard (queued after B8)

- B9: B3 leftover confirmed-but-unfixed findings — transfer/vm_attack.py parser mismatch with current VM emissions (4 pre-existing test failures), transfer/extended.py wait4 deadlock, distributed/fragment_migration.py obsolete _dst_migrate path, distributed/dist_attestation.py worker lifetime race, distributed/vm_cluster.py off-by-one PC + incorrect multiprocess partitioning, rop/rop_compiler.py missing multiplication gadget + linear-control-flow semantics, gpu/hybrid_protection.py queue join-before-drain deadlock + mutating verify. Details in /home/nixon/absmax-tmp/shard-b3-findings-notes.md


## Gap shard + deliberate exclusions (final accounting)

- G1: encrypt/*.py (Python crypto package — C1 covered encrypt's C side only) + native/test_core_abi.py + native/test_payload_header.py (~1.5k)
- EXCLUDED as non-project material: docs/research/ (archived experiment inputs/outputs), archive/ python (third-party samples + generated obfuscated sweep outputs), .originals/ (backup copies of audited files), build/ + adversarial_output/ (generated artifacts), ci-artifacts/ (probe fixtures), re-bench copied workspaces (results data — tools/ audited in D2)
- tests/ (557 files): NOT line-by-line audited as a scope decision — test-encoded wrong contracts were found and fixed where the audit touched them (test_native_lowering boolop semantics, test_security_gates fabrication contract). Full test-tree audit would double the campaign; flagged to operator as a decision point.


## CAMPAIGN COMPLETE (2026-11-28)

All shards landed on master. Final tally: **292 confirmed bugs fixed**, each with regression tests.

| Shard | Scope | Bugs |
|---|---|---:|
| A1 | core/pipeline.py | 11 |
| C1 | native C + encrypt C side | 5 |
| A2 | core/sources.py | 9 |
| R1 | Rust runtime crate | 15 |
| A3 | transforms + utils | 25 |
| A4 | remote-exec/cloudflare/webpush | 7 |
| A5 | loader-security modules | 12 |
| A6 | crypto/licensing/dataflow misc | 17 |
| D2 | re-bench/tools + pydeobsbench | 16 |
| D1 | irgen + llvmgen + vm | 26 |
| A7 | remaining obfuscator modules | 14 |
| — | hwid-lock crypto (parent-fixed, shard-blocked) | 1 |
| D3 | audit/ + examples/ + root misc | 12 |
| R2 | relay + archive/relay_net Rust | 6 |
| B1 | scripts top-level | 5 |
| B2 | build phases | 9 |
| B3 | transfer/distributed/gpu/kernel | 10 |
| B4 | benchmark tooling | 25 |
| B5 | proof/verification machinery | 17 |
| B6 | redteam/CI/analysis | 14 |
| B7 | evidence-confidence meta-layer | 8 |
| B8 | knowledge/feature-optimization | 14 |
| B9 | B3 leftover cleanup | 7 |
| G1 | encrypt crypto package + native tests | 7 |

Every fix independently verified by the parent before committing:
compile checks, regression suites, neighboring suites, diffstat-vs-report
consistency, lint cleanliness. Tests renamed to content-descriptive files.
Legacy tests encoding wrong contracts inverted where found (boolop phi i1,
security-gate fabrication, impossible disperse spacing).

Documented architectural limitations (not bugs, need redesign):
- semantic_watermark CFG-parity channel design-incoherent — X4 in progress
- vm_cluster partitioned multiprocess — PERMANENT WON'T-FIX, see below
- rop disperse re-spacing impossible — RESOLVED: X3 jmp-thunk indirection
- audit_drift vacuous in production by admitted design — RESOLVED: X5 baseline
- legacy keyed-stub encryption scheme is legacy-grade — RESOLVED: X2 AEAD migration
- JIT register randomization conservatively disabled — RESOLVED: X1 correct
  implementation; artifact-integration gap remains (see X1 status below)


## Strengthening phase (2026-11-28) — architectural limitations triage

Operator decision: fix the limitations that genuinely strengthen artifacts.

STATUS:
- X1: JIT register randomization — DONE on master (0d4aaef). Exact x86-64
  decoder ported from irgen/microjit.py's verified tables into runtime/src/
  jit.rs; ret-closed straight-line prefix rewriting; RSP/RBP never touched;
  execution-verified (blobs run pre/post rewrite across seeds, LCG fuzz).
  236/236 lib tests; randomization unconditional in polymorphic_jit_compile.
  REMAINING GAP (X6 candidate, operator decision pending): the primitive is
  correct but no artifact-production path invokes it — RESOLVED by X6 via
  the build-time path (the Rust JIT remains the primitive for the future
  load-bearing native-runtime path, per docs/RUNTIME_DECISION.md).
- X6: JIT artifact integration — DONE on master. Build-time polymorphic
  .text rewriting wired into encrypt before AEAD sealing, DEFAULT ON with
  --no-microjit escape hatch. Two soundness bugs root-caused in the engine
  (0F-map opcode corruption — static-binary segfault class; false decode
  resumption fabricating instruction boundaries). Execution-verified:
  encrypted+transformed artifacts byte-identical output across seeds and
  binaries incl. stripped/static; per-build diversity proven. Theater
  removed: build.py seed-JSON phase honest, write-only metadata deleted.
- X2: legacy keyed-stub → AEAD migration — DONE on master (fbba3e8).
  ChaCha20-Poly1305 authenticate-before-decrypt in the compiled stub; legacy
  generators removed (fail-closed shims); atomic 0600 key sidecars; key
  material wiped before payload entry. Production path — real strength now.
  Existing artifacts remain legacy-grade until rebuilt.
- X3: ROP dispersion via indirection table — DONE on master (125968b).
  Real jmp-thunk displacement: control-flow entries through a shuffled table
  of real jmp rel32 encodings; immediates inline; exact roundtrip.
  ChainExecutor-proven preservation; zero gadget-address bytes at any offset.
  ON BY DEFAULT in the --rop path; indirection=false escape hatch.
- X4: semantic watermark CFG channel redesign — DONE on master. Branching-
  skeleton chain channel (diamond/nested-diamond cells, topology-read order,
  HMAC-keyed checksum gating) replaces the incoherent parity channel.
  Survives the project's real semantics-preserving transforms (proven by
  extraction after optimize/rename/reorder/permute/MBA + fuzz pipelines);
  honestly absent on non-watermarked input. Fatal to it: CFG flattening,
  cross-function fragmentation through the chain — documented.
- X5: audit_drift — DONE on master (6bcf688). Real hash-baseline comparison
  replaces the vacuous per-file-report existence check: --record writes
  build/audit_baseline.json; drift/never-audited/deleted statuses; no
  baseline = detection honestly impossible (score 0.0), never fabricated.
  Baseline recorded mid-phase; re-record after the X-series lands.

PERMANENT WON'T-FIX (documented with reasoning):
- partitioned vm_cluster multiprocess: correct execution needs cross-host
  dependency analysis (a redesign) for a fringe feature. Honest
  NotImplementedError is the correct state — cost high, strength gain zero.
