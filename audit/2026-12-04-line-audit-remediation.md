# Line-audit remediation — status and continuation plan (2026-12-04)

## Source corpus

A line-by-line audit of the non-generated source tree (1,344 files / 321,226
lines) was performed in the Darwin cloud session and lives in
`/Users/devin/repos/adversarial-line-audit/` on that machine (`findings.md`,
`PROGRESS.md`, `coverage-ledger.csv`, `methodology.md`). A base64 archive copy
is extracted locally at `~/absmax-scratch/adversarial-line-audit/`. The corpus
contains ~1,485 numbered findings (LA-001…LA-1615, numbering has gaps):
26 critical, 117 high, ~84 medium/low with severity tags; the remainder are
test-epistemics findings.

IMPORTANT: the audit ran against the cloud snapshot, not necessarily current
HEAD. **Every finding must be verified against current HEAD before fixing** —
line numbers rot, and some defects may already be repaired. Verify first,
reproduce second, root-fix third, regression-pin fourth. Never trust the
finding text alone.

## CONTINUATION LEDGER (updated 2026-12-04, second window) — HEAD `e1a17993`

Running total: **34 findings fixed** of ~1,485. All work on master, pushed.

| Finding | Severity | Area | Root fix |
|---|---|---|---|
| LA-135 | crit | entropy branches crash | `global` declaration in instrumented functions |
| LA-064 | crit | simd_vm jumps never transfer control | fail-closed jump transfer in all 3 dispatch loops; OOB target halts |
| LA-065 | crit | unknown opcodes clamped to NOP + unbounded decode | fail-closed halt on unknown opcode; bounded decode with explicit length |
| LA-066 | high | simd_vm arithmetic assertions vacuous | strengthened harness assertions |
| LA-073 | crit | exec guard drops itself immediately | `mem::forget` liveness (established jit.rs precedent) |
| LA-110 | crit | generated C VM reads big-endian vs little-endian writer | endianness-matched reader; cross-layer pin |
| LA-111 | crit | C division/modulo semantics diverge from Python | Python-exact floor division/modulo incl. INT64_MIN edge |
| LA-112 | crit | unbounded output copy in generated C VM | capacity-bounded `vm_execute` API |
| LA-109 | high | VM container concatenation unframed | length-framed containers + fail-closed split |
| LA-113 | high | LEA opcode discards operands | documented effective-address semantics implemented |
| LA-037 | crit | ROP compiler records zeros for everything | constant-folding, provenance tracking, RopSemanticsError rejection |
| LA-038 | high | pop-gadget fallback wrong register | exact-register enforcement |
| LA-039 | crit | pivot executes cookie as code (`jmp rsp` into chain data) | correct `ret` kickoff; cookie in r15; byte-exact verified |
| LA-040 | high | non-ELF input silently replaced by /bin/ls; double-counted base | ELF validation, no substitution, correct vaddrs |
| LA-041 | high | fake `db` instructions desync gadgets | capstone 5.0.7 decoding + strict fail-closed fallback |
| LA-108 | crit | VM mutation output discarded — unmutated bytecode encrypted | mutation applied first; interpreter built from own permutation |
| LA-079 | crit | HPC delta measured across fresh zeroed counters | one open, two reads, panic-safe fd guard |
| LA-082 | crit | transient hook scrubs executable text | registration-gated erasure; exit-time registry wipe |
| LA-083 | med | async eraser handle discarded | handle stored |
| LA-094 | crit | hollow enclave executes nothing | fail-closed, no pretend execution |
| LA-092 | crit | attestation responses unkeyed/forgable | domain-separated keyed attestation; Python twin unaffected (independent protocol) |
| LA-093 | high | attestation engine drop-defect | engine liveness mem::forget |
| LA-098 | crit | double-decryption garbage executed | decrypt-once-then-transform; 57/57 jit tests |
| LA-099 | crit | specialize_template validates then ignores template | fail-closed Err; superseded forgery-aid compute_integrity_tag removed |
| LA-185 | crit | prompt constants before `from __future__` (invalid Python) | future-import-aware insertion index |
| LA-191 | crit | eager dict comparison raises | already fixed in-tree (lazy elif); pinned structurally |
| LA-179 | crit | scope-insensitive homoglyph renaming | binding-aware transformer, conservative shadowing; 9 adversarial cases |
| LA-186 | crit | non-escape proof misses aliasing | allowlist use-verification (sound), aliasing/dict-values/bound-methods escape |
| LA-200 | crit | plaintext buffers never wiped | tagged bytearray wiped in both decryption paths |
| LA-151 | crit | attestation decorative (default off) | required by default; `--allow-unsigned` visible opt-out |
| LA-152 | high | manifest filename path traversal | basename normalization + confinement |
| LA-153 | med | expected_commit unenforced in direct download | manifest source_commit binding enforced |

Regression pins live in `tests/test_linefix_*` (12 files). Lessons banked
in-tree: FFI signature changes must sweep Rust extern blocks (LA-065 killed
the test binary until the declaration was updated — the blast-radius class
that matters most in this codebase); preflight pipes mask exit status (never
pipe preflight); test files must use `test_linefix_*` prefix.

Ledger addendum (third window, HEAD `47a972ac`):

| LA-172 | crit | split-bootstrap shares co-located — threshold claim cosmetic | honest security-posture disclosure correcting the overclaim in module docstring + TRANSFORMS.md + DEFAULTS.md; white-box externalization documented as the real fix direction (deployment decision, not silently imposed) |
| LA-200 | crit | plaintext tagged buffers never wiped | wipe in both moving/streaming decryption paths |
| LA-205 | crit | farm artifact signing never covered the compiled binaries | workflow signs the payload itself via artifact_sign (Ed25519-preferred), sidecar ships in upload; end-to-end sign/verify/tamper pins |
| LA-155 | high | `ci repositories` calls nonexistent method — always AttributeError | corrected to `list_repositories` |
| LA-156 | high | wizard tokens stored where auth never reads | auth reads config.json + cibuild.json, CI-specific precedence |

Running total: **39 findings fixed** of ~1,485. arm64 validation battery
green on the Mac workstation (venv operational at /Users/devin/absmax-wt).

Ledger addendum 2 (fourth window, HEAD pending): **ALL 26 CRITICALS FIXED**.

| LA-086 | crit | deterministic CTR nonces — keystream reuse | random in-band nonces via crate CSPRNG; deterministic make_nonce deleted |
| LA-087 | crit | no authentication before JIT execution | authenticated container: magic + constant-time SHA-256 digest verified BEFORE any plaintext release or compilation; tamper fail-closed proven |
| LA-095 | crit | TEE attestation vacuous (ephemeral engine, zero regions) | global engine registry (OnceLock); attest requires registered coverage, binds current memory measurement into the keyed HMAC; vacuous responses fail closed. 4 new Rust regression tests |
| LA-154 | high(arch) | GitLab lane zero provenance | in-CI artifact_sign signing (Ed25519-preferred), sidecar in-artifact, retrieval verifies fail-closed for non-GitHub providers |
| LA-027 | high | constant folding truncated comparison operands to i1 | operand width from inst.ty |
| LA-028 | high | folding used Python floor division | truncating machine division/remainder |
| LA-034 | high | timing hard-exit didn't exit | llvm.trap termination after corruption; end-to-end llvm-as/llc/clang/run harness proves the trap fires (SIGILL) |
| LA-021 | high | jit_pipeline dropped target functions with no callable replacement | fail-closed NotImplementedError — never emit silently-broken modules |
| LA-023 | high | micro-JIT register swap maps unvalidated | composed-bijection validation (explicit + implicit identity): non-injective/colliding/out-of-range/non-integer maps fail closed |
| LA-042 | high | variants left no binding under the original callable name | module-level alias emitted post-scramble binding the original name to the renamed implementation; end-to-end exec pins |
| LA-025 | high | inverse bytecode remapping keyed operand widths by input bytes — width-crossing permutations desynchronized | explicit reverse parameter; widths always keyed by the true logical opcode, mirroring vm/ephemeral_isa.py; pre-fix desync regression-proven |
| LA-026 | med | handler permutation emitted PC advance before computes/stores despite claiming semantic preservation | advance now emitted dead last; within-group shuffle diversity preserved |
| LA-029 | med | basic-block merging left stale phi incoming labels — malformed SSA downstream | successor phi labels rewritten to the merged block; merges decline conservatively when the absorbed block contains phis |
| LA-024 | low | micro-JIT filler alignment keyed on section-relative offset, ignoring the virtual-address base | alignment test now uses text_addr + offset; unaligned-base filler misclassification regression-pinned |
| LA-030 | med | ORAM annotation corrupted multiline string values (inserted INTO string content); detection scanned strings/prose textually | annotation correct by construction via AST-invariance reparsing (unsafe annotations reverted); detection tokenizes real COMMENT tokens, validates identifiers |
| LA-031 | med | SSA variants deterministic from public function name alone; phi positions decorative | build-secret seed mixed into RNG (param/env/entropy); leading phi runs actually permuted SSA-exactly; honest positions |
| LA-032 | high | TEE entry stubs never serialized argv, decoded first result byte | fail-closed: void* argv[] carries no element sizes — correct serialization impossible within the interface |
| LA-033 | high | TEE partition left host cross-boundary calls dangling | fail-closed when cross-boundary calls exist; clean partitions preserved |
| LA-035 | med | port-entangle skipped valid LLVM names (dots/quotes/dollar) | full LLVM identifier syntax in function matching |
| LA-036 | med | body scanning counted braces inside strings/comments | string- and comment-aware span scanning |
| LA-043 | med | variant CLI generate/select workflow incompatible | generate writes the {fn: [sources]} pool JSON select consumes; end-to-end round-trip pinned |
| pre-existing | — | orphaned compute_integrity_tag test broke cargo test compilation since LA-099 | removed (function was deleted as superseded forgery-aid) |

**Crypto-integrity cluster design note (LA-086/087)**: the decrypt APIs were
vestigial end-to-end (zero production consumers) but are the execution-path
scaffolding — fixed in place to the correct contract: wire format
[16B random nonce || AES-256-CTR(key, magic || plaintext || sha256)] mirroring
crypto_cfg's established construction. When the encryption-side tooling is
built, the contract is already correct.

HIGH-SEVERITY QUEUE (next, in order of blast radius): LA-044/045 (watermark),
(inverse opcode remapping broken), LA-029 (block merging stale phis),
LA-050+ (LLVM lowering string phis).

Remaining criticals: LA-086/087/095 (crypto-integrity cluster — design-level;
analysis notes in first-window section), LA-154 (gitlab provenance parity —
architectural), then the 117 highs. LESSON banked the hard way this window:
preflight chained with `echo` masks rc — gate commits on the rc directly with
an if statement, never `cmd; echo rc=$?; &&`-chains.


## Fixed this session (verified against HEAD, reproduced, root-fixed, pinned)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-016 destructuring binds whole aggregate | earlier today | positional `gep`+load extraction per element; nested destructuring recurses; starred names bind positionally (documented IR ceiling — no slice/remainder op) |
| LA-018 inversion hardcodes i32 | `c8a986fc` | width taken from operand type (i1/i8/i16/i32/i64), mirroring `not` |
| LA-019 async silently dropped | `c8a986fc` | strict rejects (honors failure-over-wrong-IR contract); lenient binds names opaquely like classes/closures |
| LA-013 kwargs silently dropped | `8363983c`~1 | exact keywords slot-map onto callee's positional params when signature known (correct reordering); unknown-signature exact kwargs strict-reject; `**` spread stays the documented forwarding ceiling |
| LA-014 for-else silently omitted | `8363983c` | else body compiles on the exhaustion edge only; break skips it correctly (while-else was already correct) |
| LA-017 chained comparisons eager | `8da683c6` | short-circuit wiring mirroring `_compile_boolop`: each comparator compiles lazily in its own branch-guarded block, outcomes merge by phi |
| LA-007 IR parser corrupts round-trip | `7bc5364e` | call operands parsed and attached; phi `[val, label X]` pairs correctly regexed and attached; load type comma stripped |

Regression pins: `tests/test_linefix_irgen_regressions.py` (11 tests).
Blast radius: 24,646-test sweep green; full irgen suite 59/59 green.

## Architectural contract established this session — read before continuing

The IR compiler's documented philosophy, pinned by pre-existing tests:
**strict mode = names must resolve + failure preferable to wrong IR;
lenient mode = best-effort with the documented ceiling** (opaque binding for
unrepresentable features — classes, closure values, async, `**` forwarding).
Fixes must honor BOTH the audit's correctness demand AND prior pinned
contracts — two existing tests conflicted with naive fixes and were
reconciled, not deleted:

1. `test_starred_unpacking_binds_starred_name` — pins name-binding only;
   positional approximation satisfies it (value-exactness for positionals is
   the LA-016 fix; the starred element itself is the ceiling).
2. `test_emitted_transparent_wrapper_shape_compiles_strict` — the mutation
   pipeline's `*args/**kwargs` forwarding wrapper must keep compiling;
   exact keywords strict-reject, spread stays ceiling.
3. `test_chained_comparison_uses_the_previous_comparator` — its core
   invariant (second comparison compares the previous comparator, not the
   boolean) survives; the AND-shape assertion was updated to the stronger
   short-circuit shape because the fix supersedes it.

## Critical findings — UNFIXED, highest priority for continuation

LA-037 ROP compilation breaks function semantics
LA-039 generated stack pivot executes the cookie as code
LA-064 SIMD VM jump handler never changes the program counter
LA-073 `enable_exec_guard` drops and unmaps the guard immediately
LA-079 HPC measurement opens a new zeroed counter after the measured work
LA-082 transient-execution hook erases executable code as transient data
LA-086 deterministic CTR nonces → keystream reuse (history/proof/HPC decryption)
LA-087 decrypted blocks unauthenticated before JIT execution
LA-092 software-attestation responses unkeyed/forgeable
LA-094 `execute_in_enclave` does not execute the payload
LA-095 TEE attestation vacuous + forgeable software response
LA-098 microjit decrypts twice, executes transformed ciphertext
LA-099 JIT template specialization ignores encrypted template content
LA-108 mutating VM pipeline discards mutation output — no-op interpreter
LA-109 VM pipeline concatenates encrypted containers without lengths/offsets
LA-110 generated C VM reads jump targets in opposite endianness
LA-112 generated C VM unbounded output copy (`input_len` bytes)
LA-135 entropy branches crash every instrumented function (UnboundLocalError)
LA-151 downloaded native artifacts cached as verified without provenance
LA-172 split-bootstrap embeds every Shamir share in the same artifact
LA-179 adaptive homoglyph renaming scope-insensitive
LA-185 prompt constants before `from __future__` → invalid Python
LA-186 non-escaping local instance proof misses ordinary aliases
LA-191 VM-B comparison handler eagerly evaluates every operator
LA-200 moving/streaming section decryption leaves plaintext copies in memory
LA-205 farm artifact signing does not protect downloaded artifacts

Plus 117 highs: LA-021/023/025/027/028 (JIT/microjit correctness),
LA-032/033/034 (TEE/timing), LA-038+ (ROP fallbacks), and many more.

## Recommended continuation order

1. **Cheap crash/corruption criticals first**: LA-135 (UnboundLocalError),
   LA-064 (VM pc), LA-073 (exec guard), LA-110 (endianness), LA-112 (unbounded
   copy) — mechanical, high-value.
2. **Crypto integrity cluster**: LA-086/087/092/095 — nonce reuse and
   unauthenticated execution are genuine security holes; design carefully,
   these touch protection architecture.
3. **JIT/microjit correctness cluster**: LA-021/023/025/027/028/098/099/108/109.
4. **Architectural**: LA-172 (Shamir shares co-embedded — defeats the scheme's
   purpose), LA-094/095 (TEE vacuity) — need design decisions, possibly
   documented-ceiling resolutions instead of full implementation.
5. Test-epistemics findings (the majority of the corpus) — sweep after the
   implementation defects.

## Methodology reminders

- Never batch-fix without per-finding reproduction evidence.
- Keep pins in `tests/test_linefix_irgen_regressions.py` or component-
  appropriate files; obey the structural naming convention (no `audit` in
  structural names — prose/documents are fine).
- Run preflight pipefail-aware before pushing (`set -o pipefail`).
- The test-suite update rule: when a fix supersedes a prior pinned shape,
  UPDATE the pin to the stronger correct invariant; never delete coverage.

## In-progress analysis banked for continuation — LA-064 (verified at HEAD)

`native/simd_vm.c` — `handler_jmp` writes the jump target into `regs[14]` but
returns the linear instruction length (5); both dispatch loops
(`simd_dispatch_scalar` and the SSE inner/outer loops) only ever do
`pc += advance`, so every jump is a no-op fall-through. VERIFIED against
current HEAD 2026-12-04.

Root-fix design (security-tightening, never loosening — operator constraint):
- After `advance = handler(...)` in ALL THREE loop sites (scalar loop, SSE
  batch inner loop, SSE tail loop), when the opcode is the jmp handler index:
  the target in `regs[14]` must BECOME pc, validated first:
  `if (regs[14] >= num_opcodes) { vm->halted = 1; break; }` — fail-closed,
  out-of-bounds targets halt rather than execute or wrap. This TIGHTENS the
  current posture (today a corrupt target silently falls through).
- Do NOT clamp or modulo the target — that would be silent semantic corruption.
- The jmp opcode index is 9 in the handlers table; check whether a named
  constant exists before hardcoding, prefer the constant.
- The `vm->regs[14] < num_opcodes` loop-condition already hints the design
  intended regs[14] as control-flow state.
- Regression test: hand-assemble a bytecode blob with a forward jump over a
  halt/store, run both scalar and SSE dispatch, assert the jumped-to region
  executes and the skipped region does not; plus a negative test asserting
  an out-of-bounds target halts. Check how existing native C tests are wired
  (search tests/ for simd_vm) before writing the harness.
- LA-065 (unknown opcodes clamped to NOP instead of halting) is the sibling
  fix in the same file — same pass candidate, same fail-closed principle.

## Additional fixes (continuation 2)

| LA-064 | `13286b3d` | SIMD VM jumps transfer control fail-closed in all three dispatch loops; OOB targets halt |
| LA-065 | `6b404daa` | unknown opcodes halt instead of nop-clamping; decode capacity-bounded |
| LA-066 | `6b404daa` | arithmetic harness assertions now pin register values, not just return codes |
| LA-073 | `3d9b5c7e` | exec guard + transient manager live for process lifetime via mem::forget |

## HARD LESSON — FFI blast radius (pinned by painful experience)

The LA-065 C signature change (`simd_opcode_decode` gained a capacity
parameter) silently broke the Rust FFI declaration in `runtime/src/simd_vm.rs`
— the mismatched extern crashed the ENTIRE cargo test binary mid-run with no
failure summary (rc=101, death after the simd_vm tests).  Before changing ANY
C signature in `native/`, sweep ALL consumers: Rust extern blocks (runtime/src),
Python ctypes/cffi, and the generated-C toolchains.  The Rust crate links
`native/simd_vm.c` directly via build.rs.  Verification must include
`cargo test --lib` in runtime/ — 245/245 green after the alignment fix.

## ROP cluster + LA-108 completion record (continuation 2, HEAD bacc303b)

Fixed and pushed:
- **LA-037** (critical) — ROP compiler semantic model rebuilt fail-closed: binary/icmp results constant-fold
  correctly instead of recording zero; load/alloca results tracked as runtime provenance and any attempt to
  materialize them raises `RopSemanticsError`; br/jmp/divergent-phi/unknown opcodes reject honestly.
  Dead loads do not block compilation (precise boundary). Pins: `tests/test_linefix_rop_regressions.py`.
- **LA-038** (high) — `_emit_pop_imm` wrong-register fallback eliminated; missing exact pop gadget fails the compile.
- **LA-039** (critical) — stack pivot rewritten: `ret` kickoff (pops chain[0] into rip) replaces `jmp rsp`
  (which executed chain data as code); cookie preserved in r15 instead of pushed onto the executing stack.
  Stale pin in test_review_round3 reconciled.
- **LA-040** (high) — gadget scanning validates ELF by content not filename; silent substitution of /bin/ls or
  libc eliminated; gadget addresses are correct ELF vaddrs (the old code double-counted a hardcoded 0x400000 base).
- **LA-041** (high) — `db <byte>` pseudo-decode eliminated; capstone-accurate decoding when installed (it is,
  v5.0.7) with strict fail-closed hand-rolled fallback. /bin/true scan: 77 honest gadgets, zero db bytes.
- **LA-108** (critical) — mutating VM pipeline now encrypts the MUTATED bytecode (previously discarded) and
  generates the interpreter from the mutation's opcode permutation via the ephemeral machinery (exact same
  dispatch-key wiring). Pins: `tests/test_linefix_vm_mutation_regressions.py` — level-difference sensitivity,
  dispatch-table identity, and not-the-unmutated-form.

Key analysis notes for the crypto cluster (LA-086/087/092/095) — NOT yet fixed:
- LA-086: `make_nonce` = SHA256(key)[..8] || ctx-le. Whether keystream reuse is exploitable depends on the
  build-time ENCRYPTION side reusing the same derivation — requires cross-language (Python build + Rust runtime)
  analysis before designing. Do not one-line-patch this: nonce derivation, key derivation, and fragment
  uniqueness interact. Design-level fix.
- LA-108 note: `generate_ephemeral_interpreter_source` documents that the C runtime cannot AES-decrypt —
  host must decrypt. Verify the host-side decrypt wiring exists before relying on end-to-end VM execution.

Verification: 79/79 vm+rop battery, 128/128 rop suites. Mac validation battery green at 57831ac1 (23/23 pins).

## Addendum 8 — LA-030 through LA-045 (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-030 | 3703dc9c | ORAM annotation verification-gated (AST-invariance): annotations no longer insert into multiline string literals; detection parses real comments via tokenize, rejecting string/prose false positives |
| LA-031 | e91527c2 | SSA variant generation seed-parameterized (name-only public reproducibility gone); phi positions are honest permutations of actual leading phi nodes rather than decorative indices |
| LA-032/LA-033 | 824060c6 | TEE enclave-stub generation and cross-boundary partition fail closed honestly — the argc/argv interface carries no element sizes so correct serialization is impossible within the design; clean no-cross-call partitioning still works |
| LA-035/LA-036 | a874146d | port-entanglement function pattern accepts dotted/quoted LLVM names; body scanning ignores braces inside strings and comments |
| LA-043 | (variant CLI) | generate writes the variant-pool JSON that select requires; end-to-end CLI round-trip works (both argparse layers) |
| LA-044 | 4c3fbd2a | watermark blocks integrate into control-flow topology by victim-edge interception (reachable from entry, semantically transparent taken-edge) with splice fallback for straight-line functions — no longer dead unreachable debris |
| LA-045 | 9da29f38 | load_ir parses br/jmp/ret terminators structurally, preserves every non-terminator instruction byte-exactly as raw-text passthrough (new _raw_text support in IrInstruction), keeps function signatures — the pre-fix NOP-filled parse corrupted input IR; gen emits metadata JSON, embed consumes it; ECC watermarks round-trip end-to-end |

Process notes: the LA-045 load_ir span replacement initially truncated the trailing main guard (caught by behavioral CLI verification before commit — the CLI went inert, exposing the deletion); round-trip exactness iterated to byte-exactness through brace-handling, signature, and param-sigil fidelity fixes.

## Addendum 9 — LA-046 through LA-049 + fixed-set reconciliation (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-046 | 50c60afe | `_coerce_build_seed` canonicalized: hex-looking strings of even length decode as hex (the serialization format generate_watermark emits), passphrases encode — generation/detection now interoperate on the same seed |
| LA-047 | 50c60afe | per-bit watermark taken-edge correctness: verified fixed by the LA-044 topology rewrite (`taken_idx = 2 if bit_val == 1 else 1`); regression-pinned end-to-end — embed/write/reload/detect recovers exact mixed-bit watermarks |
| LA-048 | fa53b9da | integrity injection declared `exit` as i32-returning — an ABI violation; now `declare void @exit(i32) noreturn` with matching call site, llvm-as verified |
| LA-049 | fa53b9da | integrity injection merged duplicate `@llvm.global_ctors` definitions when composed with other constructor-using instrumentation; now merges entries into one array and fails closed honestly on shadow-symbol collisions |

Fixed-set reconciliation: git-history scan shows the omitted history segment additionally fixed LA-037/038/039/040/041 (ROP compiler constant-folding, exact-register pop enforcement, ELF validation) plus scattered others — campaign total is ~70 findings, not the lower running estimate. `test_review_round3.py::test_watermark_block_is_not_its_own_successor` pinned the pre-LA-044 degenerate topology (both edges identical) and escaped the original LA-044 blast radius; reconciled to the corrected distinct-edge contract in fa53b9da.

Deferred with assessment: LA-050 (llvmgen/lower.py substitutes zero/null for string phi inputs) — correct lowering requires materializing string constants as globals with ptr-typed phis, an architectural lowering decision; single substitution site at `_phi_placeholder` consumer, string phis originate in irgen decoys. Candidate treatments next window: correct global-materialization lowering or fail-closed honest refusal.

## Addendum 10 — LA-050 through LA-061, llvmgen window (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-050 | 4d7cd1a5 | string phi inputs fail closed loudly instead of silently substituting zero/null — consistent with the module's documented string-operand policy; dead `_phi_placeholder` removed |
| LA-052 | d21fe974 | slots receiving pointer-typed stores are type-promoted consistently (alloca widened, loads read pointers) — the pre-fix lowering wrote 8-byte pointers into 4-byte i32 slots |
| LA-053 | d41e9d3 | branch parser accepts the ordinary `br label %target` spelling — the 3-token form fell through and the branch was silently dropped |
| LA-054 | (passes) | replay-poison pass now matches real multi-line switches (was a silent no-op); dead blocks branch to the switch default target (semantically transparent) and emit after their origin block — live output is llvm-as-valid |
| LA-055 | 385584ef | speculative-trap noise moved to the unexpected edge — llvm.expect returns its argument so the pre-fix branch sent the legitimate true path through the poison |
| LA-056 | 45e85e6d | crypto-CFG wrapping relocates phis into the wrapper (the real merge point, phi-first preserved) and rewrites incoming labels to the creal bodies — pre-fix output was invalid LLVM |
| LA-057 | c2d54122 | pass block splitting preserves implicit-entry instructions instead of dropping them |
| LA-058 | c2d54122 | verified fixed by the LA-054 rework — dead cases branch to default, never back into the switch |
| LA-059 | b4800d40 | FHE batch add/decrypt validate caller-declared length instead of discarding n and reading out of bounds; python wrapper validates contract before FFI |
| LA-061 | — | verified already-fixed on current HEAD: entry guard `if (!source_code || !out_size)` precedes every dereference |

Notable process items: LA-054's fix surfaced a latent structural defect (dead blocks reordering made one the entry block) that only appeared once the pass actually fired — fixed as part of the same root repair with llvm-as verification as the gate. LA-056 required two cooperating fixes (phi relocation + predecessor relabeling) — either alone was still invalid LLVM.

## Addendum 11 — LA-060/062/063 + verification sweep (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-060 | ee79804a | ORAM honestly disclosed as a position-shuffled array, NOT oblivious RAM — accesses still reveal which logical block is served; documentation corrected rather than the research-only feature removed or fake-hardened |
| LA-063 | be469042 | whitebox table salt derived deterministically from the key — same-key instances now interoperate as a keyed cipher must; cross-instance round-trip verified at the FFI level (the salt is no secret in the white-box threat model) |
| LA-062 | bbfc1a41 | native ABI harness covers FHE/ORAM exports (round-trips + LA-059 short-buffer contract); coverage immediately surfaced the missing destructor exports — FHE_del/ORAM_del added with key wiping; passes under ASan/UBSan zero-leak |
| LA-061 | — | verified already-fixed on current HEAD: entry guard precedes every out_size dereference |
| LA-070 | — | verified already-fixed on current HEAD: baseline writer and runtime reader both hash the whole binary file — the segment-vs-mapping mismatch the audit describes was corrected earlier; `executable_segment` survives only as test-covered utility |

Process note: LA-062 demonstrates why coverage work is in the critical path — the harness immediately caught a real memory leak class (no destructor exports) that pure analysis had not surfaced.

## Addendum 12 — runtime cluster: LA-069/071, ABI harness portability (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-069 | 851c2f2c | relay build script no longer injects a fresh random seed into the embedded manifest: nothing anywhere consumes the seed back out of RUNTIME_MANIFEST, so the transport existed purely to leak a high-entropy secret recoverable with strings(1). The manifest carries only a SHA-256 fingerprint placeholder; the build now refuses to embed any cleartext seed |
| LA-071 | 851c2f2c | /proc/self/maps parsing uses split_whitespace — splitn(5) glued the inode number onto the pathname, so own-image identification could never match and text-bound discovery silently failed on every normal binary |
| — | c20ccd38 | ABI harness pin portability: leak-free assertion enforced on Linux where LeakSanitizer reporting is reliable (macOS ASan reports platform noise) |

Process note: preflight correctly blocked the first LA-069 attempt — removing the manifest field broke relay/build.rs's injection requirement, which is what exposed the full seed-transport design and enabled the correct root fix (delete the dead leak machinery entirely) rather than a superficial field rename.

## Addendum 13 — LA-067/068, verification sweep (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-067 | 09db25fe | ctypes ABI suite builds the native library on demand from in-tree sources instead of silently skipping — native regressions can no longer vanish as one skip line; skips only in genuinely toolchain-less environments |
| LA-068 | 09db25fe | runtime build script tracks simd_vm.h — header edits now invalidate stale object files instead of linking inconsistent ABI assumptions |
| LA-064/065 | — | verified fixed in prior history: SIMD VM jumps transfer control (13286b3d), unknown opcodes halt fail-closed (6b404daa) |


LA-076 (7c853288): enabled-but-proofless ledger verification now fails closed — packaging omissions cannot silently disarm the protection.

## Addendum 14 — LA-072/074/075/078: runtime protection keys and scrub reality (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-072 | 96d67427 | self-destruct scrub wipes real registered secrets instead of a fresh zero buffer — the tamper-exit path goes through `_exit` so atexit wipes never ran there; theater buffer replaced by shared wipe_all_registered (try_lock: a contended lock must not deadlock the exit itself) |
| LA-074 | 89968d80 | protection subsystems key from fresh OS-CSPRNG entropy per process run instead of public zero constants — degradation, replay-poison, crypto-CFG, port-entanglement and decrypt-sanity were all reproducible by anyone who read the source; entropy failure is fatal per the crate's randomness policy |
| LA-075 | 5baa06ab | TEE init failure fails closed — a build requesting enclave isolation no longer executes unprotected while printing "(fallback)" |
| LA-078 | 99bbcb1e | genuine RFC 8439 ChaCha20 replaces homebrew xor-rotate; nonce masks derive from keystream instead of repeating 8-byte LCG output; byte-exact agreement with the Python cryptography reference implementation pinned in crate tests |

Process note: LA-074/075 are the same fail-open class as LA-076 — the runtime cluster shared a pattern of protections that silently degraded to nothing. All four are now fail-closed or honestly keyed.

## Addendum 15 — LA-080/085: hardware measurement and cryptographic correctness (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-080 | 141d7cb7 | HPC key derivation measures with one persistent perf counter (the read_pmc before/after pair reintroduced the LA-079 fresh-counter defect — each reading was an independent near-zero); hardware plausibility now derives from a nonzero count after guaranteed-countable work instead of equality with an arithmetic function unrelated to any hardware counter |
| LA-085 | 2e42b866 | crypto-CFG block authorization uses keyed HMAC-SHA256 encrypt-then-MAC verified before decryption — the unkeyed digest inside malleable CTR gave zero authenticity under known plaintext; HMAC byte-exact against the Python reference; tamper-rejection pinned |

## Addendum 16 — LA-084/091: liveness truth and noise-tolerant timing (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-084 | 537f0c4c | hydra enforce respawn no longer marks nodes alive before they exist — failed/never-attempted respawns stay truthfully dead; nodes become alive only through demonstrated heartbeat liveness |
| LA-091 | 71d8bf5d | folded timing check compares within a calibrated tolerance band instead of exact bitwise equality of inherently noisy timer deltas; calibration now samples repeatedly and derives the band from observed variance; behavioral pins: own-calibration passes ≥3/5, far references reject 0/5 |
| — | pending | LA-079 pin reconciled after LA-080 legitimately removed its end anchor — cross-platform validation on arm64 caught the coupling local runs missed |

Process note: the Mac workstation requirement keeps proving itself — the arm64 lane caught a pin/implementation coupling (LA-079's pin indexed a function LA-080 removed) that the local pin-authoring runs never re-exercised.

## Addendum 17 — LA-088/090: memory-image verification and CPU correctness (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-088 | 9a55a900 | integrity verification now checks memory-versus-disk consistency of the executing text — in-memory patching diverges from the loader-mapped bytes and fails closed, instead of verifying only the pristine disk image the attacker never needed to touch; behavioral proof end-to-end on a live process |
| LA-090 | 0277f972 | CPUID models 140/141/142 classify as Tiger Lake instead of Raptor Lake; Raptor Lake corrected to 183/186/191; the pre-existing test only passed BECAUSE of the misclassification — reconciled |

## Addendum 18 — LA-089: real timing entanglement (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-089 | 268fac27 | port-entangled key derivation now actually measures execution timing through timing_test_loop — the previous derivation was pure arithmetic on public constants. Coarse high-bit quantization carries the emulation-class signal while run-to-run noise stays in discarded low bits; determinism test validates reproducibility on genuine hardware |

## Addendum 19 — LA-086/087 verification + LA-100/101/102 JIT cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-086/087 | bd32970d (verified) | code-level verification complete: random in-band nonces + authenticated plaintext confirmed live; 11/11 decrypt tests pass; pins exist |
| LA-100 | 289a458c | JIT template payloads migrated from repeating-key XOR to the authenticated container; the weak XOR primitive deleted from the crate entirely |
| LA-101 | c6d30185 | JIT pages write-then-execute, never RWX: RW allocation, seal after copy, writability restored before every scrub; manager gains explicit seal/unseal transitions |
| LA-102 | 5ebe92d7 | state-ISA rotation is a real seed-derived permutation with encode() inverse — encoder/decoder consistency by construction at every rotation state |

## Addendum 20 — LA-103/104/105/106: VM decode and ISA correctness cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-103 | a945591a | instruction decoding fails closed on truncated/malformed operands in all three encoding modes plus unknown modes — ValueError replaces clamp-and-decode; valid round-trips unaffected |
| LA-104 | e1f1a090 | Fisher-Yates shuffles exact-uniform via rejection sampling in runtime_derive_isa and the LA-102 permutation generator (same defect class caught in review of the new code) |
| LA-105 | 6d72ba0c | mutated bytecode containers no longer carry the cleartext mutation seed — SHA-256 fingerprint for audit correlation, opcode_map metadata preserved |
| LA-106 | 48c6dd90 | IR unreachable compiles to a real HALT opcode (36) instead of fall-through NOP — ISA gains halting primitive, interpreter handler stops execution |

## Addendum 21 — LA-107/114/115/116/117: VM correctness and enforcement cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-107 | 86f4e38d | register allocation is genuine live-interval allocation: modulo-shape collisions compile correctly, genuine pressure fails closed; one self-introduced NameError regression caught by the test suite and fixed before commit |
| LA-108/109/110 | verified | already fixed in earlier history — mutation applies before encryption, archives are length-framed, generated C reads little-endian; pin coverage confirmed behaviorally including C compilation |
| LA-114 | 8c9001fe | LEAVE restores the FLAGS/PC control state ENTER saved instead of discarding it |
| LA-115 | c7dfecd0 | rekey/state-ISA posture corrected to honest disclosure: rotation is dispatch-metadata diversity; true decode mutation requires architectural suffix re-encoding (design documented); pins verify rotation functions and decoding correctly stays stable |
| LA-116 | b917134c | encrypted memory accesses halt on out-of-range consistent with plain LOAD/STORE — witness-verified (the first vacuous confirmation was caught and the verification strengthened) |
| LA-117 | 0192a4f6 | relay anti-debug detections enforce: --antidebug exits nonzero on detection |

## Addendum 22 — LA-118/119/121: relay detector and protocol cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-118 | fa30ce6e | anti-debug detectors all real: vacuous always-pass ptrace entry removed (tracerpid covers the surface; TRACEME detection impossible without hanging the process), seccomp fork-blocking triggers for ENOSYS/EPERM instead of log-and-pass |
| LA-119 | verified | already fixed — it is the LA-069 machinery: build.rs now actively refuses cleartext seeds |
| LA-121 | 665ed75b | Rust remote handlers receive signed kwargs end-to-end; Rust/Python semantics identical |

## Addendum 23 — LA-121/122/123/124/125/126: protocol, injection, and correctness cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-121 | 665ed75b | Rust remote handlers receive signed kwargs end-to-end; Rust/Python handler semantics identical |
| LA-122 | f4974b3b | launcher attestation honestly represented as forward infrastructure (no supervision channel exists in the one-shot launch flow) |
| LA-123 | c277028c | customer_salt validated exactly like build_id before interpolation into generated Python — quote/backslash/newline injection fails closed at build time |
| LA-124 | fe5cdab4 | trial rollback high-water mark is a monotonic ratchet in both implementations: sub-tolerance backward stepping can no longer erode the stamp |
| LA-125 | 5346e92b | affine auto-selection enforces the unsigned 64-bit range contract; out-of-range constants no longer compile-then-crash |
| LA-126 | verified | already fixed — try/finally carries the check; regression pin added so the return-bypass cannot regress |

## Addendum 24 — LA-127: macro expansion context (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-127 | d842487e | IS_OBFUSCATED expansion uses AST-position splicing restricted to bare Load-context Name reads; attributes, definitions, and user assignments survive |

Mac validation at this point: 329 passed, 3 skipped on Darwin/arm64.

## Addendum 25 — LA-128/129: hostguard binding and secure-temp lifecycle (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-128 | 36d4f608 | hostguard binding one-shot with baseline-entry semantics: rebinding fails closed, additions tolerated, modification/deletion of baseline entries detected, strong-reference identity (id() reuse after GC closed), primary exec path verifies |
| LA-129 | 36d4f608 | secure-temp cleanup overwrites content before unlinking; media limits honestly disclosed |

Note: LA-128 and LA-129 landed in a single commit (36d4f608) — the LA-128 preflight overlapped the LA-129 implementation, and the later commit swept both change sets. All regression pins are present; the commit message under-describes the content.

## Addendum 26 — LA-130/131/132/133/134: correctness cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-130 | pending | class-id batch assignment resolves collisions by deterministic rehashing; u32 wire format preserved |
| LA-131 | 4979ce5b | name-gate resolver re-resolves per call; monkeypatching observed, matching Python semantics |
| LA-132 | 615bac0a | attention-poison injection names hygienic; payload collisions cannot flip decoy branches live |
| LA-133 | e0968c14 | flow entanglement honestly contracted as irreversible obfuscation transform, not AES rounds |
| LA-134 | e0968c14 | seeds length-validated at construction instead of IndexError rounds later |

Mac validation before this cluster: 341 passed, 3 skipped on Darwin/arm64.

## Addendum 27 — LA-135 through LA-140: correctness and posture cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-135 | verified | already fixed — ast.Global declaration present; 300-execution behavioral verification, no UnboundLocalError |
| LA-136 | f4876e9c | IR-level CFG poisoning honestly contracted as non-functional scaffolding (dead metadata + wrong IR shape) |
| LA-137 | d3a6fd9d | honeypayload design contradiction resolved for indistinguishability; consumable-illusion documented as self-defeating |
| LA-138 | cd238a67 | reasoning-loop insertion lands after docstrings; introspection metadata preserved |
| LA-139 | cd238a67 | trap names allocated collision-free; silent function overwrite ended |
| LA-140 | b8fdc0ee | ES256 side-channel overclaim corrected in both copies; constraint analysis documented |

## Addendum 28 — LA-143/144/147/148/149/150: dependency-provenance and CI-CLI cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-143 | 57116781 | RECORD per-file integrity verification wired into guard_build, targeting exactly the version-matched packages |
| LA-144 | 57116781 | documented NIXON_ALLOW_DEP_DRIFT escape hatch implemented as promised |
| LA-147 | 48f1f377 | macOS deployment target enforced as a floor; host detection + fail-closed unknowns |
| LA-148 | a2b3eed5 | CI CLI console fallback terminates at stdout instead of infinite recursion |
| LA-149 | a2b3eed5 | cache consumers unpack (entry, manifest) tuples; ci verify/cache list functional |
| LA-150 | 45691846 | missing manifest raises SelectionError family instead of raw TypeError |

## Addendum 29 — LA-146/151-160/163: benchmark-scoring, artifact-security verification, kill-ladder cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-146 | 7af31d22 | string-form rewriting excludes annotation positions; introspection text survives byte-identical |
| LA-151 | prior (hidden window) | provenance verification default-on; verified fixed with pins |
| LA-152 | prior (hidden window) | manifest filename basename confinement; verified fixed with pins |
| LA-153 | prior (hidden window) | expected_commit enforced at retrieval; verified fixed with pins |
| LA-154 | prior (hidden window) | sidecar provenance for non-GitHub lanes; verified fixed with pins |
| LA-155 | prior (hidden window) | CLI calls list_repositories matching provider API; verified fixed |
| LA-156 | prior (hidden window) | auth layer reads wizard config path; verified fixed with pins |
| LA-158 | a4d096ee | recommendation unions all observed models |
| LA-159 | a4d096ee | cracked gates resistance as documented primary signal; recall refines |
| LA-160 | a4d096ee | error-status cells excluded as invalid evidence |
| LA-162 | f00200bc | global/nonlocal declarations rewritten consistently with renamed targets |
| LA-163 | 482fbcf2 | emitted kill ladder zeroes bare buffers instead of shredding to ints |

## Addendum 30 — LA-161: hex template correctness (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-161 | 503730b3 | hex_decode decodes uppercase/mixed case correctly, malformed input raises controlled ValueError |

Mac validation at 503730b3: 395 linefix pins passed, 3 skipped, 0 failed on Darwin/arm64.

## Addendum 31 — LA-161/162/163/164/165/166/170/171/172/174/175: integrity-verification cluster (2026-12-05)

| Finding | Commit | Fix summary |
|---|---|---|
| LA-161 | 503730b3 | hex_decode uppercase/mixed-case correct, controlled errors |
| LA-162 | f00200bc | global/nonlocal declarations rewritten consistently with renames |
| LA-163 | 482fbcf2 | emitted kill ladder zeroes bare buffers |
| LA-164 | 4648a61d | snapshot binding tightened to full interpreter build string |
| LA-165 | 4648a61d | target-side find_spec resolution + visible vacuous verdict |
| LA-166 | 8166102d | fork guard fails closed when non-dumpability absent/unverifiable |
| LA-170 | cfb7096b | NYSER1 keyed HMAC capability + honest bare-mode posture |
| LA-171 | cfb7096b | co_qualname serialized; format v2 |
| LA-172 | prior (hidden window) | honest posture — split provides extraction cost, not cryptographic secrecy; verified fixed with pins |
| LA-174 | 1483fcda | semantic digests cover behavior-deciding fields |
| LA-175 | 1483fcda | verification path independent of builtins.__import__ |


## Addendum 32 — docstring cluster + classification/renaming correctness (2026-12-04 late window)

- LA-173 high (d793a44b): `hook_detector.py` stored the original `sys.addaudithook` in the predictable module global `_nx_orig_addaudithook` — payload code could reach in and bypass the gate. Fixed capture-by-default in the closure, canary registration routed through the gate wrapper itself, original global deleted. 24/24 blast radius + pins.
- LA-167 med / LA-169 med / LA-181 med (ab8af99c): three modules destroyed docstrings at injection — `speculation_obfuscation` guard insertion at body index 0, `llm_resilient` honey insertion ahead of module docstrings, `adaptive_rewriter` opaque-predicate wrapping + exec/eval + junk injection. All sites now use `_leading_docstring_index`-aware insertion. Window incident: a text-match edit anchored on `class ` matched prose inside a docstring and corrupted `adaptive_rewriter.py` — repaired via index-based byte surgery, parse-checked. Lesson banked: never anchor text edits on keywords that appear in prose.
- LA-178 high (572be09b): heuristic JIT classification was unreachable by construction — `startup_small` weight 0.15 could never reach the default 0.35 threshold, so only explicit tags/patterns ever fired and the heuristic path was dead code. Rescaled to 0.40 so genuine ideal candidates (tiny startup-phase shims, the documented <1% JIT shape) reach 0.32–0.36, AND the gate now requires startup evidence in the function name — bare smallness (every trivial getter) no longer avalanches in, larger startup functions stay excluded. Pins: tests/test_linefix_jit_classification.py.
- LA-180 high (d3deca2a): the LIVE form of the audit's attribute-renaming defect — class-scope bindings entered the rename map, so method definitions were renamed while attribute access sites (never rewritten, correctly) kept the original spelling: the object's own interface broke with AttributeError. Root fix: class-scope bindings never enter the map at all — class attributes are a dynamic interface (getattr/hasattr/duck typing) no static analysis can prove, so both renaming directions are unsound. Non-class per-binding renaming verified preserved. Pins: tests/test_linefix_class_interface_pins.py.

Window state: ~126 findings fixed-or-verified, 103 pin files, pushed through d3deca2a.

## Addendum 33 — lowering/classification correctness (2026-12-04 late window)

- LA-176 med (680993b1): `lower_source_self_contained` inlined the 140-function shim wholesale — any payload binding spelled `_nxk_*` was clobbered by the shim or captured generated call sites. Fix: collision-free prefix selection before lowering, deterministic escalation (`_nxk2_`, `_nxk3_`...) threaded through lowering, shim-def renaming, and import emission; reproducible builds, no-collision path byte-unchanged. Pins: tests/test_linefix_lowering_collision.py; 147/147 lowering blast radius.
- LA-177 med (3176d0bb): classification keyed everything by bare `node.name` — same-named methods across classes and nested homonyms silently overwrote each other in scores and results, each inheriting the wrong category. Fix: `_qualified_function_names` (`Class.method`, `outer.inner`) keys both `_compute_scores` and `classify_functions`; module-level functions keep bare keys for consumer compatibility; explicit decorations accept qualified or leaf spelling; patterns match leaf names. Both key consumers verified iteration-based (no bare-name lookups). Pins: tests/test_linefix_classification_qualnames.py.

## Addendum 34 — window tail (2026-12-04 late window)

- LA-185 critical / LA-186 critical: verified already fixed at HEAD from hidden windows (docstring+future-aware prompt insertion; allowlist-based escape analysis in internal_rename), both with existing pin coverage.
- LA-187 high (02a199d7 + df71150a): lowering shim `bytes.hex` rejected the documented sep/bytes_per_sep form — variadic forwarding; end-to-end pin repaired for escape-nesting artifact. 143/144 blast radius green.
- Queue scan: LA-157, LA-168, LA-184, LA-188–LA-199 open (LA-191 has pin but no fix marker — verify next window); LA-200 fixed. Mac validation channel note: `mac-mini` ssh alias unresolved this window — rediscover channel next window.

## Addendum 35 — hygiene/provenance/vm correctness (2026-12-05 window)

- LA-168 med (d2463283): speculation gadget names (`_spec_train_0` etc.) inserted with no hygiene check — payload bindings overwritten or control flow captured. Centralized collision-aware `_mint` escalating past payload bindings collected once at module entry. Pins: tests/test_linefix_spec_collision.py; 36/36 blast radius.
- LA-183 high (dbd4fb48): build manifest `git rev-parse HEAD` ran in the caller's cwd — builds driven from a foreign repo signed provenance for the wrong source revision. Anchored at the compiler module location; VCS-less installs fall to env-var lane — missing attestation beats wrong. Pins: tests/test_linefix_manifest_provenance.py.
- LA-184 med (97bbf993): adversarial dead-code/prompt names unhygienic — deterministic `_nx_prompt_<n>` collided trivially. Prompt constants escalate; module dead code re-rolls against module bindings; function-local injection re-rolls against per-function locals. Pins: tests/test_linefix_adversarial_hygiene.py.
- LA-190 high / LA-188 med / LA-189 med (21ec98fc): provenance cluster — strip fell back to non-executable `ast.dump` without astor (now stdlib `ast.unparse`); string encoding rewrote docstrings out of position (docstring positions now structural-protection); binary scanner missed 32/16-bit constant representations compilers actually emit (multi-width scanning, deduped). Pins: tests/test_linefix_provenance_cluster.py + test_linefix_provenance_strip.py.
- LA-193 high (3429f562): parameter/local named `range` virtualized into loops executing the real builtin — silently miscompiled. Binding shapes including parameters now disqualify the exemption; module_binds threaded properly. WINDOW INCIDENT documented in commit: first edit referenced `self` in a module-level function, silently disabling ALL range-loop virtualization through the eligibility probe's broad except — caught by pre/post behavioral comparison, repaired pre-commit. Ordinary loops verified still virtualizing. Pins: tests/test_linefix_vm_range_shadow.py; 96/96 vm blast radius.
- LA-191 critical / LA-185 critical / LA-186 critical: verified fixed at HEAD with pins (lazy comparison elif-chain, future-import-aware prompt insertion, allowlist escape analysis).

## Addendum 36 — vm/remote/native correctness (2026-12-05 window)

- LA-192 high (bca8b199): virtualized signatures dropped all annotations — `__annotations__` empty, breaking typing frameworks and decorator introspection on the exact API surface virtualization preserves. Annotations thread sig_extra as a 4th element, re-evaluating in the module namespace; param/vararg/kwonly/kwarg/return all preserved; unannotated functions stay clean. Pins: tests/test_linefix_vm_annotations.py; 96/96 vm blast radius.
- LA-195 high (bca8b199): registry replay rejection check-then-insert unsynchronized — concurrent same-nonce requests both passed. One locked critical section for prune+check+insert; exactly 1 execution under a 24-thread replay storm (23 rejections). Pins: tests/test_linefix_replay_atomicity.py; 51/51 blast radius.
- LA-194 med (f2c9af88): embedded `_nx_call_remote` helper inserted without hygiene — payload bindings overwritten or capturing call sites. Deterministic escalation threaded through embedded source + all stubs. Pins: tests/test_linefix_remote_helper_hygiene.py.
- LA-196 high / LA-197 high (9a989c42): Mach-O CodeDirectory flags read at wrong offset 0x28 (real: 0x0C — fourth field in every version; verification inverted for genuinely signed objects); uninstrumented CFG passed verdict as mere partial — now inert since missing instrumentation means no enforcement at all. Mirrored test fixture corrected; three tests reconciled to genuinely hardened fixtures, debug-parse coverage preserved. Pins: tests/test_linefix_cfg_verdict.py.

## Addendum 37 — anti-REA hygiene (2026-12-05 window)

- LA-198 med: anti-REA generated names (arch/evidence/canary constants, BPE identifiers, decoy functions) inserted with no hygiene check — payload bindings overwritten or captured. Root fix: collisions rename deterministically inside the self-contained generated forest; decoy names re-derive from the AST so weaving follows automatically. Pins: tests/test_linefix_antirea_hygiene.py; 50/50 blast radius.
- LA-199 med: woven decoy calls contradicted the module's inertness claim twice over — the recursion fanned out through the labyrinth on every real payload invocation, and an unguarded failure (RecursionError in a narrow 3-frame band at the payload's recursion edge, proven by differential witness) crashed payload functions that were perfectly healthy unwoven. Root fix: woven call is guarded so decoy failure is absorbed, never propagated; module docstring now states the real per-call CPU cost and shared-state semantics instead of claiming "everything is inert". Differential pin: woven/unwoven identical at every recursion limit. Pins: tests/test_linefix_woven_guard.py; 56/56 blast radius with two shape-pinning tests reconciled to the guarded form.

## Addendum 38 — static probe + reconciliation (2026-12-05 window)

- LA-157 low: static_probe consumed one-shot iterables twice (found-pass then len-pass), under-reporting recall for generator input; empty iterators (truthy even exhausted) crashed the division outright. Materialize once up front. Pins: tests/test_linefix_static_probe_iterables.py; 16/16 blast radius.
- LA-191 reconciliation: verified fixed at HEAD in the prior window — VM-B comparison dispatch is a lazy if/elif chain, not an eager result dict; pinned by test_la191_cmp_dispatch_is_lazy. Counted as verified-fixed.
- LA-200 reconciliation: already marked fix=yes/pin=yes in the batch scan; counted as verified-fixed.

## Addendum 39 — numpy probe laziness (2026-12-05 window)

- LA-203 high: the numpy capability probe spawned a subprocess at import time on every `import obfuscator.core.utils` — up to 60s stall on constrained hosts, contradicting the module's own lazy claim. Root fix: probe eliminated in favor of np_safe's in-process platform-guarded resolution (the native-crash concern lives in the Windows/3.14 platform check, never a subprocess); `HAS_NUMPY` resolves via module `__getattr__` on first access, cached in globals; pipeline's swizzle_bytecode answers the capability question at point of use through the np_safe stub's falsiness; package re-export forwards lazily. Fresh-interpreter witness: nothing probed at import; swizzle output byte-identical. Pins: tests/test_linefix_numpy_lazy_probe.py; 116/116 blast radius.
- LA-205 reconciliation: verified fixed at HEAD from a prior hidden window — farm workflow signs compiled artifacts with Ed25519 sidecars, download-side `_verify_download_zip` gate refuses mismatches/unreadable sidecars/sidecars-without-key, wired at the extraction call site; pin coverage in tests/test_download_zip_gate.py + test_artifact_signing*.py.
- LA-204 high: Tor mode rewrote the GitHub API base URL to a DoH-resolved bare IP — TLS can never validate (the certificate is not issued for an IP literal), the DoH query itself leaked OUTSIDE the Tor transport, and the whole detour was redundant because tor_proxies uses socks5h://, which already delegates DNS resolution to the Tor exit node. Root fix: the broken _resolve_doh path is removed outright (no consumers), the base URL stays the real hostname in every mode, and the constructor documents exit-node resolution. Pins: tests/test_linefix_tor_dns.py; 21/21 blast radius.
- LA-206 high: the macOS farm artifact standardized as payload.dylib, but importlib EXTENSION_SUFFIXES has no .dylib — spec_from_file_location returns None, so the extension could never be imported as what it is (proven empirically). Root fix: matrix suffix becomes .macos.so — ends in a real extension suffix, keeps zip names unique across the matrix (linux is bare .so), and platform classification keeps working because "macos" is a substring. Backward-compat .dylib endswith branches retained for old artifacts; the ctypes-loaded nixon_core.dylib alias is untouched because ctypes is suffix-agnostic by design. Pins: tests/test_linefix_macos_artifact_suffix.py; 21+16 blast radius green.
- LA-207 high: admin_call posted the derived admin secret — the highest-value credential in the remote-admin system — to whatever URL string the operator supplied, including plaintext http://. Admin endpoints are always Cloudflare Workers, so there is no legitimate non-TLS form: the scheme is enforced fail-closed before the request is built. Blast-radius test using mock transport reconciled to https URLs. Pins: tests/test_linefix_admin_tls.py; 83/83 blast radius.
- LA-212 high: module-constant sinking rewrote reads bound by implicit non-Store bindings — a parameter (def or lambda) reusing the constant's name never triggered the Store bail, so callers' arguments were silently replaced with the constant. Exception-handler names (plain strings in the AST) and import aliases were the same invisible-binding class. Root fix: all three forms bail the name outright. Also fixed the pre-existing lambda crash the scan exposed: lambda bodies are single expressions, not statement lists, and iterating them crashed any module combining a lambda with a sinkable constant. Feature preserved: clean single-use sinking verified end-to-end. Pins: tests/test_linefix_const_sinking_scope.py; 27/27 blast radius.
- LA-213 high: get_preamble had two fail-open paths in chacha20 mode — AEAD stub emission failure silently returned the XOR preamble (requested authenticated encryption became repeating-XOR with no signal), and per-entry encryption failure skip-emitted variables the transformed code still referenced (guaranteed NameError). Both now fail closed with loud RuntimeErrors. End-to-end artifact execution verified; legacy XOR mode unaffected as explicit opt-in. Pins: tests/test_linefix_chacha_failclosed.py; 46/46 blast radius.
- LA-214 high: dynamic-code wrappers re-created the implementation in a fresh exec namespace on EVERY call — mutable function attributes landed on the per-call copy and vanished (measured live: call1=1 call2=1 where correct is 1,2), recursion/identity diverged, and globals() inside the replayed body returned a throwaway snapshot. Root fix: any self-name reference or bare globals()/vars() call bails the rewrite — these cannot round-trip through per-call re-creation by construction. Feature preserved: plain 3+-statement functions still rewrite and execute correctly. Pins: tests/test_linefix_jit_selfref.py; 40/40 blast radius.
- LA-215 high: rust-JIT wrapper returned the subprocess's captured stdout as the function result whenever the external binary "succeeded" — no external channel can reproduce Python return semantics through stdout bytes. Root fix: external JIT channels are observational by contract; the in-process Python execution is always the authoritative result. Verified end-to-end with a live fake-JIT subprocess. 
- LA-216 med: plaintext .jit temp files were only deleted when subprocess.run returned — timeout/spawn-failure paths leaked decrypted source into the temp directory, defeating the XOR/base64 wrap. Root fix: deletion moved to a finally covering every path; verified with hang and spawn-failure witnesses. Pins: tests/test_linefix_jit_external_channels.py; 45/45 blast radius.
- LA-217 high: module-level protection preambles inserted before docstrings and __future__ imports — CallGraphObfuscator at body index 0, CodeChecksumInjector prepending helpers — producing modules that lost __doc__ or would not compile at all. Root fix: _module_insert_index helper skips docstring + future-import prefix; all three insertion sites route through it. Compile-and-exec witnesses verify both transforms.
- LA-218 med: bogus exception wrapping copied the entire function body into the Try, making the docstring no longer first — every wrapped function silently lost __doc__. The docstring now stays outside; only real statements wrap. Verified: wrapped function keeps __doc__ and correct behavior. Pins: tests/test_linefix_module_insert_positions.py + test_linefix_bogus_except_docstring.py; 32/32 blast radius.
- LA-219 med: reflection rewriting emitted bare getattr/chr/ord Name references resolving in payload scope — a payload legitimately shadowing any of them captured or broke every rewritten attribute lookup. Root fix: all three emit as pinned __import__("builtins").X attribute accesses (the established call-graph alias pattern). Witnessed with all three builtins shadowed in the payload — attribute reads still correct. Pins: tests/test_linefix_reflection_pinned_builtins.py; 36/36 blast radius.
- LA-220 med: temporal-redundancy impl names formed as bare `name + "_impl"` with no collision check — a payload defining foo_impl alongside foo had its own function silently overwritten or the wrapper misrouted. Root fix: deterministic suffix escalation past all module bindings and pass-allocated names; no-collision path unchanged. Witness: payload foo_impl survives with correct outputs. Pins: tests/test_linefix_temporal_impl_hygiene.py.
- LA-221 med: DOH_SOURCE emitted urlopen(req, timeout=5, encoding='utf-8') — urlopen has no encoding parameter, so every call raised TypeError before any network I/O and the bare except converted it to None: the DoH path never once worked. Root fix: kwarg removed; r.read() bytes feed json.loads directly. Pins: tests/test_linefix_doh_urlopen.py.
- LA-222 high: embedded "quantum" encryption was not NTRU and could not decrypt its own ciphertexts — keygen set h = g·f with no inverse relation, so decryption noise overwhelmed every message. Root fix: correct textbook NTRU — h = p·f⁻¹·g (mod q) with exact ring inversion, centre-lift decryption reducing mod p and multiplying by f⁻¹ (mod p). Parameters honestly reduced to N=107 because pure-Python inversion at N=509 costs minutes inside an artefact; the construction is documented as anti-analysis surface, never a protection boundary. Roundtrip verified correct across samples, keygen ~0.2s. Pins: tests/test_linefix_quantum_ntru.py.
- LA-223 high: custom VM compiler serialized every integer operand as two bytes while the executor decoded per-opcode mixed widths (1-byte register indices, 2-byte immediates/targets) — the VM's own compiler output never executed with intended semantics. Root fix: single _OPERAND_WIDTHS contract table the compiler encodes exactly; arity mismatches, unknown opcodes, and width overflows fail closed instead of desynchronizing the decode stream. Witnesses: compile-execute roundtrips correct across mov/add/xor, wide immediates, and both failure classes refuse. Pins: tests/test_linefix_custom_vm_widths.py.
- LA-224 high: white-box substitution tables were not permutations (~90/256 distinct outputs) so colliding entries overwrote inverse-table entries and decrypt could never invert encrypt. Root fix: key-seeded Fisher-Yates shuffle construction — genuine permutation, total correct inverse, deterministic across processes via sha256-seeded RNG. Witnesses: 256/256 distinct in all rounds, inverse correctness inv[tbox[i]] == i, roundtrips correct across keys and lengths, substitution active. Pins: tests/test_linefix_whitebox_permutation.py.
- LA-225 high: JIT-AST encryption stored ast.dump(tree) — debug text that is not valid Python — and decryption sliced constructor-shaped fragments back out of it, so JIT execution returned None or ran garbage. Root fix: the encryption payload is the source itself (parse at encrypt time is validation only); decryption parses the recovered source directly, which reconstructs the original program exactly. Witnesses: encrypt-compile-exec roundtrips correct for expressions, control flow, and functions; randomized-name execution preserves internal semantics; payload genuinely encrypted; invalid source fails closed. Pins: tests/test_linefix_jit_ast_source.py.
- LA-226 high: the embedded importer permanently replaced sys.stdout/sys.stderr with direct-fd objects, mutating global interpreter state for the host process lifetime. Root fix: redirection scoped to the payload execution window — originals saved before mutation, restored in the finally that already wipes the decryption buffer, so the anti-capture property holds exactly while the payload executes and never beyond; restore runs on success and exception paths alike. Pins: tests/test_linefix_loader_stdout_restore.py.
- LA-227 high: string-table HMAC authentication failure returned None, callers converted it to "", and the outer catch-all returned "" — tampering silently deformed control flow and configuration instead of killing the artifact. Root fix: dedicated _NxTableTampered exception raised on HMAC mismatch, re-raised ahead of the graceful catch-all, never convertible to empty output; genuinely-absent table indices keep the graceful path (a resilience posture, not authentication). Witnesses: valid entry decrypts, tampered entry raises _NxTableTampered. HARNESS LESSON BANKED: witnesses must open worktree files by absolute path — relative reads hit the main repo checkout and report phantom failures. Pins: tests/test_linefix_strtable_auth_fatal.py.
- LA-228 high: extraction wipe scanned every other process's /proc fds and truncated the artifact with random bytes whenever any fd pointed at it — two legitimate concurrent runs destroyed each other, and any read access triggered destruction. Root fix: legitimacy discriminator — the wipe never fires for the artifact binary executing itself nor for our own interpreter image actually invoking the artifact (exe comparison plus cmdline conjunction, since hexedit artifact.py also carries the path in its cmdline). Witnesses: discriminator logic correct across execution/inspection shapes; second-instance scenario never wipes. Pins: tests/test_linefix_extract_wipe_concurrent.py.
- LA-230 high: TemporalRedundancyWrapper ran unconditionally — no configuration could obtain a true no-op mutation path; even minimal configs got rewritten signatures. Root fix: gated behind options temporal_redundancy defaulting True (protection-default posture consistent with the operator decision), explicit False now honored exactly like break_decompiler. ExtendedArgBreaker already honored explicit False; default-on is the intended posture there. Witnesses: instrumented invocation counts — default 1, explicit-True 1, explicit-False 0; wrapping itself still fires. Pins: tests/test_linefix_temporal_gate.py.
- LA-232 high: the masked scheme combined ciphertexts with XOR while describing homomorphic addition — dec(add(enc(a),enc(b))) gave a^b, never a+b, so the advertised capability was false and any consumer expecting addition computed wrong results. Root fix: masked modular addition throughout the fallback (encrypt adds the mask, decrypt subtracts, add combines by addition), which is genuinely additively homomorphic in the same structural level-tracking; the bootstrap validation now expects modular addition; honest documentation added — this is an obfuscation masking scheme, never a confidentiality boundary (the mask derives deterministically per-slot). Witnesses: additive property exact, discriminating 1+1=2, chained addition, roundtrip, masking at rest. Pins: tests/test_linefix_fhe_additive.py.
- LA-234 high: runtime-key authentication failure exited sys.exit(0) — a tampered or wrongly-keyed artifact reported success status to orchestrators and operators, indistinguishable from a clean run. Root fix: exit status 1; the exit stays silent about the failure mode but the status is now honest. Witnesses: emitted gate exits 1 on mismatch, no exit on match. Pins: tests/test_linefix_runtime_key_exit.py.
- LA-235 high: hybrid preparation/stamping/signing failure vanished into except Exception: _hybrid_src = None — the operator asked for the stronger artifact and got the weaker non-hybrid package with no signal. Root fix: the downgrade is loud and carries the exception type, message, and detail; NIXON_REQUIRE_HYBRID=1 refuses it outright (same posture as NIXON_REQUIRE_PROVENANCE for signing). Pins: tests/test_linefix_hybrid_swallow.py.
- LA-231 med: opcode morphing silently inert on Python 3.11+ — correct engineering (inline caches embedded in the code stream and interpreter quickening make opcode permutation inconsistent with the format) but invisible, so builds on every currently supported Python lost protection silently. Root fix: inertness is loud — one RuntimeWarning per process carrying the reason, documented at the morph site; runtime demap is version-gated identically so behavior stays consistent, honestly degraded. Pins: tests/test_linefix_opcode_morph_visibility.py.

## Addendum 40 — LA-219..LA-235 window banked (2026-12-06)

Window closed with 14 findings root-fixed, pinned, and pushed: LA-219 reflection builtin pinning, LA-220 temporal impl collision hygiene, LA-221 DoH urlopen kwarg, LA-222 NTRU invertible key relation (real crypto correctness at runtime-feasible cost, honestly documented as anti-analysis surface), LA-223 VM operand-width contract, LA-224 white-box genuine permutations, LA-225 JIT-AST source roundtrip, LA-226 scoped fd redirection, LA-227 string-table authentication fatal, LA-228 extraction-wipe execution/inspection discriminator, LA-230 temporal-redundancy configuration contract, LA-231 opcode-morphing loud inertness, LA-232 genuine additive homomorphism, LA-234 runtime-key honest exit status, LA-235 loud hybrid-failure downgrade.

Harness lesson banked mid-window: witnesses must open worktree files by absolute path — relative reads hit the main repo checkout and report phantom failures (cost one debugging round on LA-227).

Not done this window: LA-229 (memory-check always-negative — the function proved hard to locate after line drift; queued first next window), LA-233 (pin-structure key material), LA-236/238/242 criticals (deep pipeline analysis — need a full window each), LA-237+. The pipeline flake debt and Mac-channel loss remain open from earlier windows.

---

## Addendum 41 — LA-229 / NYSER1 / LA-236 window (2026-12-05, commits ce7cd613, 6ffbd969)

### Fixed and verified

**LA-229** (medium, `ce7cd613`) — memory-timing probe always reported negative.
Root cause was deeper than the inert constant-False return: the measurement
design itself was conceptually broken. The byte-wise wipe workload costs ~5s
even on fast hardware (20M interpreter-level operations), so no absolute
threshold separates instrumentation from fixed workload cost, and the
microsecond-scale baseline made the ratio pure noise (measured 92k-688k
spread on a quiet machine). The probe now compares the wipe workload against
the machine's own bulk-allocation baseline — a single libc-speed operation
of equal size that does not amplify under interpreter-level instrumentation
while the byte-wise wipe amplifies per operation. Baseline is the minimum
of three trials (interference only inflates measurements, so the minimum is
machine-intrinsic). Verdict fires only when the ratio grossly exceeds the
hardware envelope; workload reduced to 512KB so the probe costs ~0.5s not
~5s. Witnesses: real hardware False at 0.51s; controlled amplified timing
True; uniform timing False. Pin: tests/test_linefix_memcheck_probe.py.

**Pre-existing failure fixed (operator mandate)** — embedded runtime
`_nyser_loads` in the hybrid-loader template still gated on NYSER1 format
version 1, but the producer bumped to FORMAT_VERSION 2 when LA-171 added
co_qualname serialization: every NYSER1 payload produced by the build died
at load time with "unsupported NYSER1 format" (test_nyser_embedded_path had
been failing). The embedded reader now gates on version 2, consumes the
qualname node (threaded into Code.replace when supported), and decodes with
the producer's surrogatepass error handler so lone-surrogate strings round
trip. Pin: tests/test_linefix_nyser_v2_parity.py guards the parity contract
against re-drift at the next format bump.

**LA-236** (critical, `6ffbd969`) — default output included Smart-Trust
launchers weakening endpoint trust and antivirus protection: the Windows
launcher elevates to admin, installs a self-signed certificate into the
user Trusted Root store, and adds the payload directory to Microsoft
Defender exclusions; the macOS launcher strips quarantine. The launchers
now require `--trust-launchers`, whose help text discloses exactly what the
scripts do to the endpoint. Build summary no longer advertises whitelisting
as part of default output. Feature preserved intact — launcher generation
witnessed behaviorally when explicitly wanted. No tests pinned the
defective default. Pin: tests/test_linefix_trust_launchers.py.

### LA-238 analysis (next window's starting point)

Critical: licence artifact digest can be sha256(b"") — build and runtime
both derive the digest only from lines containing `FALLBACK_BLOB = ` or
`_NX_SECTION_PACK = ` (pipeline.py ~8046, sources.py ~7292), but in the
generic packed-loader representation the payload is split across
`{PART_PREFIX}{i} = "{chunk}"` lines (pipeline.py ~7216), so the selected
lines are empty and both sides agree on the empty digest. Established facts:
(1) VARS is in scope at the build-side digest computation (145 prior refs);
(2) the runtime self-check region is a substituted template carrying
{VAR_KEYED_ANCHOR}/{FUNC_SELF} placeholders, but NO existing 'PART_PREFIX'
substitution entry exists — threading one in needs a missing-key audit of
every emission path since a leaked literal placeholder would be a runtime
syntax error; (3) chunk lines always start at column 0 with the exact
random per-build prefix, so `l.startswith(prefix)` is a tight discriminator
with no circularity risk (licence lines never start with the random prefix);
(4) the gate must short-circuit on empty prefix so non-chunk builds keep
their current behavior. Candidate design: thread {PART_PREFIX} into the
runtime template substitution + extend both scans with
`(pp and l.startswith(pp))`. Do NOT use shape-only inference at runtime —
licence-pin line shapes were not yet audited for circularity.

### Queue after LA-238

LA-233 (verify status), LA-237 (recursive packaging computed but
pre-packaging file shipped), LA-242 (critical, unread), then remaining
mediums. Open debts: pipeline-flake debt, Mac-channel loss.

## Addendum 42 — LA-238 + LA-233 + LA-242 (2026-12-06, through 17661c0c)

**LA-238 (critical, 58a99fc6)** — licence artifact digest bound nothing in
the generic packed representation. Both scans selected lines containing
`FALLBACK_BLOB = ` / `_NX_SECTION_PACK = `, but chunks ship as
`{PART_PREFIX}<i> = "<chunk>"` at column 0 — the pre-fix scan selected
only its own scan-code line (zero of 64,656 payload chunks). Both scans
now also match lines starting with the exact per-build random prefix,
threaded through build_context (module-level VARS entry, always present;
`.format()` fails loud on a missing key). Shape-only matching was
rejected because licence-material lines share the `name = "string"`
shape — circularity would return. End-to-end on a real build: recomputed
digest of the shipped artifact == printed digest, binding 14,683 chunk
lines. Witness lesson: compare per-variant artifacts (Debug/Silent
differ), use `--no-section-split` for the chunk representation.

**LA-233 (high, 58a99fc6)** — `--pin-structure` monkeypatched
`secrets.token_bytes/token_hex/randbelow/choice` and `os.urandom`
process-globally, never restored — contradicting the documented "key
material is not pinned" contract and poisoning all later in-process key
draws. Structural draws now route through the existing `_struct_*`
infrastructure (vm_seed1/2, VM table picks, VM-generation rng fallback
migrated; `get_structure_rng` added); the monkeypatching block is gone.
Witnesses: no monkeypatching survives, structural draws reproduce across
re-pinning, key material stays OS-random.

**Pre-existing: mixed-concat encryption syntax failure (58a99fc6)** —
pinned builds (and random builds when the draw hit a mixed group)
shipped artifacts dying at compile time ("perhaps you forgot a comma").
Root cause: templates use implicit concatenation mixing plain literals
and f-strings; the string-table rewrite turns plain literals into
decrypt CALLS, and a call adjacent to a literal is not concatenation.
The merge pass was also blind to f-strings on 3.12+ because PEP 701
tokenizes them as multiple tokens. Fix: mixed groups become explicit
parenthesised `+` concatenation with PEP 701-aware span handling;
all-plain groups still merge, all-fstring groups pass through. Proven
pre-existing by stash-build comparison; post-fix the pinned build
reaches "All logic gates verified". Harness lesson re-confirmed: the
build entry is `python3 -m obfuscator.core.pipeline build <src>` with
PYTHONPATH=<worktree>, NOT `python3 build.py` (does not exist) and NOT
`python3 obfuscator/core/pipeline.py` (relative-import death).

**LA-242 (critical, 17661c0c)** — self-check line filtering let injected
code exclude itself. Runtime excluded every line CONTAINING the Merkle
root or HMAC hex; attacker appends both hexes (plaintext in the
artifact) in a comment on injected code → the line drops out of
Merkle/HMAC/keyed-anchor verification while every anchor stays
byte-identical. Zero-cost injection even licence-bound. Both filters
now exclude only lines consisting ENTIRELY of simple
`name = "string"` assignments where one RHS is exactly an anchor value —
executable code can never match that shape. Pass 1 keys on the stable
marker values, runtime on the stamped hex; agreement check mirrors the
runtime predicate exactly. Attack witness on a real artifact: injected
code executes but the payload never runs — merkle self-check fires and
the artifact dies (rc=137); untampered control rc=0. The hybrid-loader
path already had shape-based exclusion (2026-12-02 white-box work);
this closed the generic packed-loader lane.

### Queue after this window
- **LA-237 (high)** — recursive packaging computed but pre-packaging
  file shipped. Facts established: `packed_path` produced at the
  packaging loop but `generated_files_map[suffix]` never updated;
  line 9279 ships the pre-packaging path; `_Packed.py` intermediates
  leak beside the source. Complications per the finding: hybrid loader
  written after packaging for sectioned builds; verification runs
  before packaging, so exact shipped packed bytes are never
  behavior-verified. Fix design not yet chosen — must decide ordering
  of pack/hybrid/verify, not just update the map.
- Then continue through the corpus sequentially.
- Older debt: pipeline-flake debt, Mac-channel loss.

## Addendum 43 — LA-237 analysis (2026-12-06, partial — implement next window)

Facts established this window:

1. `recursive_package` (sources.py:1368) does NOT consume its input: it
   reads `initial_source`, writes `final_output` — both exist after.
2. Packaging loop (pipeline.py:9259): `t = generated_files_map.get(suffix)`,
   `packed_path = t.replace(".py", "_Packed.py")`, but
   `generated_files_map[suffix]` is never updated.
3. Move step (pipeline.py:9323): `for suffix, out_file in
   generated_files_map.items()` — ships the PRE-packaging file to dist.
   The `_Packed.py` onion (a fully functional payload copy!) leaks
   beside the source.
4. Sectioned builds: the hybrid loader is written DIRECTLY to dist_dir
   at pipeline.py:9384 (`_dest2`), bypassing generated_files_map
   entirely, AFTER the packaging loop — so even if the map were
   updated, packaging wraps the pre-hybrid artifact, not the shipped
   hybrid loader. Deliberate ordering per the in-code comment: "the
   earlier attempt wrote it before packing and the packer turned
   hello_protected.py into hello_protected_Packed.py, leaving nothing
   for the move step (and the tests) to find."
5. Verification/validation runs BEFORE the packaging loop (the logic
   gates at ~9183) — the exact shipped packed bytes are never
   behavior-verified even if they were shipped.
6. num_layers fallback is 100 (default-on in principle), but no
   `--layers` argparse flag exists anywhere — `args.layers` is always
   None. OPEN QUESTION: in the la242e2e build (non-interactive,
   `--no-section-split --in-place`) no packaging ran at all — no
   "recursive packaging" output, no _Packed.py. Something upstream
   gates the whole block that has not been identified — CHECK what
   guards the region before line 9197 (maybe a `portable`/`auto`/
   section-split interaction or num_layers gets zeroed elsewhere).
   Resolve this FIRST next window: it determines whether LA-237 is a
   default-every-build leak or an interactive-only leak.

Correct fix shape (design constraints, not yet implemented):
- Packaging must apply to the FINAL artifact bytes: the stamped hybrid
  loader for sectioned builds, the artifact for non-sectioned.
- Therefore packaging must move AFTER the hybrid-loader write and
  self-check stamping, or the hybrid write must move before packaging.
- The move step must ship packed_path when packaging ran; the unpacked
  intermediate must be securely removed (it is a functional plaintext-
  key copy of the payload — the leak is the security impact).
- Behavior verification should cover the shipped packed bytes (at
  minimum compile + the onion's outer layer executing far enough to
  unwrap one layer); exact depth TBD during implementation.
- Tests pin `hello_protected.py` existing post-build beside the source
  (the move step) — check tests/test fixture expectations before
  reordering; the in-code comment documents a prior regression here.

### LA-237 severity refinement (same window, minutes later)

`args.layers` is only ever meaningfully set by `--package layers=N`
(pipeline.py:8586) or `--package all` (25 layers, :8594). A defaults
table is applied before package parsing (`if not hasattr(args, dest):
setattr(args, dest, default)`) — confirm whether it sets `layers=0`;
the la242e2e default build ran zero packaging, so default builds are
NOT affected. LA-237 is therefore an OPT-IN defect: builds explicitly
requesting `--package layers=N`/`all` (a) silently receive the
unwrapped artifact — the feature is dead — and (b) leak the
fully-functional `_Packed.py` onion beside the source. The recursive
packaging prompt fallback (`num_layers = 100`) fires only when
args.layers is entirely absent — verify which default the table
supplies before implementing.


### 2026-12-06 addendum 45 — LA-237 fixed + operator hard rule: all campaign-added flags removed (`c56330e2`)

**LA-237** (recursive packaging computed but never shipped): packaging now runs post-finalization, packed bytes are behaviour-verified with test_command before replacing anything (fail-closed), os.replace installs the onion atomically. Regression caught in verification: num_layers defaulted to 100 for every non-interactive build — pre-fix that work was discarded, post-fix it would have made every artefact a 100-layer onion and broken scripted builds. Default is now 0 non-interactive; --package layers=N is the only opt-in. Pin: tests/test_linefix_packaging_shipping.py (6 tests).

**Operator hard rule** (2026-12-06, now in AGENTS.md): never add CLI flags; protection ships enabled at maximum unconditionally; nothing that reduces security may exist as an option. Removed 13 flags: --trust-launchers, --exclude-rea{,-bio,-cognitive,-compliance}, --section-split, --no-section-split, --stego, --keep-farm-repo, --non-interactive, --no-split-bootstrap, --no-anti-rea, --anti-rea. Verified zero flags post-dating the pre-campaign baseline remain registered. apply_unified_specs defaults anti_rea/section_split/split_bootstrap True. Wizard auto-detects non-tty. docs/CLI.md regenerated (build 30, loader 25). 302+6 tests green, preflight all gates pass. Process lessons: (1) a write-then-compile heredoc that never wrote the file cost three rounds — verify compile against the on-disk file, not the in-memory string; (2) partial regex deletion of a multi-line argparse registration orphaned continuation lines — delete by exact full block, never by regex prefix.


### 2026-12-06 addendum 46 — critical write-only/theatre chain: LA-272, LA-276, LA-279, LA-285, LA-288 + LA-237 followup

- **LA-272** (`a4e31e25`): IR watermark stage generated metadata but never touched the IR. Wired the existing load_ir/embed_watermark/ir_module_to_text round-trip; witnessed 255 bits as 1020 topology-linked marker blocks. Zero-marker or missing-IR refuses metadata.
- **LA-276** (`a4e31e25`): ROP sidecar encrypted chains with a generated-then-destroyed key while the plaintext sat co-located and no consumer existed. Theatre removed; manifest honestly plaintext.
- **LA-279** (`62f1bf44`): three chained defects -- catch-all swallowed even the self-test; binder decrypt used the FINAL accumulator state for every fragment (not even fragment 0 ever decrypted); stage threaded plaintext hashes into a ciphertext-hash chain. Binder fixed to per-fragment accumulator; round-trip validates byte-exact; evidence honest.
- **LA-285** (`f0b107ab`): micro-fragment stage discarded everything while reporting enabled. Validated-evidence pattern; caller can no longer swallow the opted-in failure.
- **LA-288** (this commit): poly-engine decryptor embedded key+iv literals beside ciphertext — self-decrypting artefact AND self-decrypting build evidence. Correct construction: decryptor re-measures environment and re-derives the key; nothing key-shaped embedded. Witnessed byte-exact in matching environment, garbage otherwise.
- **LA-237 followup** (`a4e31e25`): packed verification compared against args.source, which hybrid builds rebind to a deleted tempfile — every packaged hybrid build died at verification. Fixed to args._original_source; layers=2 build witnessed rc=0 with verification executing.
- Process lesson banked TWICE this window: index-based heredoc edits that never wrote the file. Use exact-string replace + explicit write + on-disk compile, every time.

## Addendum — critical-severity chain (LA-287 through LA-307), 2026-12-06 late

Operator directive: critical/high/medium only, stability+security focus.

- **LA-287 critical FIXED**: payload dispersal created Shamir shares only in memory, wrote process-local mmap_addresses and the reconstruction-adjacent seed. Fixed to validated evidence: threshold reconstruction round-trips byte-exactly in-build, noise dropped, seed destroyed. Pin: test_linefix_payload_dispersal (3).
- **LA-290 critical FIXED**: adversarial bench called run_all(pipeline=None) — measured a bare interpreter, not the pipeline. Probe now routes inputs through irgen compile+optimize with a 20s alarm. Import-path defect caught by witness. Pin: test_linefix_adversarial_bench (3).
- **LA-294 critical FIXED**: attack replay never ran — engine reads redteam_config.source_path/.binary_path but args carries .payload. Wiring fixed. Pin: test_linefix_attack_replay (2).
- **LA-302 critical FIXED**: confidence intervals fabricated ten 81-89% samples when nothing was measured. Fabrication deleted; test_confidence.py's own fabrication pin reconciled (80/80 green).
- **LA-303 critical FIXED — deeper than reported**: verify_chain never replicated the rolling-key evolution, so rolling chains could NEVER verify — the feature was dead on arrival behind a swallowed stage error. Verify now replays the bind-time key schedule; decrypt walks the prefix. Witnessed in-order/reorder/round-trip. Pin: test_linefix_rolling_keys (4).
- **LA-306 critical FIXED-BY-LA-303**: same verify_chain evolution defect — duplicate finding, root-fixed in the same commit.
- **LA-304 critical FIXED**: security-debt scanners hard-coded all findings (4 criticals + 3 + 3 per run). Fabrications dead; genuine args-driven config/exposure measurement untouched. Pin: test_linefix_security_debt (3).
- **LA-307 critical FIXED**: bench classified every exception as vulnerability — inverted measurement (clean rejection scored worse than silent acceptance). Only hang/exhaustion/recursion count now. Pin: test_linefix_adversarial_classification (3).

Process notes: self-reference pin trap hit twice more (LA-302, LA-304) — pins must target the exact fabrication, not the historical comment. A background-shell commit chain silently died once (LA-304 nearly lost) — verify git log after every commit.

## Addendum — implementation-defect criticals (LA-338/339/347), 2026-12-06 late

- **LA-347 critical FIXED** (`45e2496f`): documented `-o build/<name>_obfuscated.py` output shape caused packaging to delete the final artifact — copy skipped (same file) but os.remove ran unconditionally. Remove now conditional on a genuinely distinct staging file. Witnessed both directions. Pin: test_linefix_package_artifact_survival (3).
- **LA-339 critical FIXED** (`2ec05a61`): MBA substitution rewrote integer-looking text inside string literals/char literals/comments — syntactically valid C with silently corrupted runtime strings. One-pass string/char/comment mask with escape handling now excludes those positions. Witnessed: literal intact across seeds, genuine constants still transform. Pin: test_linefix_mba_string_safety (3).
- **LA-338 critical FIXED** (`d8b5b825`): encrypt_strings anchored on bare-name find + first-later-brace — with a forward declaration, the decrypt call landed in an unrelated function and payload strings stayed encrypted or multiply-XORed. Anchor is now the definition shape (name + params + opening brace). Witnessed all four match/no-match cases. Pin: test_linefix_string_injection (3).

## Addendum — deep-machinery criticals (LA-337 through LA-475), 2026-12-06 late+

- **LA-337 critical FIXED** (`19079801`): benchmark-integrity never compared — baseline now persists (.integrity_baseline.json, gitignored), lifecycle witnessed establish→intact→tampered. Pin: test_linefix_benchmark_integrity (3).
- **LA-373 critical FIXED** (`54d9d7f3`): dict key encryption was unsound — membership/.get/iteration/copy broke. Conservative per-scope eligibility scan: encryption only when every use is a direct subscript. Two scanner defects found via witnesses (targets-as-escapes, parent-generation). Blast 74/74. Pin: test_linefix_dict_mutation_semantics (6).
- **LA-394 critical FIXED** (`08061e66`): threshold-1 erasure fast path returned scalar-multiplied shares for nonzero indices (Cauchy coeffs [1,142,244]). Fast path deleted; general inversion handles 1x1. Pin: test_linefix_erasure_decode (4).
- **LA-409 critical FIXED** (`7c9b29cd`) — deepest fix of the campaign: cross-host RPC could never complete (dead callee lookup, no service loop, discarded payloads). Full registry + reentrant service loops + separate call/response channels (shared multiplexed queues deadlocked all circular pairs) + parent harvesting. Witnessed simplex AND circular completion in subprocesses. Blast 130/130. Pin: test_linefix_multihost_rpc (3).
- **LA-426 critical FIXED** (`fe2e795a`): watermark shares undecryptable — ephemeral secret. Owner-derived secret (env or HKDF from signing key), in-build round-trip validation, provenance.json. Witnessed byte-exact reconstruction through serialized files; wrong secret verifies nothing. Pin: test_linefix_dist_watermark (4).
- **LA-475 critical FIXED** (`74425506`): flagship AI-proof sample was invalid Python (SyntaxError + invalid runtime ops). Rewritten valid+executable preserving all advertised protection layers. Pin: test_linefix_ai_proof_sample (3).
- **LA-437 critical FIXED**: run_multiprocess discarded all worker outcomes, returned True unconditionally. Now every node must report exact op counts or the run fails; sabotage negative control yields False.
- **LA-438 critical FIXED**: coordinator retained complete plaintext algorithm centrally — only the length is kept (the single consumer needed only a ratio). Pins: test_linefix_recovery_prevention (4).

Process notes: replace-with-count-1 hit the wrong of two same-shaped anchors once (LA-409 service loop landed in the sibling worker — caught by witness); spawn-context workers need module-level functions and file-based witnesses; monkeypatching targets works because the parent resolves the target at Process creation.

## Addendum — evaluation-validity criticals (LA-475 through LA-503), 2026-12-06 late++

- **LA-480 critical FIXED** (`79f2313a` joint): AI benchmark truncated to 8k prefix but scored as full artifact. Whole-artifact line-boundary chunking now covers everything. Pin: test_linefix_ai_resistance (5).
- **LA-481 critical FIXED** (joint): hard-coded 13-pass list on every report. Passes measured from artefact manifest; absent evidence honestly unmeasured.
- **LA-489 critical FIXED** (`54713111`): angr/bninja/ghidra simulators — file_size-only extraction zeroed all inputs, zero branch returned 95% resistance for plaintext, ladders decreased with protection. Real signal extraction + monotone resistance estimates. Witnessed plaintext ~5 vs obfuscated ~90. Pin: test_linefix_tool_benches (4).
- **LA-490 critical FIXED** (joint): angr real path divided blocks_resolved by itself — tautological 100%. Honest non-computable percentages; composite from real exploration-coverage ratio.
- **LA-502 critical FIXED**: multi-tool _parse_angr_output ignored stdout — hard-coded constants for success/failure/missing alike. Now parses real output, honest failure on empty/unparseable, returncode checked.
- **LA-503 critical FIXED**: multi-tool extraction zeroed protection inputs (same disease as LA-489); tool_simulator ladders doubly inverted. Corrected + pre-existing tests reconciled to resistance semantics. Semantics note: components are now consistently resistance ESTIMATES (higher = more resistant) across all benches; two pre-existing tests that pinned the inverted ordering were reconciled with documentation.

Process: self-reference pin trap hit again (LA-490 comment). Semantic-direction analysis required care — the incoherence was pre-existing across the whole evaluation layer.

## Addendum — survivability criticals, 2026-12-06 late+++

- **LA-507 critical FIXED** (`551e61be` joint): probe_cfg passed the artifact PATH into normalization — structurally empty measurement. Path resolved once, real contents measured.
- **LA-508 critical FIXED** (joint): all layer flags defaulted True — phantom protections probed/reported. Explicit config or artifact evidence now drives activation.

## Addendum — exposure-measurement critical, 2026-12-06 late++++

- **LA-515 critical FIXED**: exposure instrumentors recorded appearance/encryption/disappearance back-to-back at instrument time with constant fabricated data hashes — a synthetic timeline masquerading as measured plaintext lifetime (and in the flattering direction: zero exposure). Stage additionally fabricated ["main","transform","decrypt"] fallback functions, instrumented functions[0] for every name, passed None fragments, computed execution time as len(events)*1000ns, and mixed simulator output into the measurement tracker. Root fix: events carry provenance (runtime_measured/build_structural/simulated); only runtime-measured events feed lifetime arithmetic; structural facts honestly tagged; fabricated names/objects/time arithmetic dead. Positive control pinned: real runtime events still measure. Two pre-existing tests that pinned the fabrication reconciled with documentation. Pin: test_linefix_exposure_instrumentors (6). 52/52 exposure batch green.

Next criticals in queue: LA-497 (difficulty curves circular synthetic functions), then remaining scan. Mac-workstation requirement still entirely unfulfilled.

- **LA-497 critical FIXED**: difficulty curves generated points from hard-coded power laws then fit power laws back to those same points, reporting r_squared as validation — circular by construction. Now honestly labeled analytic projections (measured=False, model_definition provenance, parameters reported directly), circular fitting theater removed entirely. Pin: test_linefix_difficulty_curves (4).

- **LA-516 critical FIXED**: unmatched plaintext appearances (never wiped — worst case) counted as ZERO exposure since no closing event existed. Now count to end of observation window + surfaced as CRITICAL in report recommendations. Pin: test_linefix_unmatched_exposure (4).

- **LA-525 critical FIXED** + **LA-526 critical FIXED** (joint): scorer default scripts_dir was <repo>/scripts/scripts — FileNotFoundError before any scoring (witnessed now resolving + running end-to-end). Scoring was bare keyword-presence ("score"/"metric" earned full credit); now measurement shapes required and output honestly labeled evidence_type=measurement_machinery_presence / demonstrated_impact=False. Pin: test_linefix_feature_effectiveness (4). 15/15 existing suite green.

Campaign state at this point: criticals fixed through LA-526 in this window (LA-489/490/497/502/503/507/508/515/516/525/526 + earlier 437/438/475/480/481). Next open criticals: LA-529, LA-536, LA-540, LA-544, LA-548+. Mac requirement still unfulfilled.

- **LA-529 critical FIXED**: retirement effectiveness tiers assigned from feature-name keywords ('encrypt'/'key' in a name = 'effective') feeding retirement-of-protection decisions. Root fix in two parts: classification honestly unmeasured (score = integration-completeness only), AND the decision logic can no longer deprecate on absent evidence — unmeasured effectiveness forces MONITOR with insufficient-evidence reason, since absence of measurement is not evidence of absence of protection. 8 pre-existing tests pinning the fabrication reconciled; popular-features test now passes for the right reason. Pin: test_linefix_retirement_effectiveness (4). 35/35 batch green.

- **LA-536 critical FIXED**: FHE verify_equivalence generated keys then compared plaintext-only paths — keys discarded unused, encrypted execution never verified. Verification now runs the real pipeline (encrypt → evaluate_encrypted → decrypt → compare) for every input. Witnessed: 49/49 exhaustive inputs through genuine FHE path verify; negative control (one gate flipped add→mul) catches 43/49 failures, equivalent=False. Verdict carries fhe_path_tested/fhe_path_failures provenance. Pin: test_linefix_fhe_equivalence (4).
- Pre-existing fix: test_fhe_backend.py homomorphic-addition assertion pinned the pre-LA-232 XOR semantics (a^b); the additive-masking scheme correctly produces a+b mod 2^31 (verified against ground truth). Assertion reconciled to correct additive semantics.

- **LA-540 critical FIXED**: FHE adapter scanned block.instructions for ret but compiler represents returns as block.terminator — constant-return functions compiled to empty zero-producing circuits. Terminator return value now resolves through real operand machinery. Witnessed: def f(): return 4 compiles to circuit with output, verifies through encrypted path (expected 4, decrypted 4). Pin: test_linefix_fhe_terminator (4). 60/60 FHE batch green.

- **LA-548 critical FIXED**: fragment chain inputs derived from process-randomized hash() — persisted fragments undecryptable in any other process. Deterministic SHA-256 content binding now; honest semantics documented (content chaining, not runtime-output binding which cannot exist at compile time). Witnessed cross-process: encrypted in one subprocess, full chain self-unlocks in another with coherent plaintext. Negative control: wrong chain input produces different plaintext. Pin: test_linefix_fragment_chain (4). 16/16 fragment blast radius green.

- **LA-544 critical FIXED**: FHE default parameters (n=8/t=7/q~2^30, ternary keys — keyspace 3^8, enumerable in ms) presented as crown-jewel protection. Production-grade pure-Python BGV impractical, so root fix is honest surfacing per precedent: BGVParameters.security_assessment() computes the honest verdict and every stage manifest carries it with a loud WARNING log. Pin: test_linefix_fhe_security_params (3). 55/55 FHE batch green.

- **LA-549 critical FIXED** (): fragment analysis advanced via index() search control flow — crash class on ordinary bytecode. Positional scanning now; fuzz-witnessed 200 blobs zero crashes contiguous coverage.
- **LA-553 critical FIXED** (joint): _SAFE_BUILTINS passed AS exec globals — Python injects real full builtins into any globals lacking __builtins__, sandbox decorative. Correct nesting now; open()/__import__ genuinely blocked. Witnessed.
- **LA-554 critical FIXED** (joint): byte-size line splitting broke syntax across indentation blocks — fragmented real code could never execute. ast statement-boundary splitting now; also fixed exec namespace semantics (separate globals/locals made cross-fragment defs unresolvable). Witnessed output=42 through 24-byte fragments. Pin: test_linefix_micro_fragment (5). 12/12 batch green.

- **LA-555 critical FIXED**: randomized execution raw-shuffled dependent statements — correctness broken by construction, 'commutative merging' cannot repair dependency violations. Now dependency-respecting random linear extensions: ast-derived write/read edges preserved, independent fragments still permute. Witnessed: dependent computation correct across 20 seeds, independent order entropy intact. Pin: test_linefix_randomized_exec (4). 16/16 batch green.

- **LA-559 critical FIXED**: evidence collector registered claims with measured confidence from file existence alone — nothing executed, no pass/fail inspected, feeding release-confidence scoring. Now file-existence registration caps honestly (measured→estimated, explicit evidence_basis), record_execution() is the only upgrade path, real failures refute. Witnessed full lifecycle. Pin: test_linefix_evidence_collector (4). 94/94 evidence blast radius green.

- **LA-560/563/564 critical FIXED** (joint batch): evidence ledger fabrication family. LA-563: from_build_artifacts(build_dir) never read build_dir — repository-static ledger regardless of the build. LA-560: collect_all enumerated all stages/tests for every build. LA-564: claim-text keying overwrote distinct feature claims ("Encrypted execution" collision merged evidence streams). Root fixes: build-scoped registration (empty build → honestly empty ledger), collision-disambiguated keys with evidence routing via resolve_key, stage-path measured-fabrication capped. Pin: test_linefix_evidence_scoping (5). 51/51 evidence suite + 9/9 pins green.

Campaign state: criticals fixed this campaign now include LA-536/540/544/548/549/553/554/555/559/560/563/564 in this window. Next: LA-568+ scan. Mac requirement still unfulfilled.

- **LA-568 critical FIXED** + **LA-569 critical FIXED** (joint): evidence_completeness scorer — claims matched their own extraction file (circular self-certification, witnessed broken: 16 matches, 0 circular) and test/benchmark/trace evidence was keyword presence with nothing executed. Self-files excluded; reports carry evidence_semantics=keyword_reference_not_execution + validated=False. Pin: test_linefix_evidence_completeness (4). 27/27 batch green.

- **LA-573 critical FIXED** + **LA-574 critical FIXED** (joint): code-genome evolution semantics. LA-573: fitness_semantic returned 1.0 for any satisfiable mutant (no comparison with original — semantically destroyed programs scored perfect). LA-574: mutation renamed defs not uses, crossover concatenated arbitrary prefix/suffix without dependency analysis, population seeding same defect. Root fixes: behavioral agreement fitness against reference genome (destroyed mutant 0.25 vs faithful 1.0), consistent alpha-renaming across genome, dependency-validated crossover with fitter-parent fallback. Witnessed: 0/30 mutants with undefined reads. Pin: test_linefix_code_genome (5).

- **LA-582 critical FIXED**: pack fuzz oracle whitelisted structure-only skeletons excluding ciphertext/state — bit-flipped ciphertext decrypting to correct-length plaintext was indistinguishable from genuine packs. Now full canonical-content digests bind acceptance; witnessed mutated ciphertext/metadata rejected, genuine accepted. Pin: test_linefix_fuzz_oracle (4).

- **LA-595 critical FIXED**: payload dictionary encoding trivially reversible — raw payload bytes through embedded-complete dictionary, obf_key generated but never applied (worse: entirely write-only, no consumer exists). Now XOR keystream encryption (sha256 key+salt expansion) before encoding, in-build round-trip validation, witnessed dictionary reversal yields ciphertext only. Pin: test_linefix_payload_encoding (4).

- **LA-604 critical FIXED** + **LA-605 critical FIXED** (joint): GPU fragment processing truncated — lanes capped at 64 (512B/pass) left later words untransformed; transfer truncated at 64KiB while original length requested back. Now multi-pass chunked processing bounded by both constraints; witnessed byte-exact lengths at 512/2048/65536/70000 and transformation past byte 512. Pin: test_linefix_gpu_fragment (4).

- **LA-610 critical VERIFIED already-fixed**: multiprocess hybrid execution fail-open was remediated in a prior window — gpu_error tag raises, missing workers raise, no plaintext passthrough. Confirmed in-tree at hybrid_execute_multiprocess.

- **LA-609 critical FIXED**: hybrid GPU encryption stored deterministic public-seed keys in gpu_key_store beside the ciphertext (zero secrecy) with repeating-key XOR + fixed 0xA5 mask. Root fix: keys re-derived at use-time from key material, never persisted; sha256-counter keystream cipher (no periodicity); honest secrecy_level labeling (obfuscation_only without caller secret, keyed with). Witnessed: empty key store, exact round-trip, non-repeating keystream. Pin: test_linefix_hybrid_gpu (6).

- **LA-620 critical FIXED**: feature-reachability invariant searched for retired phase_* names AND skipped import lines (where exports live) — found zero functions, vacuously passed while checking nothing; call detection missed assigned/conditional call sites. Root fix: real stage_* export extraction from re-export lines, regex call detection over full build text, vacuous pass now CRITICAL failure. Witnessed: 87 exports genuinely checked, negative control detects orphan stage. Pin: test_linefix_reachability_invariant (4).

- **LA-615 critical FIXED**: 'independent' reviewer neither independent nor evidence-based — same-repo author-controlled code claiming external third-party audit, checks shallow source/file matching. Independence cannot be manufactured from within; root fix is truth-in-labeling: module/class docs corrected, every report carries independence=internal_self_review_not_independent + evidence_basis=structural_presence_not_execution. Pin: test_linefix_independent_review (3).

- **LA-626 critical FIXED** + **LA-629 critical FIXED** (joint): iO branching-program math. LA-626: default start_vector np.eye(1) — a matrix not a vector, dimensionally broken evaluation. LA-629: pipeline flattened m0 only then duplicated randomized matrices into both branches — bit-dependence destroyed, obfuscated program computed a different function. Root fixes: proper basis start vector; pair-preserving Kilian randomization (shared positional R_i) — telescoping cancellation holds for every bit string. Witnessed: exact functional equivalence on all probes, branches distinct. Pin: test_linefix_io_branching (4).

- **LA-630 critical FIXED** + **LA-634 critical FIXED** (joint): iO oracle/conversion honesty. LA-630: oracle interpreted first block only, substituted zero for unknown names/div-by-zero/missing returns — comparing fabricated values. Now UninterpretableIR raises on all fabrication paths; unknown verdicts honestly distinct (equivalent=None) from mismatches. LA-634: conversion caught every exception as silent None; now BranchingProgramConversionError chains reasons, callers can distinguish. Pin: test_linefix_io_equivalence (5).

- **LA-637 critical FIXED** + **LA-638 critical FIXED** (joint): kernel capability/uffd correctness. LA-637: x86-64 syscall numbers with no arch gate (wrong syscalls on other arches), userfaultfd probed with no flags arg, seccomp semantics misreported, eBPF errno read off a non-capturing handle. LA-638: monitoring opened nonexistent /dev/userfaultfd, wrong register ioctl number, active-reported regardless of registration failure. Root fixes: arch-gated numbers, correct arg shapes, use_errno probes, syscall-created fd with validated handshake, zero-registration honestly inactive. Pin: test_linefix_kernel_assist (7).

- **LA-648 critical FIXED**: feature registry violated unique-ID invariant — challenge_response registered twice (distinct features: fragment integrity vs remote attestation) and class_dispatch twice (same feature, data-losing duplicate); dict-comprehension consumers silently dropped one each. Root fix: attestation variant disambiguated to attestation_challenge_response, true duplicate deduped, load-time invariant raises on any duplicate. Pin: test_linefix_feature_registry (4).

- **LA-643 critical FIXED**: knowledge base recorded keyword/file presence as knowledge — test files became 'failure patterns' for containing fail/error/exception, reports counted for parsing as JSON, assumptions raw regex captures. Root fix: every entry declares evidence_basis (declared_unvalidated/commit_record/report_content/tested_failure_modes), failure entries require actual exception-assertion or failure-mode test shapes, reports contribute verdict content. Witnessed: 302 failure entries all tested_failure_modes basis. Pin: test_linefix_knowledge_base (5).

- **LA-649 critical FIXED**: knowledge graph 'expert' relationships hard-coded assertions without evidence — attack targets, enhance/weaken/subsume pairs, metric links, proof relations. Root fix: every expert-asserted edge carries evidence_basis=expert_assertion_unvalidated honestly distinct from measurement-derived edges (measured_coverage_stats). Witnessed: 54/54 hard assertion edges labeled. Pin: test_linefix_knowledge_graph (3).

- **LA-654 critical FIXED**: leakage SLI artificially 'good' when obfuscation renames functions — name-keyed join compared nothing and zero-comparison fed similarity math as zero-similarity. Root fix: positional fallback for equal-count renames, honestly inconclusive for count mismatches (never fake correspondence), inconclusive components reweighted out of scoring. Witnessed: renamed-but-identical measures type preservation 100% + real leakage score instead of fake-low. Pin: test_linefix_leakage (4).

- **LA-655 critical FIXED** + **LA-659 critical FIXED** (joint batch): LA-655 — malformed IR produced zero-leakage analyzer results that aggregated as perfect protection; now inconclusive components excluded/reweighted, fully-inconclusive reports carry explicit inconclusive flag + warning. LA-659 — ledger-proof seed generated then irretrievably discarded making verification impossible forever; now seed persists (0600) as verifier-side material, verify_ledger_proof exists with component-wise semantics (generation-time noise excluded), witnessed genuine verifies + binding authenticates. Pins: test_linefix_sli (4), test_linefix_ledger_proof (4).

- **LA-665 critical FIXED** + **LA-668 critical FIXED** (joint): lint tooling correctness. LA-665: import errors printed but never failed the check — unlinted modules certified as covered. Now fail-closed exit (verified: clean tree still passes). LA-668: only root-level calls preserved in unused-local cleanup — nested calls in arithmetic/containers deleted with the binding, silently removing side effects. Now subtree-deep side-effect detection. Pin: test_linefix_lint_tools (5).

- **LA-669 critical FIXED**: 'pure' builtin allowlist was not pure in Python — str/repr/hash invoke user hooks, sorted/all/any/sum/list consume user iterables, even len invokes __len__; deleting such statements over user objects deleted arbitrary hook code. Root fix: purity is a property of the CALL — builtin plus provably-literal arguments, keywords unprovable. Witnessed correct on 10-case matrix. Pin: test_linefix_pure_dead (4).

- **LA-670 critical FIXED**: import repair treated every ast.Name as a read — writes-only names counted as uses, resurrecting imports for names the module binds itself. Root fix: Load-context reads only, minus def/class/comprehension-bound names. Witnessed correct on write/read/def matrix. Pin: test_linefix_import_repair (4).

- **LA-673 critical FIXED** + **LA-674 critical FIXED** (joint): longitudinal tracking honesty. LA-673: missing baseline became pass-rate 1.0/build-success True; missing build log counted as success. Now fail-closed (absent baseline present=False/0.0/False, build success requires positive completion evidence). LA-674: file/string counts honestly labeled measurement_semantics=structural_file_and_string_counts_not_execution in every report. Pin: test_linefix_longitudinal (4).

- **LA-678 critical FIXED** + **LA-683 critical FIXED** (joint): LA-678 — absent scripts tree returned manipulation score 0.0 (perfect), unparseable files vanished from coverage. Now inconclusive (score None) with unverified_file findings carrying nonzero contribution. LA-683 — flag-effect measurement hashed repo-level build/payload_obfuscated.py fossil that no step of the measured build writes; now hashes the private-workspace artifact the build actually emitted. Pin: test_linefix_detector_failopen (4).

- **LA-684 critical FIXED** + **LA-685 high FIXED** (joint): measure_flag_effect exit honesty. LA-684 — all builds failing still exited 0; now baseline failure exits 2, candidate failures exit 1. LA-685 — candidate failing identically to a failed baseline compared equal and read NO-EFFECT; failure now dominates equality. Pin: test_linefix_flag_effect (4).

- **LA-688 critical FIXED**: context-saturation/prompt-resistance metrics presented static AST heuristics as measurements of transformer attention degradation and LLM reconstruction resistance — no model involved anywhere. Reports now declare measurement_basis (static heuristic/comparison, not LLM behavior) + validated_against_llm False; module/method docstrings corrected. Positive control: heuristics still compute. Pin: test_linefix_llm_metrics (4).

- **LA-693 critical FIXED** + **LA-694 critical FIXED** (joint): resilience metric correctness. LA-693 — entropy_ratio/diversity_ratio uncapped in the 0-1-documented weighted overall score; now capped. LA-694 — 'CFG entropy'/cyclomatic counted direct AST children as edges with no basic blocks or successors, calls counted as branches. Replaced with a genuine CFG constructor: basic blocks, successor wiring for branches/loops/try/except, McCabe-standard exit blocks, nested control flow visible at any depth. Pin: test_linefix_resilience_cfg (4).

- **LA-695 critical FIXED** + **LA-700 critical FIXED** (joint): LA-695 — z3 one-shot wall-time and linear heuristic combinations presented as symbolic-execution resistance; output now declares measurement_basis structural_heuristics_plus_single_shot_solver_walltime_not_symbolic_execution, validated_against_attackers False. LA-700 — _compute_costs returned normalized averages compared against weight-scaled budgets (incompatible units, tightening misfired); now returns budget-unit totals with display normalization localized in generate_report. Pin: test_linefix_optimizer_units (4).

- **LA-701 critical FIXED** + **LA-704 critical FIXED** (joint): optimizer provenance honesty. LA-701 — protection costs/security values/execution frequencies/classifications invented static heuristics (name-prefix frequency guesses, keyword classification, unmeasured cost table); all now labeled expert_estimate_unmeasured_unvalidated / name-prefix not-measured. LA-704 — proof confidence hand-written gradient constants selected by booleans; labeled binary_proof_outcome_with_invented_gradient_constants. Positive control: machinery still functions. Pin: test_linefix_optimizer_provenance (4).

- **LA-709 critical VERIFIED** (already fixed by LA-288 remediation): generated decryptor embeds NO key material — witnessed raw key hex absent, environment re-derivation machinery present (__probe_cpu_features). IV embedding is correct AES practice (IVs need not be secret). No new fix needed.

- **LA-705 critical FIXED**: payload dispersal now implements real dispersed execution. Pre-fix: contiguous statement chops, bare unexecutable statements, first/last-statement-only variable analysis, no dependency resolution. Root fix: slices are executable functions receiving threaded state and returning dataflow-derived outputs; returns rewrite to output bindings; loop/with/except/comprehension targets and builtins correctly excluded from input analysis. Witnessed: arithmetic chain 33/33, control-flow chain 90/90 semantics preserved. Pin: test_linefix_dispersal (4).

- **LA-714 critical VERIFIED-NOT-PRESENT**: finding premise does not match the in-tree regex — define\s+\S+\s+@\w+\s*\(([^)]*)\) has ONE capture group which IS the parameter list. Witnessed: group(1) yields 'i32 %a, i32 %b'; z3 BitVec vars correctly created for both params. No defect present.

- **LA-710 critical FIXED**: wrong-environment output was unauthenticated garbage plaintext consumers might execute. Root fix: authentication magic (POLYENVOK) prepended before encryption, verified after decryption — mismatch raises ValueError with clear authentication failure. Witnessed: correct environment round-trips, tampered ciphertext fails closed. Pin: test_linefix_poly_auth (4).

- **LA-715 critical FIXED** + **LA-716 critical FIXED** (joint): LLVM-to-VM verification honesty. LA-715 — branches/phi/memory/calls silently unmodeled with vacuous-True fallback; now unsupported constructs raise and missing returns refuse verification. LA-716 — test vectors hard-coded a+b regardless of function; now derived from LLVM semantics via evaluate_llvm_ssa concrete execution of the same SSA subset. Witnessed: mul vectors correct, sub evaluates, control flow refuses. Pin: test_linefix_llvm_vm (5).

- **LA-722 critical FIXED** + **LA-725 critical FIXED** (joint): proof-coverage honesty. LA-722 — zero-denominator records defaulted to coverage ratio 1.0 (missing evidence = full coverage); now inconclusive-zero, witnessed empty 0.0 vs real-full 100.0. LA-725 — proof validity was constructor-success alone; now requires callable prove/verify/validate method surface, honestly scoped as interface-capability not soundness. Witnessed: constructor-only fake rejected, real provers validate. Pin: test_linefix_proof_coverage (4).

- **LA-728 critical FIXED** + **LA-729 critical FIXED** (joint): proof-coverage scanner honesty. LA-728 — source length >100 chars marked checkers substantive, then scanner FORCED has_proof/proof_validated True and fabricated functions_covered=total. Now substance requires real verification machinery signals, presence records only checker_present capability, coverage claims need prober evidence. LA-729 — scan_pipeline discarded args/ir_module presenting static inventory as pipeline coverage; all results now labeled evidence_basis=static_inventory_not_pipeline_execution. Pin: test_linefix_proof_scanner (4).

- **LA-732 critical FIXED** + **LA-733 critical FIXED** (joint): oracle verdict honesty. LA-732 — finite random agreement labeled semantic equivalence; now consistent_not_proven_equivalent with verdict_basis falsification_only. LA-733 — exceptions collapsed to None so crash-pairs compared equal and crashes matched None returns; outcomes now tagged value/error, identical crashes inconclusive (excluded from match rate), crash-vs-value a real divergence. One fabrication-pinning test reconciled. Pin: test_linefix_oracle (4).

- **LA-736 critical FIXED** + **LA-738 critical FIXED** (joint): soundness mutations now known-incorrect. LA-736 — dead-code insertion (pass/if-False, semantics-preserving) removed from rotation; operand swaps restricted to NON-commutative operators (Sub/Div/Mod/shifts/Pow — a+b to b+a preserved semantics); oracle-verification backstop discards behaviorally unfalsifiable mutations. LA-738 — string fallback appended closing paren at end of entire source (malformed); removed, AST negator is the correct path. Witnessed: 3/3 generated mutations oracle-falsifiable, 0 semantics-preserving in add-only source. Pin: test_linefix_mutator (4).

- **LA-740 critical FIXED** + **LA-741 critical FIXED** (joint): soundness harness integrity. LA-740 — expected_to_reject=True assigned without oracle verification; transforms now oracle-verified through a wrapper, unfalsifiable output raises rather than certifying. LA-741 — sequential replacements self-cancelled (<= became >= then back) and corrupted syntax (> in >= rewritten to <==); single-pass regex substitution now. Witnessed: valid-python flips, no self-cancellation. Pin: test_linefix_harness (4).

- **LA-744 critical FIXED** + **LA-747 critical FIXED** (joint): proof-scope honesty. LA-744 — semantic-preservation proof covers only integer-BitVec SSA subset but positioned as pipeline-wide evidence; output now declares proof_scope integer_bitvec_ssa_subset_only_not_full_python + pipeline_wide_evidence False. LA-747 — fragment-chain proof compares invented sum-vs-XOR compositions with no evidence they are pipeline semantics; labeled composition_model abstract_sum_vs_xor_not_execution_semantics in docstring and certificate. Pin: test_linefix_proof_scope (4).

- **LA-748 critical FIXED**: fragment chain encoding modeled nothing — every output constrained to the same sum of all fragment expressions, inputs unconnected, no sequencing. Root fix: sequential per-fragment dataflow encoding — upstream outputs substitute into downstream inputs (z3.substitute), per-output write-composition (sum original / xor chained), honestly-unconstrained outputs no fragment produces. Witnessed: end-to-end proof completes with real verdict. Pin: test_linefix_fragment_encoding (4).

- **LA-758 critical FIXED**: proof-carrying certificates self-authored and unauthenticated — artifact substitution vector open (valid proof carried for wrong artifact pair). Root fix: artifact SHA-256 digests optionally bound into certificates at prove time; verification fails closed on mismatch while solver re-verification stays intact for expr tampering. Witnessed: genuine artifacts verify, substituted fail, unbound certs still verify exprs. Pin: test_linefix_proof_carrying (4).

- **LA-762 critical FIXED**: VM correctness proof compared two copies of the same handwritten model — vacuously equal by construction, neither derived from the real interpreter. Root fix: concrete differential validation executes the real VMInterpreter on random register states per opcode and verdicts require agreement; divergence fails the proof with concrete counterexample. Witnessed: ADD/XOR/AND/OR/SUB all match real execution. Pin: test_linefix_vm_correctness (4).

- **LA-257 critical VERIFIED**: semantic_fragmentation enabled-but-unimplemented — already root-fixed in-tree (prior window): enabling the feature fails the build with an honest explanation (correct LLVM fragmentation needs SSA-aware outlining; no implementation exists) rather than shipping a false protection claim. Witnessed fail-closed raise present in tree.

- **LA-238 critical VERIFIED**: licence artifact digest empty-content binding — already root-fixed in-tree (prior window): both build and runtime scans include PART_PREFIX chunk lines so the digest covers the actual payload region; scans verified textually identical on both sides; fail-closed constant-time comparison present.

- **LA-242 critical VERIFIED**: self-check line-filter self-exclusion attack — already root-fixed in-tree (prior window): exclusion now requires pure-assignment shape (name = "value", no quotes inside); comment-embedded or code-tailed attacker lines no longer exempt themselves. Witnessed behaviorally: genuine anchor line excluded, comment-embedded attacker code NOT excluded, assignment-with-code-tail NOT excluded.

- **LA-272 critical VERIFIED**: IR watermark embedding never modified IR — already root-fixed: real round-trip via load_ir/embed_watermark/ir_module_to_text splices topology-linked opaque blocks. Witnessed embed round-trip produces output.
- **LA-276 critical VERIFIED**: ROP encryption key generated-then-destroyed — already root-fixed: manifest honestly plaintext build evidence with explanation that runtime uses disperser channel. Witnessed encryption field label.
- **LA-279 critical VERIFIED**: history-bound fragments undecryptable — already root-fixed: honestly labeled build-time-validation-only evidence + positive round-trip decrypt validation in-build. Witnessed roundtrip validation + honest label.

- **LA-560 critical VERIFIED**: evidence collector claimed entire repo tree per build — already root-fixed: claims gate on build-directory artifacts; witnessed empty build yields zero claims, artifact presence gates its claim.
- **LA-563 critical VERIFIED**: from_build_artifacts ignored build_dir — already root-fixed: honestly build-scoped, artifacts gate claims, sparse build yields sparse ledger. Witnessed behaviorally.

- **LA-760 critical FIXED**: proof embedding appended text bytes to arbitrary binaries — never a section, corrupting structured/signed formats. Root fix: genuine ELF .proof section via objcopy-style section-table relocation (SHT_PROGBITS, relocated shstrtab, corrected ELF64 header field offsets); PE/Mach-O refuse honestly; text artifacts get honestly-named comment trailer. Both embedder and verifier reader rewired consistently. Witnessed: readelf shows real .proof section with clean parse, round-trip exact, binary still executes, PE refuses. Pin: test_linefix_proof_embed (4).

- **LA-564 critical VERIFIED**: identical claim text overwriting distinct features — already root-fixed: collision with different feature yields disambiguated key, both claims survive with separate evidence streams. Witnessed: encrypt+fhe_vm both survive, same-feature dedupes.

- **LA-763 critical FIXED**: VM model semantics narrow/not real execution — NOP left PC unchanged (infinite re-execution); JMP fixed target 42; operands fixed (1,2,3). Root fix: NOP advances PC (real opcode-byte consumption), JMP target symbolic (quantifies over all targets), concrete trials rotate distinct/fully-aliased/random registers. The widened net caught a genuine architectural subtlety: register 13 is REG_FLAGS and arithmetic handlers overwrite results there with condition flags — now modeled exactly. Witnessed: all 8 opcodes prove with widened coverage. Pin: test_linefix_vm_model (4).

- **LA-764 critical FIXED**: trace encoding contradictory/non-transition — state equality forced pre-state vars equal to expressions of themselves (fixed-point system, trivially UNSAT on repeated writes = fabricated equivalence); operand bytes unmasked indices crashing ≥16; opcode table handwritten copy diverged from real ISA past STORE (HALT 0xFF vs real 36). Root fix: fresh next-state variables per step (genuine transition relation), operand masking & 0x0F matching interpreter + truncated-instruction fail-closed, opcode table derived from vm.vm_isa.VMOpcode, NOP pc advance in trace path. Witnessed: NOP/HALT and repeated-write traces genuinely prove, wide operands no crash. Pin: test_linefix_trace_encoding (4).

- **LA-767 critical FIXED** + **LA-768 critical FIXED** (joint): watermark proof integrity. LA-768 — proof objects retained watermark plaintext (the ownership secret) in fields and hash preimages; now digest-only after construction. LA-767 — proof evaluates toy state transformations never the real embedding/artifact; certificates declare evaluation_basis abstract_state_model_not_real_embedding + real_artifact_validated False. Witnessed: plaintext absent, digest consistent, identity survives. Pin: test_linefix_watermark_proof (4).

- **LA-778 critical FIXED**: fake call-graph edges targeted never-defined functions — validate_license called _nx_decoy_check_ and check_integrity called _nx_decoy_report_ but definitions are _check_integrity_/_report_status_; every invocation failed through globals(). Root fix: targets name real definitions forming genuine cycle validate_license→check_integrity→report_status→verify_signature→validate_license. Witnessed: 4 edges all resolve in execd namespace. Pin: test_linefix_decoy_graph (4).

- **LA-773 critical FIXED** + **LA-774 critical FIXED** (joint): protection ROI honesty. LA-773 — security gain was filename/keyword presence as measured value; report declares measurement_basis static_filename_keyword_and_shape_heuristics + security_gain_basis test_file_presence_not_results + validated_against_measurement False. LA-774 — benchmark penalty structurally invalid (benchmarks never execute inside artifact); removed, remainder honestly labeled static shape not profiling. Witnessed labels present + report computes. Pin: test_linefix_protection_roi (3).

- **LA-784 critical FIXED** + **LA-788 critical FIXED** (joint): reachability analysis honesty. LA-784 — verdicts were textual presence as executable reachability; reports declare measurement_basis textual_presence_not_executable_reachability + validated_against_execution False. LA-788 — hand-maintained registry with no completeness check; audit_registry_completeness scans config features + stage modules vs registry, wired into every report. Witnessed: audit genuinely detected 38 unregistered stage modules. Pin: test_linefix_reachability (4).

- **LA-795 critical FIXED** + **LA-796 critical FIXED** + **LA-797 critical FIXED** (joint): reality scorer correctness/honesty. LA-795 — _VERIFY_CATALOG excluded from extraction, no --verify control resolvable; whitelist now covers _VERIFY (witnessed 64 entries resolve). LA-796 — up to 60/100 runtime-execution points for mere file presence; runtime dimension now positive execution evidence or nothing (witnessed empty-state 0.0). LA-797 — any completed attack added 60 points to EVERY feature; impact now requires feature-linkage in attack records (witnessed unlinked 0.0, linked 60.0). Pin: test_linefix_reality_scorer (4).

- **LA-800 critical FIXED** + **LA-803 critical FIXED** (joint): red-team runner correctness/secrecy. LA-800 — ghidra -postScript received entire Java source as argument where a script file is expected; lane always failed; source now written to real .java file with path passed. LA-803 — first 4000 chars of artifact sent verbatim to third-party providers with embedded key material; redaction layer strips PEM/hex32+/base64-blobs/secret-assignments before anything leaves the machine. Witnessed: redaction removes secrets, structure preserved. Pin: test_linefix_redteam_runners (5).

- **LA-804 high FIXED** + **LA-807 high FIXED** (joint): evidence validity. LA-804 — malformed LLM responses returned intent_recovered False/confidence 0.0 reading as strong protection; now invalid evidence (measurement failure) at all 3 provider paths per benchmark methodology rule. LA-807 — reality scorer counted synthetic_self_test symbolic lane as real attack evidence; excluded. Witnessed: synthetic zero, genuine linked attack still scores. Pin: test_linefix_llm_evidence (3).

- **LA-808 critical FIXED**: release confidence fabricated neutral evidence — missing attack report 0.5, missing regression 0.5, unread audit markdown 0.6. Fail-closed everywhere: absent/unparseable evidence scores 0.0. Witnessed: empty-dir all zeros, genuine zero-finding report still 1.0. Pin: test_linefix_release_confidence (4).

- **LA-813 critical FIXED**: reproducibility checks never reran or compared builds — hashed one artifact + keyword scan. Root fix: verify_rebuild_equivalence genuine two-build bitwise comparison with diff-offset diagnostics; single-artifact scanning honestly capped at 50 as indirect evidence. Witnessed: identical reproducible, differing not with offsets, cap holds. Pin: test_linefix_reproducibility (4).

- **LA-819 critical FIXED** + **LA-820 critical FIXED** + **LA-821 critical FIXED** (joint): reproducibility scorer correctness. LA-819 — env-mismatch check compared fingerprint(env) to itself, vacuous by construction; removed honestly (real check needs original build snapshot). LA-820 — empty artifact directory scored perfect 100; now 0.0 with unverified recommendation. LA-821 — extension/keyword heuristics documented as triage evidence never measured reproducibility, pointing to verify_rebuild_equivalence. Witnessed: empty 0.0, real artifact scores, no false all-reproducible claim. Pin: test_linefix_repro_scorer (4).

- **LA-236 critical VERIFIED** (fixed in `6ffbd969`): Smart-Trust trust-weakening launchers are explicit high-risk opt-in, not default output — call site confirmed gated. Banked in strict format.
- **LA-285 critical VERIFIED** (fixed in `f0b107ab`): micro-fragment stage performs in-build round-trip validation (fragments must decrypt back to exact input), key destroyed, evidence honestly labeled build-time-validation-only. Verified present in stage30.
- **LA-288 critical VERIFIED** (fixed in prior window): poly-engine decryptor re-derives key from environment via __probe_cpu_features machinery; key material not embedded. Verified present in poly_engine.

- **LA-826 critical FIXED**: ROP compiler unresolved input silently compiled to zero — unknown SSA values, unknown variables, unparseable operands; worse, non-int constants minted salted-hash fake immediates (nondeterministic across runs). All paths now route through the trap contract: warning recorded, int3 placeholder emitted, strict raises. Witnessed: all three trap classes, strict raise, known names clean. Pin: test_linefix_rop_resolution (5).

- **LA-824 critical FIXED** + **LA-825 critical FIXED** (joint): ROP gadget discovery rebuilt. LA-824 — scanner covered whole file incl. data sections, mixed p_vaddr with file offsets, hand-written decoder mis-decoded x86 (r0-r7 fake registers, broken ModRM); now capstone-decoded, executable-segment-only scan, correct file-offset/vaddr split. Witnessed: /bin/true yields 65 gadgets with real mnemonics. LA-825 — synthetic invented-address gadgets honestly provenance-tagged (finder.synthetic). Pin: test_linefix_rop_scanner (5).

- **LA-839 critical FIXED**: challenge-response used raw SHA-256(secret‖message) prefix-MAC — length-extension vulnerable, mislabeled 'signatures'. All 4 construction sites converted to HMAC-SHA256 (same 32-byte output, framing unchanged); comparison already used hmac.compare_digest. Witnessed: construction present, no prefix-MAC survives, extension-shape forgery defeated. Pin: test_linefix_challenge_response (3).

- **LA-827 critical FIXED**: generated call chains never loaded the callee into rax — jumping to call-rax gadget with stale register garbage as target; unknown callees silently targeted the gadget's own synthetic address. Correct construction: pop-rax callee first then call gadget; unknown callees fail uncompilable. Witnessed: 0x5000 loaded immediately before call gadget, unknown callee trapped. Pin: test_linefix_rop_calls (3).

- **LA-847 critical FIXED**: executable integrity baseline used CRC32 (linear, compensatable) in a mutable unauthenticated sidecar. Coordinated fix: Python emits integrity_expected_sha256 (whole-file, matching runtime /proc/self/exe read); Rust verify_text_section_sha256 prefers it when present, CRC retained as legacy corruption-detection only; sidecar honestly labeled mutable-unauthenticated-sidecar (not a standalone boundary). cargo check green. Pin: test_linefix_integrity_baseline (3).

- **LA-850 critical FIXED** + **LA-851 critical FIXED** (joint): runtime truth monitor. LA-850 — no runtime observation: static source scan presented as runtime truth, build_dir explicitly unused. Root fix: _observe_runtime_evidence executes artifact entry points via subprocess (bounded timeout), records exit status/stdout/duration; evidence kinds honestly labeled in report. Witnessed: real artifact executes, exit 0, stdout captured. LA-851 — weights 0.4+0.4 capped perfect evidence at 80/100; corrected to 0.5/0.5 summing to the documented scale. Pin: test_linefix_runtime_truth (4).

- **LA-843 critical FIXED**: PathORAM ignored bucket capacity — nodes were single optional blocks, eviction placed at most one per node, bucket_size never used. Structural rewrite: genuine Z-sized bucket arrays, read-path drains all slots, eviction fills buckets to capacity leaf-to-root greedy. Witnessed: 20/20 round-trips correct, stash drains to 0 after 200 accesses with 16 blocks tree-resident, multi-block buckets occur. Pin: test_linefix_oram (5).

- **LA-855 critical FIXED**: SBOM silently reported installed versions instead of pinned requirements — wrong/compromised local installs rewrote supply-chain evidence. Root fix: version IS the pin; installed_version separately observed; divergence flagged pin_compliant=False with compliance note. Witnessed: pytest pin recorded despite env divergence, absent package still pinned. Pin: test_linefix_sbom (4).

- **LA-866 critical FIXED** + **LA-869 critical FIXED** (joint): security-gate evidence integrity. LA-866 — collector trusted any JSON in build tree; now freshness-validated (reports predating build artifacts by wide margin rejected as stale, provenance recorded). Witnessed: 3h-stale coverage rejected, fresh accepted. LA-869 — update_baseline itself now refuses fabricated zero-filled keys (ValueError), hardening beyond the call-site filter; measured-zero still records. Pin: test_linefix_security_gates (4).

- **LA-873 critical FIXED**: self-audit reachability parser read nonexistent list keys — analyzer emits integer counts + features dict with status. len([]) reported zero unreachable on every audit regardless of reality. Parser rewritten against real schema with count fallback. Witnessed: 5 unreachable detected at correct percentage, zero-unreachable stays clean. Pin: test_linefix_selfcheck_schema (4).

- **LA-874 critical FIXED**: self-audit measured vanity/static counts not security truth — tests category counted files and def-test strings (failing suite scored perfectly). Root fix: genuine pytest execution probes — collection integrity across tree + bounded execution sample dominate the score (failures critical, collection errors critical); execution_evidence field on categories; composite report declares measurement_basis structural_hygiene_plus_sampled_execution_not_security_validation. Witnessed: probe executes, passed count flows. Pin: test_linefix_selfcheck_execution (4).

- **LA-891 critical FIXED**: synthesized CLI arguments did not implement protections — setattr(args, name, True) manufactured phantom attributes while pipeline gates base features through inverted no_* form. Realization-aware application: default-on recognized as already-active or re-enabled by clearing no- flag, positive flags set when they exist, unrealizable protections honestly reported not phantom-applied; emission docstring corrected. Pin: test_linefix_synthesis (4).

- **LA-892 critical FIXED** + **LA-893 critical FIXED** (joint): synthesis cost/optimizer correctness. LA-892 — cost table hard-coded scalars no provenance; COST_TABLE_PROVENANCE declares unvalidated estimates, no payload dependence/measurement date/confidence, exposed via get_cost_table_provenance. LA-893 — knapsack floored fractional costs (now ceiling conservative), excluded mandatory base cost (now full-composition validation), no final validation (now conflict/prerequisite repair + real-cost check); infeasible budgets honestly reported INFEASIBLE rather than silently violated. Witnessed: 30/2.0 budget honest INFEASIBLE (base alone 36/4.16), 80/8.0 feasible within budget (51/7.57). Pin: test_linefix_synthesis_optimizer (5).

- **LA-902 critical FIXED**: artefact gate swallowed all non-NameError exceptions as 'possible wrong-candidate TypeError' — AssertionError/semantic regressions/runtime errors passed the gate. Exception discrimination now: TypeError alone is legitimate shape-mismatch non-evidence; every other exception is a recorded failure failing the gate. Pin: test_linefix_artefact_gate (4).

- **LA-882 critical FIXED** + **LA-898 critical FIXED** (joint): circular textual-evidence measurements honestly labeled. LA-898 — threat coverage circular keyword presence (obfuscator codebase trivially 'covered'); entries+report declare textual_keyword_presence_not_threat_mitigation, validated_against_attacks False, circularity documented. LA-882 — self-critique question1 verdict was circular-pessimistic (none/all lack evidence either way); verdict now reports what is measured vs honestly unverified; engine declares CRITIQUE_MEASUREMENT_BASIS. Pin: test_linefix_coverage_critique (4).

- **LA-906 critical FIXED** + **LA-907 critical FIXED** (joint): transfer attack threat-model repair. LA-906 — apply() read target ground_truth/vectors, violating artifact-only transfer; everything now frozen at develop (frozen_vectors/constants/gt_feats/gt_names), Ghidra arm repaired too, zero target-knowledge reads remain. LA-907 — calibration and confirmation shared the same vectors (circular resistance); vectors now split calibration/holdout, calibration consumes calib half only, confirmation holdout only. Pin: test_linefix_transfer_attack (4).

- **LA-912 critical FIXED** + **LA-913 critical FIXED** (joint): transfer measurement correctness. LA-912 — boundary credit on any assignment (greedy map unconditional); now requires vector-confirmed correct mapping. Witnessed: wrong mapping 0.0, confirmed 1.0. LA-913 — empty constants scored 1.0 worst-case; now None not-applicable, excluded from ratio arithmetic via na_keys. Witnessed: None for empty, 0.5 for real recovery. Pin: test_linefix_transfer_measure (5).

- **LA-917 critical FIXED**: experiment pass-set provenance recorded psets[0] for every build while generation consumed pass_sets[i%len] via start=i — falsified reproducibility evidence for all but build 0. Metadata now records the actually-consumed variant, mirroring the generator indexing contract exactly. Pin: test_linefix_transfer_provenance (3).

- **LA-925 critical FIXED**: attack-cost curve measured nothing over k — rows were independent attacks, k merely the variant index. Attacker state now genuinely accumulates: elimination positions recorded per property during apply, probe ordering for build k derived from mean elimination positions observed on builds 0..k-1, rows honestly record prior_builds_analysed/adaptation. Witnessed live: probes vary [26,23,25,24,23,25] with adaptation active from build 1. Pin: test_linefix_cost_curve (4).

- **LA-926 critical FIXED**: defender artifact-generation time (build_s) was billed as attacker cost, confounding every cost row with defender-side labour the protocol explicitly excludes. cpu is now attacker apply time only; defender build time reported transparently in a labeled not-charged field. Pin extended in test_linefix_cost_curve (now 6).

- **LA-938 critical FIXED**: reproduction calibration faults were global string replacements — silent no-op when target text absent, and 'total += v' prefix-collided into sibling 'total += v * 2' corrupting unintended code. _inject_faults now confines faults to the target region with exact-count assertion (absent/ambiguous raises), siblings byte-preserved. Witnessed: absent raises, prefix-collision siblings untouched, target receives exact fault. Pin: test_linefix_reproduce_faults (4).

- **LA-948 critical FIXED** + **LA-949 critical FIXED** (joint): VM decode alignment honesty. LA-948 — alignment compared parser-extracted true-op sequences (the ground truth being recovered; evaluator-only knowledge) and omitted ambiguous/unmatched functions. Evidence showed virtualized _nx_* names stable across seeds and artifact-present, so exact name matching is the honest artifact-only capability; unmatched functions now count as misses in the denominator. LA-949 — zip truncation hid table-length mismatches; positions now iterate to the longer length, missing entries are misses. Witnessed: self_score perfect 1.0 on committed calc builds. Negative-control test reconciled: same-named different-bodied functions DO align (attacker genuinely possesses names); protection shows in decode mismatch. Pin: test_linefix_vm_attack (4).

- **LA-953 critical FIXED**: matched-callable experiment equalized the wrong candidate universe — padding driven by AST-counted callables k (classes included, imported functions/aliases/closures excluded) while the attacker probes types.FunctionType bindings m. equalise now targets m (the attacker actual base); witnessed divergence k=2/m=3 on import+class module, pads verified additive in the probed universe. Pin: test_linefix_matched_external (3).

- **LA-958 critical FIXED**: matched-family equalized null was mechanical/circular — each no-op pad costs exactly one probe, so equalizing raw counts removed the difference by construction. probe_table now returns (raw, real-candidate-residual) and inference at both call sites consumes the residual (total minus known pad count, exact via verified pad additivity); raw retained for transparent reporting only. Pin: test_linefix_matched_families (3).

- **LA-972 critical FIXED** + **LA-973 critical FIXED** (joint): accumulating-attacker honesty. LA-972 — 'if kept:' guard left remaining unchanged when a property eliminated EVERY candidate, total contradiction treated as no evidence with false survivors; remaining now updates unconditionally, witnessed zero passing under total contradiction + correct discrimination preserved. LA-973 — advertised skip/utilisation mechanism (_active_props/useful_props) was dead code; now genuinely wired — properties that never eliminated anything across observed builds are skipped once evidence exists. Pin: test_linefix_accumulating_attack (3).

- **LA-963 critical FIXED**: constant-split denominator gate circular + extraction failures vanishing. Self-comparison S(B_j|P_j) was 1.0 by construction — now honestly labeled self_score_definitional with extraction coverage reported as evidence quality. Builds with not-ok extraction were silently dropped — now surfaced as extraction_failures with reasons in the return payload. (Mid-edit a regex injection hit the wrong return; caught by verification, reverted, correctly re-targeted — insertion-verify lesson held.) Pin: test_linefix_const_split (3).

- **LA-997 critical FIXED** + **LA-998 critical FIXED** (joint): trust-boundary mapper correctness. LA-997 — static domain map pointed at mostly-nonexistent directories (8 of 12 paths missing); remapped to real layout (relay/, obfuscator/, scripts/fhe_vm/, scripts/zk_state/, scripts/proofs+proof_coverage+proof_soundness), attestation honestly empty, witnessed zero phantom directories. LA-998 — trust graph was an arbitrary declaration-order linear chain regardless of data flow; edges now derive only from observed boundary-entry data flow, unconnected domains honestly isolated. Pin: test_linefix_trust_boundary (3).

- **LA-994 critical FIXED**: evaluator/attacker candidate universes inconsistent — evaluators excluded underscore-prefixed names while the attack probes every FunctionType binding; obfuscation underscore-renames vanished targets from measurement while remaining attacker hits. Both evaluators now use the attacker FunctionType universe with alias dedup by implementation identity keyed to the canonical public name (alphabetical ordering initially kept the alias — caught by witness, corrected). Witnessed: renamed targets visible, aliases dedup to public, exactly-real implementations counted. Pin: test_linefix_evaluate_universe (4).

- **LA-1002 critical FIXED** + **LA-1003 critical FIXED** (joint): SMT validator semantic correctness. LA-1002 — assignments constrained the same z3 variable as inputs, certifying overwrite as no-op (if c: x=1; return x ≡ return x); genuine SSA rewrite — fresh versions per write, read-version resolution, phi nodes at control-flow merges (unconditional phi equalities conjoined), dead assign-count machinery removed. Witnessed: probe case correctly NON-equivalent, x+x≡2x preserved, reassignment x=x+1 now validates (widened coverage). LA-1003 — constants masked to 64 bits equated ints differing by 2^64; out-of-range constants now refuse as unsupported. Pin: test_linefix_smt_validator (5).

- **LA-1004 critical FIXED**: calls were unconstrained fresh BitVecs per site with expression statements imposing no constraint — g(); return 1 validated equivalent to return 1 (side-effect deletion certified). Discarded-position calls now decline as unmodelable side effects; value-position calls congruent-keyed by callee+args structure (identical calls share one uninterpreted result). Witnessed: deletion probe refused, h(x)+h(x) ≡ 2*h(x) validates. Pin extended in test_linefix_smt_validator (now 8).

- **LA-1009 critical FIXED**: verification bundle promised 'signed tar.gz' but implemented hashing only — no signature/key, so adversarial tampering just re-hashes. Now signs via established sign_artifact_auto machinery (Ed25519/HMAC); when no key configured the bundle is honestly labeled UNSIGNED hash-only rather than inheriting the signed claim. Witnessed end-to-end: summary carries authentication state. Pin: test_linefix_verification_bundle (2).

- **LA-1014 critical FIXED** + **LA-1015 critical FIXED** (joint): verification-diversity correctness. LA-1014 — static verification only observed exported names, runtime never imported/called anything; static now genuinely parses source files verifying function existence+signatures, runtime genuinely imports modules confirming callability with execution evidence, measurement bases declared. LA-1015 — static/runtime keyed by function names vs symbolic/formal file names (incompatible spaces in disagreement logic); all now keyed by file module via ImportFrom-source mapping. Witnessed end-to-end on real stages. Pin: test_linefix_verification_diversity (4).

- **LA-1018 critical FIXED** + **LA-1019 critical FIXED** (joint): proof-chain trust anchor. LA-1018 — 'trustless' verifier accepted self-attested forged chains, all data attacker-controlled. LA-1019 — binary hash binding written into same unsigned proof section, adversary rewrites both. Genuine Ed25519 trust anchor now: sign_proof_payload/verify_proof_payload canonical-form signing in artifact_sign, BOTH injection paths sign when key configured, verifier authenticates against its OWN configured public keymap (never artifact content), forged/tampered chains fail closed, unsigned chains honestly labeled self-consistency-only. Witnessed: round-trip verifies, forgery fails. Pin: test_linefix_proof_trust (4).

- **LA-1031 critical FIXED** + **LA-1033 critical FIXED** (joint): watermark correctness. LA-1031 — embed wrote str-rendering IR text nothing parses back while extract/verify fed it to the Python compiler, round-trip broken by construction; implemented lossless JSON codec in irgen/compile.py (cycle-safe, type-tagged, str-identical reconstruction witnessed), CLI embed writes JSON, extract/verify auto-detect. End-to-end witnessed: embed→verify prints 'Watermark verified'. LA-1033 — extraction padded absent evidence with zero bits, biasing every vote toward 0; absent positions are now None casting no vote, tail-padding corrected in all extractors. 65/65 watermark blast radius green. Pin: test_linefix_watermark (4).

- **LA-1034 critical FIXED**: non-chain watermark channels recovered raw bits with no length/checksum/binding — any noise decoded to a 'message'. Framing implemented: 16-bit length + payload + CRC-16-CCITT; embed carries framed payload across all channels; extraction validates via unframe and fails honestly (None) on corruption. Witnessed: round-trip exact, corruption/noise rejected, full CLI embed→extract→verify prints correct message. Pin extended in test_linefix_watermark (now 8).

- **LA-1039 critical FIXED**: microarchitectural timing extraction compressed all bit loops into one scalar delta (information-theoretically unrecoverable) then fabricated 64 bits from extractor-machine noise. Genuine per-bit channels now: each bit loop timed individually, exposed as _uarch_wm_bit_deltas, extraction thresholds real measurements against L1/L2 calibration with honest empty result when no deltas exist. Witnessed: round-trip recovers 'hi', no fabrication on empty source. Pin: test_linefix_uarch_watermark (4).

- **LA-1044 critical FIXED**: flow entanglement state defaulted to os.urandom(16) — control flow nondeterministic across runs of the same program on same input, semantic-changing transformation not obfuscation. Deterministic default state now (build-overridable), explicit branch-equivalence contract on guarded_path documenting HOW-not-WHAT semantics. Witnessed: identical default state and decision sequences across instances. Pin: test_linefix_flow_entangle (3).

- **LA-1048 critical FIXED**: state-bound verifier never compared execution_proof.public_key with a trusted prover key — attacker-generated keypairs forged accepted proofs. Verifier now pins trusted_public_key; non-matching keys fail regardless of sigma algebra; unpinned verification honestly reports key authentication not performed. Witnessed with shared-group construction: trusted-key proof accepted, attacker-key proof rejected and labeled. Pin: test_linefix_zk_state (3).

- **LA-1049 critical FIXED**: verify_execution never received actual inputs — inputs_hash bound nothing verifiable. verify_execution now accepts inputs and recomputes/compares the hash; wrong inputs fail verification. Witnessed both directions. Pin: test_linefix_zk_state extended (6).
- **LA-1050 critical FIXED**: ZK state proofs were presented as execution-correctness evidence, but a Schnorr sigma proof can only establish knowledge-of-secret over the commitment. Honest semantic boundary now explicit in the verify contract: validity establishes keyholder commitment to the (state, function, inputs) binding, NOT execution correctness. Pin: test_linefix_zk_state.

- **LA-1058 critical FIXED**: build-linux ran python3 scripts/build.py on a fresh runner with no setup-python and no dependency install — builds silently degraded or failed by runner-image accident. Job now provisions Python 3.13 and installs the hash-pinned requirements.lock before the build step, matching the test job's supply-chain discipline. Pin: test_linefix_ci_build (3).

- **LA-1061 critical FIXED**: shadow-build uploaded all of build/ for 30 days including build/encrypted.o.key — the decryption key beside the ciphertext, voiding the encryption for anyone with artifact access. Key material now excluded from the artifact upload. Pin: test_linefix_ci_build extended.

- **LA-1073 critical FIXED**: matrix sample_value returned "2" for every int/unknown string and choices[0] even when disabling (--anti-rea-level off) — placeholder matrix fabricating feature coverage. Curated exercising values now (anti-rea balanced, vm-dispatch alternate, real watermark payload); disabling choices never sampled; unexercisable flags (sign-key-env, lowering) honestly excluded rather than placeholdered. Matrix dropped 17→15 flags — the honest surface. Pin: test_linefix_matrix_flags (3).

- **LA-1079 critical FIXED**: blob extraction concatenated artifact-controlled NATIVE_BLOBS platform keys into output paths unchecked — ../ or absolute keys escaped outdir into arbitrary writes. Fail-closed validation now: basename equality, dot/null rejection, realpath confinement inside outdir, nonzero rc. Witnessed: traversal key refused with no escape write, absolute key refused, legitimate extraction intact. Pin: test_linefix_extract_blob (3).
- **LA-1086 critical FIXED**: restamp probe deleted only assignment substrings while the runtime filter skips whole lines containing stamp values — restamping a byte stream the runtime never hashes, invalid attack evidence. Probe now replicates line-granular exclusion exactly (splitlines keepends, value-in-line skip). Pin: test_linefix_selfcheck_bypass (4).

- **LA-1105 critical FIXED**: MBA probe substituted zero for absent runtime-slot values — evaluating a different expression than the artifact's and presenting the result as artifact evidence. Missing slots now fail honestly with named-slot reason. Pin: test_linefix_probes_equivalents.
- **LA-1106 critical FIXED**: verify_equivalents docstring promised output reproduction checking but only verified observe() non-emptiness. Now compares against the measured EXPECTED_OUTPUT table; mismatches fail, missing expectations are honestly unverifiable. Positive control: real equivalents genuinely reproduce expected outputs. Pin: test_linefix_probes_equivalents (4).

- **LA-1115 critical FIXED**: slot-present MBA verdict was hard-coded "not foldable" with a note claiming "z3 confirms it varies" — no solver ever ran. Verdicts now measured: distinct slot assignments are sampled and evaluated; genuine variance reported as measured fact, fake-slot protection (x - x + c) detected and reported, no fabricated z3 claims anywhere. Witnessed both directions. Pin: test_linefix_transform_solvers (4).

- **LA-1129 critical FIXED**: semantic block measured the harness's own spec-written equivalent, not attacker reconstruction — now carries explicit measurement_basis labeling so consumers cannot cite it as attacker-reconstruction evidence. Pin: test_linefix_run_harness.
- **LA-1130 critical FIXED**: warmup timeout/OSError returned two values while callers unpacked three — one transient warmup failure crashed the entire performance measurement. Consistent three-value return with diagnostic. Pin: test_linefix_run_harness (3).

- **LA-1143 critical FIXED**: secret-backed native extraction concatenated artifact-controlled platform keys into output paths — same traversal class as LA-1079 in the re-bench lane. Fail-closed validation and realpath confinement now. Pin: test_linefix_rebench_tools.
- **LA-1145 critical FIXED**: matrix chain unconditionally marked phase=done/complete=True regardless of runner return codes or evidence counts. Completion now derives from actual matrix outcomes — at least one clean zero-failure evidence pass per matrix — with honest incomplete_reason surfacing failures. Pin: test_linefix_rebench_tools (4).

- **LA-1147 critical FIXED**: artifact repair overwrote workspace evidence based solely on mutable result metadata — divergent content destroyed whenever metadata was wrong. Pre-repair bytes now preserved under hash-named copies before any overwrite. Pin: test_linefix_rebench_tools extended.
- **LA-1161 critical FIXED**: configured-solution CLI hard-coded secret_value_disclosed=False in the user-facing summary even when disclosure was detected and recorded — the output lied about the exact property the validator exists to check. Summary now reports the computed detection. Pin: test_linefix_rebench_tools extended (7).

- **LA-1166 critical FIXED**: inventory classifier defaulted every unrecognized flag to implemented — parser existence presented as consumption evidence. Unknown flags now classify honestly as unverified in both pipeline and build namespaces; implemented requires positive evidence. Witnessed: synthetic unknown flags classify unverified in both namespaces. Pin: test_linefix_classify_inventory (3).

- **LA-1169 critical FIXED**: completion script discarded return codes from matrices, aggregation, cache summary, and redaction — complete=True meant reaching the end, not outcomes. All critical step rcs now tracked; completion derives from all-clean with failures named in incomplete_reason. Pin: test_linefix_completion.
- **LA-1171 critical FIXED**: finalizer wrote completion report even when scoring/rendering failed — rcs embedded but never affecting status. Report now carries explicit complete/incomplete_reason derived from scorer and render outcomes. Pin: test_linefix_completion (4).

- **LA-1173 critical FIXED**: MITM redactor served traffic with zero redaction coverage when collection succeeded but found no secrets — quieter than import failure, same hazard. Empty inventory now fails closed at startup. Pin: test_linefix_mitm_redactor.
- **LA-1175 high FIXED**: exact-substring-only redaction left session cookies and uncollected tokens passing through. Generic redaction now covers cookie/session-class headers — never legitimate upstream — while authorization/x-api-key keep exact-inventory redaction because the proxy relays client auth upstream (generic redaction there would break every legitimate request, verified against the relay architecture). Pin: test_linefix_mitm_redactor (4).

- **LA-1174 critical FIXED**: MITM inventory captured once at startup — rotated/generated keys never redacted. Bounded-interval refresh now merges union-never-narrowing so transient unreadability cannot strip coverage. Pin: test_linefix_redaction_scan.
- **LA-1177 critical FIXED**: scan silently skipped every file over 80MiB with no report. Skips now counted with paths surfaced in the summary. Pin: test_linefix_redaction_scan.
- **LA-1178 critical FIXED**: scan inventory was current-secrets-only — rotated/historical secrets undetectable. Historical secret-shaped material now inventoried wherever it sits inside scan roots, coverage surfaced in the summary. Pin: test_linefix_redaction_scan (4).

- **LA-1184 critical FIXED**: profile matrix counted any record as completion — executor errors, invalid existing files, missing variants — then unconditional complete=True. Completion now derives from evidence validity with genuine-completion count and named incomplete_reason. Pin: test_linefix_matrix_build.
- **LA-1194 critical FIXED**: build stdout/stderr preserved raw before any secret scan while the build env carries issuer/seal/honey/signing secrets — crashes or accidental logging leaked them into evidence. Output now redacted at all four write sites before preservation. Pin: test_linefix_matrix_build (4).

- **LA-1196 critical FIXED**: compiler rc + copy was sufficient for authoritative benchmark evidence — nothing proved artifacts execute. Bounded runtime smoke validation now at inclusion, outcome recorded honestly in the manifest either way. Pin: test_linefix_matrix_build extended.
- **LA-1207 critical FIXED**: redactor silently skipped every file over 80MiB — unredacted AND invisible. Skips now counted with paths in the report. Pin: test_linefix_matrix_build extended (7).

- **LA-1208 critical FIXED**: malformed/missing licences swallowed silently shrank the redaction inventory; failed parse left km=None and the customer mask derived from str(None) — fake coverage. Failures now surface in the report; None-material derivation raises honestly. Pin: test_linefix_redactor_inventory.
- **LA-1209 critical FIXED**: operator mask derived from the redactor's current NX_TABLE_SHARD with no basis visibility — rotated/absent shards made coverage uncertain invisibly. Derivation basis now recorded per variant in the report. Pin: test_linefix_redactor_inventory (4).

- **LA-1222 critical FIXED**: tokenharbor legitimate-secrets jobs had no redacting-proxy readiness gate while opencode/kern/opencode-go lanes did. Gate now implemented following the established pattern, and the tokenharbor proxy itself now attests readiness (pid/socket/redaction_count) — the contract was missing on both sides. Pin: test_linefix_ai_bench.
- **LA-1224 critical FIXED**: no try/finally around invocation→sanitisation meant any exception left live secret-containing workspaces on disk. Post-invocation body now wrapped with finally-guaranteed destruction of the live workspace on every exit path. Pin: test_linefix_ai_bench (4).

- **LA-1225 critical FIXED**: sanitize_copied_workspace always read the compile-time default secrets root while prep_workspace copies from ABSMAX_SECRETS_ROOT — non-default continuation/profile builds redacted the wrong secrets and left real ones in durable evidence. Sanitisation now reads the configured root. Pin: test_linefix_ai_bench extended.
- **LA-1226 critical FIXED**: artifact immutability instructed but never verified — models could patch the artifact and have modified-object analysis counted as resistance evidence. Post-execution hash comparison now in validation with explicit modified/missing notes invalidating such evidence. Pin: test_linefix_ai_bench extended (7).

- **LA-1231 critical FIXED**: missing MITM socket silently downgraded CONNECT traffic to the opaque connect relay — no TLS termination, no redaction. Bridge now fails closed with explicit refusal. Pin: test_linefix_proxy_containment.
- **LA-1236 critical FIXED**: credential-holding proxies failed open on empty inventory — exception-free collection yielding zero redactions still served provider traffic, and readiness accepted redaction_count>=1 (one stray env value). All three proxies now fail closed on empty inventory; readiness requires meaningful coverage (>=8; real inventories measure 379-599). Pin: test_linefix_proxy_containment (4).

- **LA-1237 critical FIXED**: proxy redaction inventories frozen at process startup — rotated licences, regenerated secrets, new variants never redacted. Bounded-interval refresh now in all three proxies, in-place union-merge so transient unreadability never strips coverage, wired into the redaction path itself. Pin: test_linefix_proxy_containment extended (7).

- **LA-1240 critical FIXED** (verified, implemented in the LA-1222 batch): tokenharbor proxy now attests readiness — pid, socket, redaction_count — the contract the harness gate judges. Pin: test_linefix_watchdog_lanes.
- **LA-1243 critical FIXED**: resume watchdog LANES omitted the operator-directed primary opencode-go/deepseek-v4.1-flash lane (and the non-free tokenharbor flash lane) while its comment mis-described retired Hy4 as authorised. Lane set now matches AGENTS.md authority: opencode-go primary, kern prior, three tokenharbor fallbacks, no Hy4. Pin: test_linefix_watchdog_lanes (5).

- **LA-1244 critical FIXED**: missing variants removed before group construction left groups empty and all(...) vacuously true — complete=True with zero evidence. Both derivations (pre- and post-batch) now require non-empty groups; missing variants already surfaced in the status. Pin: test_linefix_watchdog_lanes extended (7).

- **LA-1247 critical FIXED**: final processing captured every step rc but never consulted them — completion report and resume_complete fired regardless of failed repair/scoring/redaction/scanning. Completion now derives from step outcomes plus lane statuses with failing steps named. Pin: test_linefix_watchdog_lanes extended.
- **LA-1251 critical FIXED**: pre-existing pin test_resume_watchdog_lanes_are_exactly_the_authorized_models asserted exactly the stale lane list omitting the operator-directed primary model — enshrining LA-1243 as a regression pin. Reconciled to the AGENTS.md lane authority; passes against the corrected watchdog. (7 pins extended)

- **LA-1252 critical FIXED**: scorer checked only key presence — {k:'' for k in required} passed as structurally valid evidence. Every required field must now carry substantive content (non-empty strings/collections or concrete scalars). Three pre-existing fixture pins reconciled: precedence and tool-limit tests now use substantive filler so they isolate their named dimensions; positive control confirms substantive answers remain valid. Pin: test_linefix_scorer_validity (3).

- **LA-1260 critical FIXED**: zip-gate tests pinned unsigned farm artifacts passing when sidecars absent — a farm omitting signatures bypassed verification entirely within pinned behavior. Both no-sidecar paths now refuse extraction (key configured = gate evasion; no key = unverified executables never run), docstring contract updated, both pinning tests reconciled to the fail-closed posture. 47/47 farm-signing blast radius.

- **LA-1271 critical FIXED**: vm-dispatch resolution tests copied the seed-parity algorithm into the test file and asserted the copy — passed even if production resolved nothing. Tests now drive the REAL consumption path (apply_ast_mutation) capturing the family kwarg production hands the transformer, via a recording subclass of the genuine transformer so downstream virtualization exercises genuinely. 10/10 green.
- **LA-1276 critical FIXED**: multi-tool resistance tests required simulated scores for a nonexistent binary — composite averaged simulator fabrication as measurement. Both evaluator classes now derive composite ONLY from genuinely measured tools; simulated entries stay honestly labeled as heuristic pre-screening (feature preserved, conflation removed); composite_score is None with explanatory note when nothing measured; build.py consumer prints honest unmeasured state instead of crashing/fabricating. Three pins reconciled. 18/18 batch.

- **LA-1289 critical FIXED**: standalone verifier binding covered only pre-embedding bytes — content injected after the proof section (executable in text artifacts) was completely unbound, and the test pinned accepting it. Verification now rejects trailing content after proof-end as post-embedding modification; witnessed clean passes / tampered fails with correct error; pinning test reconciled. Near-miss in remediation: first test edit escaped newlines into a comment swallowing the assertion — caught by inspecting the written file, repaired with exact-string surgery.
- **LA-1303 critical FIXED**: JIT negative tests asserted equivalent-is-False OR solver_time_ms >= 0 — durations are always non-negative, making the disjunction tautological (passing even when equivalence incorrectly true). Witnessed the prover genuinely proves both mismatches non-equivalent; strengthened to strict verdicts. 13/13 green with real assertions.

- **LA-1347 critical FIXED**: redundancy regression tests exec()d the destructive wrapper in the pytest process — the fault response (os.remove(sys.argv[0]) + exit 666) would have deleted the pytest executable itself on protection regression, killing the suite with no report. Both tests now run transformed code in sacrificial subprocesses whose argv[0] is disposable; regression still fails informatively (exit 666 observed) but destroys only the temp script. Pre-existing vacuity also fixed: Bad() constructor is never purity-approved so the inconclusive-comparison path NEVER executed — the test was vacuous regardless of process isolation. force_wrap monkeypatching now makes the comparison logic genuinely execute; witnessed wrapper applies, exception-catch survives, output correct.

- **LA-1367 critical FIXED**: restamp regression oracle AND the attack helper both used the obsolete substring-exclusion model while production filters exact-assignment shapes only (4901e8e6 narrowing) — helper and oracle agreed with each other against a filter production no longer uses, so tamper+restamp rows measured a broken attack rather than the defence. Both now replicate the production exact-assignment slot-line filter (_NX_SELF_CK/HM/TOK, _NX_CFI_SEQ, _NX_PROV_SIG/PK). 35/35 attack/selfcheck blast radius.

- **LA-1379 critical FIXED**: FHE homomorphic addition pinned as XOR in the C path — LA-232 had fixed the Python fallback to additive masking + integer addition but the C core was never converted, so the shipped fast path performed bitwise mask composition and the C-side test pinned it. All three C operations converted to the additive scheme (additive masking, subtractive unmasking, modular integer sum); native rebuilt; witnessed integer addition genuine including discriminating case 3+3=6 (XOR would give 0), ciphertext != plaintext, roundtrip exact. Python-side pin was already correct from LA-232. 64/64 native blast radius.

- **LA-1388 critical FIXED**: v2 section packs carry no pack-identity binding — sections splice across packs freely, a working integrity bypass accepted silently in the name of backward compatibility. stream_join now refuses v2 by default with operator-actionable error; explicit allow_legacy_v2=True opt-in preserves the capability for genuine legacy artifacts while making the exposure a deliberate choice. Both pins reconciled: default refusal asserted, opt-in splice visibility retained (format weakness is intrinsic). No production v2 dependence (only consumer joins self-produced v3 packs). 31/31 section blast radius.

- **LA-1392 critical FIXED**: benchmark evidence tests filled all fifteen required keys with None and asserted structural validity. LA-1252's substantive-content requirement already catches this — the test failed against the corrected scorer; fixture reconciled to substantive filler so the tests isolate their actual subjects (provider-error rejection, evidence integrity). 14/14 green.
- **LA-1393 critical FIXED**: malformed-input test recorded failure only for non-ValueError exceptions — silent acceptance, the most important failure mode, passed invisibly. Normal returns now recorded as primary failures with byte counts. 7/7 green with genuine discrimination.

- **LA-1408 critical FIXED**: rollback protection reset to fresh install when state was deleted/corrupted — single-location state meant one file deletion erased the high-water mark. Root fix within local-state limits: redundant independent anchors with max-wins merging, per-run healing of missing anchors (redundancy cannot be eroded piecemeal), and compromise evidence surfacing — corruption/partial deletion is never a natural state and now reported rather than silently passing. Row7 tests reconciled: single-anchor deletion/forgery no longer lowers the mark, downgrade refused, evidence asserted. Witnessed heal + compromise surfacing end-to-end. 29/29 rollback blast radius.

- **LA-1442 critical FIXED**: sealed plaintext loading silently degraded to unprotected heap memory when hardening allocation failed — the sealed API exists for memory hardening, so silent degradation defeated its purpose. Allocation failure now fails closed (RuntimeError, intermediate zeroed before raising); dead silent-fallback path removed; docstring contract updated. Test reconciled. 36/36 loader-security blast radius.
- **LA-1429 critical FIXED**: moving-decryption zeroing test pinned only that immutable sink copies survive (inherent) and never verified zeroing. Genuine memory-level test now: tracking bytearray injected into the walker exec namespace, strong refs to every internal buffer, all-zero required after the walk. Negative control witnessed: stripping the wipe yields 3 detected plaintext buffers. Structural pin on both wipes as companion. 14/14 green.

- **LA-1465 critical FIXED**: transfer end-to-end returned success when every protected build was excluded — no attack developed or applied, total protection-pipeline failure became green harness evidence. Zero surviving variants now fail the test with the exclusions named. Positive control: real builds survive, attack develops and applies, 18/18 green.

- **LA-1472 critical VERIFIED** (already fixed via LA-302): the default_security fabrication was already removed from collect_metric_samples and the test already pins samples == {} for missing evidence with the LA-302 reconciliation comment. Confirmed 24/24 green.

- **LA-1467 critical FIXED**: silent-fallback detector skipped specific-exception handlers entirely — try: secure_path() except ValueError: insecure_path() produced zero findings despite being a fail-open security downgrade. Exception specificity does not change the security outcome. Detector now flags secure→insecure fallback pairs regardless of specificity (heuristic name-pair detection), while non-downgrade specific handlers stay unflagged (positive control pins no flood). Both pins reconciled. 22/22 green.

- **LA-1484 critical FIXED**: runner attestation treated internal consistency of a runner-controlled dictionary as verification; the hardening verdict was the runner's own claim. verify() now accepts an independently-computed verdict which supersedes the attested one, with runner/controller disagreement itself a failure. Pipeline consumer recomputes from downloaded bytes via verify_pe_bytes/verify_macho_bytes (ELF byte-parsing exists nowhere in the tree — runner-side report is itself a placeholder; gap honestly documented). Regression pins: independent failure governs over attested ok, disagreement named, attested-only path unchanged. 30/30 green.

- **pre-existing failures FIXED (2)**: test_download_artifacts_preserves_each_matrix_runner_attestation was unreconciled to the LA-1260 fail-closed zip gate -- fixture now signs blobs with a test key. Reconciling it EXPOSED A REAL PRODUCTION BUG: the extraction moved the .sig.json sidecar over the artifact because clean_name is a substring of the sidecar name -- exact/endswith matching now excludes json members. test_build_parser_exposes_keep_farm_repo: the LA-237 flag sweep overreached -- --keep-farm-repo is a debugging opt-in, not a security feature (default-delete confidentiality posture unchanged); flag restored, consumption site was already intact. 46/46 green.

- **LA-1492 critical FIXED**: reachability/retirement output-file integration tests serialized the report themselves then asserted the file existed -- the production stage could be broken or never write anything and the tests stayed green. All three tests now invoke stage_reachability/stage_retirement themselves and verify the production stage writes its outputs. Two module-shadowing repairs: the package re-exports the stage FUNCTION under the module name, resolved via sys.modules. Retirement 31/31 green; rewired reachability integration tests pass (77s of genuine analyzer work).

- **LA-1493 critical FIXED**: leakage negative controls asserted `score > 10.0` -- a lower bound unlimited leakage satisfies, inverted from the tests' own names. Investigation witnessed the analyzer is NOT broken (the 100-cross-comparison came from SIMPLE_ORIG and DIFFERENT_ORIG being the same program text). For continuous similarity metrics the correct negative control is comparative discrimination: all three controls now measure both pairs and require the different-program score at least 20 points below the same-program score (measured margins ~40). A collapsed analyzer fails these controls. 33/33 green.

- **LA-1497 critical VERIFIED** (already fixed via LA-820): compute_reproducibility returns overall_score 0.0 with empty results for an empty directory -- absence of evidence is no longer perfect evidence. Witnessed directly (score 0.0, results 0) and the pin asserts it. 31/31 green.

- **LA-1499 critical FIXED**: adversarial bench exec path classified EVERY exception as a vulnerability -- malformed test input (SyntaxError in the attack's own source) fed the vulnerability report. Input invalidity is harness noise, not a target-system security defect. The exec path now mirrors LA-307's pipeline classification: resource exhaustion (Timeout/Memory/Recursion) is the probed vulnerability class; everything else is invalid-input/rejection, honestly classified. Pins reconciled; positive control pins exhaustion still counting. Pre-existing failure also fixed: test_run_test_with_failing_pipeline contradicted LA-307 (crashing pipeline is rejection, not vulnerability). 34/34 green.

- **LA-1502 critical FIXED**: malformed LLM responses were converted into fabricated numeric decompilation-success estimates derived from protected-code length -- invalid input became measurement-shaped evidence, and report.py averaged the numerics into model-verdict score bars. Malformed responses now return inconclusive with NO measurement numerics; the static fallback estimate is preserved as a feature but namespaced under `static_estimates` so it cannot occupy measurement fields; report.py renders inconclusive provenance honestly instead of a fake zero bar. Pins reconciled plus namespace positive control. 33/33 + 48/48 benchmark blast radius.

- **LA-1506 critical FIXED**: evidence coverage treated unverified evidence as verified -- merely pointing at a file removed the claim from the unverified set before any hash verification. get_unverified_claims now requires genuine verification: a hash-verified entry or an execution-passed basis. Positive controls pin both verification paths; negative control pins tampered evidence staying unverified. 54/54 + 43/43 evidence blast radius.

- **LA-1508 critical FIXED**: trial-deadline protection embedded the MAC key in the artifact -- any recipient could extract _NX_TRIAL_KEY, extend the deadline, and mint valid replacement tokens. Root fix: the deadline proof is now an Ed25519 signature. The private key signs at build time and never ships; the artifact carries only the public key plus an embedded pure-stdlib verifier (obfuscator/ed25519_verify.py, exec'd in an isolated namespace). The HMAC key is retained solely for the runtime-rewritable last-seen seal -- a documented barrier, not a boundary. Witnesses decisive: deadline-extension forgery tampered, sig-flip tampered, genuine ok, no mint-capable material in artifact. Regression pin: extracted-key minting attack fails, payload never runs. e2e expiry test reconciled to genuinely exercise the expiry path (sig/pub swapped). 32/32 + memguard blast radius green.

- **LA-1507 critical FIXED**: evidence collector registered .rs/.c runtime SOURCE files as runtime_trace evidence -- but a trace is evidence of execution and these files were never executed, fabricating runtime coverage. Honest typing now: source_code (real but nominal support); runtime_trace reserved for actual execution evidence. Scan test reconciled and pins the mistyping forbidden. Consumers verified honest: 54/54 + 23/23 completeness green (coverage now reports honestly lower).

- **LA-1509 critical FIXED**: trial rollback protection was single-file resettable local state -- deleting the state file erased the rollback window, and a foreign seal was accepted as fresh. Redundant multi-anchor state now (3 independent locations derived from the primary path): max-valid-wins rollback detection, missing anchors healed on every successful run, malformed-beside-valid surfaced as tampered. The legitimate-upgrade foreign-seal semantics survive unchanged in the no-valid-anchor fallback. Witnesses decisive: primary deletion still detects rollback, two deletions still detect, malformed anchor tampered. Regression pins for all three. 35/35 green.

- **LA-1512 critical FIXED**: the provenance release-gate "execution" test reimplemented the branch and raised SystemExit itself -- it passed even with the production gate deleted entirely. Root structural fix: the unsigned-build policy decision is extracted into the module-level production callable `enforce_provenance_release_policy` in obfuscator/core/pipeline.py, the build branch delegates to it, and both tests now invoke the production callable (refusal under flag + keyed positive control + warn-without-flag negative control). The companion source-text scanner test (same defect class) is converted to behavioral assertions on the same production function, including the measurement-carrying refusal text pin. 28/28 failure-modes green.

- **LA-1514 critical FIXED**: schema-default feature values masqueraded as operator intent in the union, making explicit disables ineffective in practice. Two-layer root fix. (1) Provenance: the schema validator now records which leaves the silent default-fill materialized (`_schema_filled` root metadata, survives re-validation roundtrips, attached only when non-empty so byte-exact configs validate byte-identical), and resolve_features excludes schema-filled values from the union -- a value nobody wrote can no longer override a disable the operator actually wrote. Keys with NO operator value anywhere still resolve default-on, so default builds are unchanged. Genuine operator-written duplicates keep R3 true-wins anti-tamper semantics. (2) Merge layer: stage02's section merges (oram/microjit/ephemeral_isa/rop) can no longer override an explicit feature-table False from runtime/vm section geometry config -- this was a LIVE production defect: LA-257's deliberate oram disable (phantom protection fails closed) was being silently re-enabled in pipeline builds by runtime.oram.enabled. CLI flags remain the operator's final word. Witnesses decisive: explicit-false resolves False, never-written stays True, genuine duplicate stays True, default config unchanged. Regression pins for all directions including roundtrip provenance. Pre-existing fixes in the same batch: audit_registry_completeness renamed to check_registry_completeness (naming convention), PEP 578 audithook-domain test filename exempted per the documented AGENTS.md exception. 128/128 config + naming/reachability suites green.

- **LA-1515 critical VERIFIED FIXED by the LA-1514 merge-layer correction** (same commit 53d1f42c): the finding is precisely that canonical resolution said oram false while the pipeline merge force-enabled it from runtime.oram.enabled -- the feature table did not control whether ORAM is applied. The corrected merge semantics make the explicit feature-table False authoritative (config-sourced section merges cannot override it; CLI flags remain the operator's final word), and the reconciled pin now asserts cfg["features"]["oram"] is False after the pipeline merge. Feature configuration and pipeline behavior agree.

- **LA-1549 critical FIXED**: coverage maps inferred protection from requested CLI flags -- generate_coverage_map marked every function protected merely because opts carried the flag, so failed/crashed/silently-skipped passes were reported as applied and the canonical coverage artifact could show full protection for an unprotected binary. Investigation exposed the deeper fabrication: record_protection had ZERO production call sites and production pipeline_state carried an empty globals dict with no tracker at all -- the entire evidence channel was vestigial and 100% of production coverage was flag inference. Root fix: (1) verdicts are now fail-closed positive-evidence-only -- requested flags are recorded as `requested` provenance in protection_details but NEVER count as application; (2) production build.py constructs a real shared PipelineTracker so the evidence channel exists and passes can record into it; (3) regression pins prove zero-evidence builds report zero coverage regardless of flags, while tracker-recorded application/skip yields exactly the evidenced verdicts. Unwired protections now honestly report unprotected -- the true state of knowledge -- rather than fabricating coverage. 32/32 coverage + 96/96 blast radius.

- **LA-1536 critical FIXED**: LLM evaluator validation passed when every model was only a static fallback -- tests checked dict shape and numeric ranges but never inspected _source. Investigation exposed the production provenance asymmetry: successful LLM responses carried NO _source marking at all (only failure paths were marked since LA-1502), so nothing downstream could discriminate genuine verdicts from unmarked data. Root fix: genuine model responses now carry `_source: llm_verdict`, symmetric with the static/malformed paths; validation tests now require provenance on every result, propagate-discriminate via stubbed positive control (llm_verdict reaches the caller), and pin the negative control (network failure yields inconclusive static provenance, never masquerading as a verdict). report.py consumers verified tolerant (numeric filtering already provenance-aware from LA-1502). 34/34 benchmark green.

- **LA-1583 critical FIXED**: ZK replay nonces were unauthenticated metadata outside the Fiat-Shamir transcript -- copying a valid proof with nonce+1 verified on a fresh machine, bypassing replay detection (audit-confirmed by direct probe). Root fix: the nonce is now cryptographically bound into the proven value -- both proof paths (state-machine transition, execution proof) prove over H(value || nonce) via the shared bind_nonce_to_transcript helper, and both verifiers recompute the identical binding. An incremented nonce yields a different proven value and the copied proof fails sigma verification. Witnesses decisive in both paths: genuine verifies True, nonce+1 clone False. Regression pins for both paths including fresh-machine independence. 26/26 zk suite green.

- **LA-1584 critical FIXED**: the ZK-state stage self-certified a random in-memory transition -- no payload hash, artifact bytes, or external state participated, and verification was circular (same machine verifying itself). Root fix: the initial state is now derived from H(payload bytes [+ artifact bytes when present]) so the commitment chain anchors to exactly the artifact the build ships; verification is performed by an independent fresh machine holding the same key; the manifest records binding provenance (bound inputs, payload/artifact sha256, independent-machine verification); the stage REFUSES to run when nothing exists to bind. Regression pins: bindingless invocation returns None, binding is deterministic per artifact bytes and discriminates different bytes. 26/26 zk suite green.

- **LA-1561 critical FIXED**: exposure instrumentation fabricated protection transitions with placeholder data, and the exposure metric computed precise-looking plaintext lifetimes from them. Investigation showed LA-515 had landed tracker-level provenance filtering, but metric.py had ZERO provenance awareness: structural build-time events (recorded back-to-back at instrumentation) still fed appearance-frequency scoring, contiguity windows, and execution-window spans. Root fix: all measurement arithmetic in metric.py (overall score, contiguity, component/function scores) now uses only runtime_measured events; the report carries honest evidence composition (measured_event_count/structural_event_count) and inserts a NO RUNTIME EVIDENCE warning when numerics rest on zero measured observation. Witnesses decisive: structural-only produces zero measured numerics + warning; runtime-measured positive control produces genuine nonzero measurement. Regression pins both directions. 48/48 exposure suite green.

- **LA-1577 critical FIXED**: split-bootstrap was a parallel second opinion, not a threshold — the tampered-salt test itself codified that BLOB_KEY (the XOR-share derivation) remains correct while the Shamir path fails, so the artifact's decryption never depended on the Shamir reconstruction and extracting either representation alone yielded the same complete key. Root architectural fix — cryptographic independence by construction: the build now Shamir-splits a random mask R (never key material) and the XOR-share literals embed xor(raw_key, R). The loader's _nx_key_reconstruct combines the fragment-reconstructed R back in BEFORE the build-id salt and customer/operator masks apply — the only ordering in which the combination is correct, since post-mask combination provably cannot reproduce runtime-resolved masks (the masks cancel in the xor). Neither representation alone yields key material: shares-without-fragments give xor(raw_key, R), fragments-without-shares give R. The retired lazy salted activation path (_nx_sb_activate/_NX_SB_KEY cache/_NX_SB_SALT literal) is removed from the emission — it existed only because both paths were redundant. Emission ordering: the SB snippet moved into the loader prefix so the collect/combine functions exist when the template body derives the key; a failed combine records _NX_SB_FAILED (the kill ladder is not yet defined at derivation time) and the failure funnels through _nx_kill("split-bootstrap-failed") at the earliest ladder-defined point, before any decrypt path can consume the wrong key. Witnesses decisive: correct combined key end-to-end incl. customer/licence-masked builds, payload executes, fragments wiped after the single combine, shares-alone extraction yields neither raw nor effective key (even after the public build-id salt), fragments-alone yield R, corrupted fragments kill with 137, unarmed builds byte-stable. Regression pins: independence pin (shares-alone/fragments-alone useless, xor of the two yields the raw key), the audit-cited tampered-salt test rewritten as subprocess execution proofs. 31/31 split-bootstrap + 33/33 fallback/controls green.

- **LA-1578 high FIXED**: split-bootstrap tamper tests accepted any-wrong-key outcomes without ever executing the payload path — they proved bytes differed, not that wrong-key decryption is fatal. The new subprocess execution pins prove it end-to-end in both tamper directions: a tampered XOR share still combines with well-formed Shamir output (no derivation-time gate fires), yet the payload marker never reaches stdout and the artifact exits non-zero; a tampered Shamir fragment is symmetrically fatal. Positive control in the same driver harness: the untampered combined key decrypts and executes the payload (marker observed). The driver harness neutralizes only the native-first entry dispatch so the fallback decrypt+exec path is what gets measured.

- **pre-existing failures FIXED (4)**: (1) test_emitted_snippets_have_no_exec_eval[trial] — unreconciled to LA-1508's deliberate isolated-namespace Ed25519 verifier exec over a fixed embedded constant; invariant now strips exactly that documented verbatim line while any other exec( still fails. (2-4) three microjit roundtrip tests — never reconciled to LA-548's deterministic content-binding chain input (sha256(fragment plaintext)[:8]); the tests simulated the retired runtime-execution-output model with the process-randomized builtin hash(), so reconstructed keys never matched the compile-time chain. The simulation now mirrors production content binding; the negative order-sensitivity test keeps its correct positive control. 91/91 microjit green.

- **LA-004 low/medium FIXED**: `encrypt_binary(..., bulk_mode=False)` accepted and documented the parameter but never referenced it — callers believing they requested the per-block path silently received bulk mode. Root fix: the function now dispatches to `encrypt_binary_per_block` with the caller's seed/block_size/text_size/degradation_config/enable_microjit forwarded, and features the per-block path cannot implement (encrypt_rodata, enable_exec_guard) fail closed with explicit ValueError rather than being silently dropped. Docstring now states what False selects. Regression pins: spy-based dispatch assertion with parameter forwarding, and fail-closed rejection of both bulk-only feature combinations. 28/28 test_encrypt green.

- **LA-002 medium FIXED**: the ELF parser silently stopped section/program header parsing with `break` when the next header extended past end-of-file — no raise, no truncation record — so downstream binary rewriting could treat missing .rodata/symbols/load segments as legitimate absence and produce incomplete transformations. Root fix: fail closed — a truncated table now raises ValueError identifying the header index, declared count, and file size. Regression pins for both tables; positive control (well-formed minimal ELF parses clean) verified. Consumer suites show no lenient-parse reliance: test_encrypt 30/30, crypto_encrypt_hardening + rodata + package_integrity 58/58, microjit_textpol 14/14, aead_migration 12/12 green. Same commit picks up the facade regeneration for integrity_gate_source_with_bindings (belonged in the b0935f7b shim-ordering commit; preflight facade gate caught the drift).

- **LA-001 low FIXED**: `unpack_bytes` accepted wrong-length keys into HKDF, producing a misleading HMAC-mismatch failure instead of the documented key-length error its siblings (pack_bytes, unpack_encrypted_payload) raise. Now validates symmetrically. Regression pin covers both short and long keys.

- **LA-003 medium FIXED**: `replace_rodata_span` claimed cross-section spans but validated neither coverage nor vaddr/file-offset contiguity — a single contiguous write from the first section could overwrite padding or unrelated bytes across gaps. Root fix: the span is coverage-walked across the sorted overlapping .rodata* sections (any gap or uncovered tail fails closed with the uncovered range identified) and written piecewise at each covering section's own file offset. Regression pins: cross-boundary span lands piecewise-correct in both sections; gapped coverage and truncated coverage both fail without mutating the image. 14/14 package-integrity green incl. the pre-existing range/overlap pins.

- **LA-005 medium FIXED**: the AEAD stub checked the initial permission-opening mprotects but ignored both restoration calls — on restoration failure the payload would run with broader memory permissions than designed (fail-open hardening). Both restoration syscalls now bind their result and exit(7) before the payload jump when either fails. Regression pin in the native-security template suite asserts result-binding, gating, and ordering before payload entry; behavioral positive controls decisive: encrypted binaries decrypt, restore, and execute correctly (test_encrypted_binary_runs_and_tamper_fails_closed, test_encrypt_binary_runs), and the substituted template still compiles clean.

- **LA-006 low FIXED**: the stub issued exactly one `read` for the 32-byte key and exited when the count was short, but POSIX read may legally return short counts even when the file holds enough bytes — rare unnecessary artifact-startup failures. The read now loops until the key is complete, EOF, or error; genuine truncation/error remains fatal (exit 3). Positive controls green: substituted template compiles clean, encrypted binaries decrypt and execute.

- **LA-070 high VERIFIED FIXED in earlier work (rescan closure)**: the contract mismatch the finding records — baseline hashes only the executable PT_LOAD segment while the runtime reads the whole file, so integrity verification failed closed on unmodified binaries — is repaired on both sides with the defect narrative in-tree: `scripts/runtime_config.py::expected_crc` hashes the whole binary ("It used to hash only the executable PT_LOAD segment, which is not the same byte range as any memory mapping -- the two agreed on one machine and disagreed on a CI-built binary"), and `runtime/src/integrity.rs::verify_text_section` reads `/proc/self/exe` whole-file with the matching rationale comment. LA-847 additionally made SHA-256 the security baseline with CRC32 demoted to corruption detection. Regression coverage: tests/test_linefix_integrity_baseline.py, tests/test_runtime_integrity.py.

- **LA-007 medium VERIFIED FIXED in 7bc5364e (rescan closure)**: the bitslice IR parser round-trips the serializer's real format — call callee/operands reconstructed with the parenthesized argument list, phi incoming `[v, label %bb]` pairs attached to the instruction, load type comma stripped — each repair carries an explicit LA-007 comment at the fix site in irgen/bitslice.py.

- **LA-008 low FIXED**: `transform_ir_function` accepted a BitSliceCompiler but the transform derived width exclusively from instruction types, making the public parameter dead API surface. Root fix honoring that type-driven width is correct-by-design (slicing an i32 add at any other width would be wrong): the compiler's configured word_size is now the fallback for instructions whose type cannot be parsed, replacing the silent magic-32 default — the parameter carries real semantics exactly where width freedom exists. Regression pin covers typed-width-wins plus both fallback directions. 24592/24592 bitslice green.

- **pre-existing failure FIXED: test_section_split_cli (both tests)** — the tests located a `*_Packed.py` artifact beside the source, a layout deliberately eliminated because that onion file was a copy of the payload with every key in it leaking beside the source; artifacts now ship in dist/ even under --in-place (source tree is a different trust boundary). The product is sound — witness: dist/payload_protected.py executes SECTION_SPLIT_OK rc=0 — so the tests are reconciled to the shipped-artifact layout (production `_protected.py`, debug variant excluded). 2/2 green.

- **LA-009 medium FIXED**: chaff generation defined the canonical `_advanced_protection_enabled()` delegate but never called it — `_chaff_enabled()` used a raw chained `.get()` on `shadow_compiler.irgen.chaff_circuits.enabled`, a location nothing in the tree writes, bypassing the master switch entirely (the exact pattern the shadow_config doctrine forbids). The gate now delegates end-to-end: master switch via the canonical resolver, per-feature flag through `resolve_features` (the operator-intent union, which covers both the main features table and extras). Regression pin proves the legacy location is inert even when set, the canonical union enables, and master-off always disables.

- **LA-010 low/medium FIXED**: `generate_chaff_pipeline(..., num_chaff=10)` silently capped delivery at the seven template entries — the default request itself under-delivered with no warning. The template table now cycles: every request delivers exactly its count, and because instances are independently randomized (unique name suffixes, per-node rng choices) repetitions are distinct noise paths rather than duplicates. Regression pin: exactly-10 unique defs for a 10 request, exactly-3 for 3, routing correctness preserved.

- **LA-011 medium FIXED**: the class-specializer's register permutation remapped only integer `dst/src1/src2/dest/src` attributes and operand reassociation swapped only `src1/src2` — shapes real Nixon IR instructions never carry (they hold SSA value names in result/operands), so both advertised diversifications were no-ops on real input. Register permutation now alpha-renames numeric SSA suffixes through the same bijection at defs and uses (consistency preserved by construction; out-of-range indices are consistent fixed points), and operand swap fires on the operands list for the commutative opcodes the caller gates on. Regression pins: permutation fires with uniform cross-instruction consistency, swap fires on real compiled IR. Witnesses decisive on compile_py_to_ir output.

- **LA-012 low FIXED**: `_clone_function`'s exception fallback built a shallow wrapper sharing the original block objects — every class-specific mutation aliased into the source function and sibling variants, corrupting all of them while appearing to diversify. The fallback now fails closed: a clone that cannot be independent must not exist. Regression pin covers the fail-closed raise plus independence of normal clones.

- **LA-015 medium FIXED**: strict mode rejected valid programs — top-level functions were never bound as module-entry symbols, so `g = f` at module level (or a function object read inside another body) recorded `f` unresolved even though nested defs received opaque value bindings in their scopes. Root fix mirroring the LA-878-era class-name pattern: top-level def names are pre-scanned at compile entry (order-independent), and `_compile_name` resolves value references to opaque function-object handles — nested-scope frames are still consulted first, so inner shadowing correctly wins. Witnesses decisive: module-level alias compiles strict, in-body forward reference compiles strict, genuinely unbound names still raise. Regression pin in the strict-integration suite. 44/44 irgen strict/closure/correctness green.


- **LA-016 high VERIFIED FIXED in earlier work (rescan closure)**: destructuring now extracts each positional element by its constant index (gep+load, recursive for nested targets) rather than binding the whole aggregate to every name -- the fix narrative and the emitted-IR measurement are in-tree at `irgen/compile.py::_bind_destructured_names`, and regression pins exist at tests/test_linefix_irgen_regressions.py::test_la016_destructuring_extracts_elements_by_index / test_la016_starred_destructuring_binds_positionally. Independently re-witnessed this window: `a, b = 1, 2` compiles with distinct indices (gep 0 / gep 1) in strict mode.

- **LA-020 medium FIXED**: the fragmentation CLI documented `input` as an IR file but fed contents straight to the Python-source compiler — valid serialized Nixon IR failed or was misread. Input handling now detects the lossless JSON IR serialization (`ir_module_from_json`) and falls back to Python-source compilation; help text states the honest contract. Regression pins cover both input directions through the real CLI subprocess.

- **LA-016/LA-017 closures**: see LA-016 entry above; LA-017 verified in-tree with short-circuit branch wiring documented at `irgen/compile.py::_compile_compare` (the LA-017 narrative comment) mirroring the boolop machinery — single comparisons keep straight-line shape.

- **LA-015 medium FIXED** (previous commit e0fdfaee): strict mode accepts bound top-level function values.

- **LA-022 medium FIXED**: JIT template "encryption" was repeating-key XOR over zlib-compressed structured plaintext — known/guessed plaintext (the formats are public in-repo) exposed keystream segments and reusable key material. Version-2 format now uses the repo's NXS1 keystream idiom (SHA-256 keyed counter stream over key+nonce+position) with a content-derived nonce: deterministic build output (reproducibility depends on it) yet distinct nonces for distinct payloads, so no two plaintexts share keystream. Roundtrip verified through the documented construction; regression pin covers version, roundtrip, determinism, and non-periodicity. Existing xor-utility and template tests green (the low-level `_xor_encrypt` helper remains for its own users; the template path no longer trusts it for confidentiality).

- **LA-023 high VERIFIED FIXED in earlier work (rescan closure)**: `swap_registers` validates the composed bijection before rewriting — register numbers in range, explicit values injective, no collision with implicit identities — with the LA-023 narrative at `irgen/microjit.py::swap_registers` and regression pins at tests/test_linefix_microjit_regressions.py.

- **LA-096 high FIXED**: the SGX hardware wrapper pretended to capabilities it architecturally cannot have. (a) `SgxEnclave::seal`/`unseal` called `sgx_seal_data`/`sgx_unseal_data` — trusted in-enclave APIs that cannot meaningfully run untrusted-side — and would hand back failure codes or garbage shaped like sealed data; both now fail closed with honest errors directing consumers to the software sealing path (`set_software_seal_key`) or an enclave-internal ECALL design. The FFI declarations remain API-correct for that future design, so no capability that ever worked is removed (it never worked). (b) the `measurement` field documented as the real MRENCLAVE is zeros forever (unavailable at urts level) — field doc corrected, and `tee.rs` init output no longer prints zeros formatted as a real measurement; it discloses unavailability.
- **LA-097 high FIXED**: hardware enclaves were always created with `debug=true` (memory inspectable under SGX debug semantics — no production path existed). Debug now defaults OFF (production-secure) with explicit opt-in `NX_SGX_DEBUG=1` for development against unsigned enclaves. Compiles clean under `-D warnings` with and without the sgx feature; 27 Rust tee tests + 6 Python tee pins green; regression pins at tests/test_linefix_sgx_hardware_path.py cover the fail-closed sealing contract, measurement-doc honesty, and debug default.

- **LA-069/LA-119 high VERIFIED FIXED in earlier work (rescan closure)**: the paired cleartext build-seed findings — the generator wrote `secrets.token_hex(32)` verbatim into the manifest (LA-069) and `relay/build.rs` embedded that manifest into the shipped binary where `strings` recovers it (LA-119). Both sides verified sound in-tree: the manifest carries only a one-way seed fingerprint (pins at tests/test_linefix_manifest_seed.py + tests/test_runtime_manifest.py) and `relay/build.rs` fails the build closed rather than embed any manifest carrying a cleartext `build_seed`. The derivation seed travels through the build-time NIXON_BUILD_SEED channel, never the artifact.

- **LA-182 high FIXED**: `_inject_misleading_imports` emitted real module-level guarded imports of cryptography/requests/ssl/nacl — when installed, genuine import-time initialization executed inside protected programs (new dependencies, startup cost, arbitrary third-party side effects, environment-dependent behavior via the swallowed ImportError). The deception value of the feature is purely static analysis surface, and that value is fully preserved by placing the same import statements inside a never-called function body: the import machinery and library names still appear in the compiled code objects for a static analyst, but nothing is ever imported, no third-party code executes, the module body carries no IMPORT_NAME opcode for them, and runtime behavior is identical on every host. Witnessed both directions (static names present / zero modules imported at execution); regression pins at tests/test_linefix_misleading_imports.py. NOTE: tests/test_ast_prologue.py::test_adaptive_renames_local_keywords_and_methods_consistently fails BOTH before and after this change — pre-existing keyword-argument rename inconsistency (`арi() got an unexpected keyword argument 'data'`), queued in the pre-existing-failure triage.

- **LA-209 high FIXED**: the approval page received only the 200-character `args_preview` while the passkey signature binds the FULL request — a malicious client could hide security-relevant target/payload data after the truncation point and still collect a valid human approval, and the deployment text falsely claimed "the page shows exactly what is being approved." `list_pending` now recovers the complete untruncated args/kwargs serialization from the stored `request_json` (the exact document the signature binds) and ships it as `args_full`; the approval page renders it in a scrollable box rather than truncating. Rows whose stored request no longer parses get an honest empty marker plus a prominent deny-unless-verified warning instead of a lossy preview masquerading as complete. The deployment claim is now true. Regression pins at tests/test_linefix_approval_full_args.py prove: full args round-trip untruncated, content hidden after the 200-char point is now visible to the approver (the exact attack), and unparseable rows degrade honestly. 79/79 existing cloudflare tests green.

- **LA-211 high FIXED**: approval rows were deleted only by `poll_pending` delivery — denied/expired/completed rows whose client never polled kept their full `request_json` (sensitive arguments) and `result_json` in Durable Object storage indefinitely, growing without bound across abandoned sessions. Retention is now bounded: `_expire_pending` (already invoked at every entry point, matching the opportunistic-cleanup pattern used for nonces) purges rows a full day past their own expiry. The bound is safe by design: execution content travels with the decision response rather than the row, and no legitimate polling cadence approaches a day beyond expiry. Regression pins at tests/test_linefix_approval_retention.py prove all three directions: stale terminal rows purged, recent terminal rows survive for late polling, live pending rows untouched inside their window.

- **LA-081 high FIXED** — the last genuinely-open high-severity finding. Structure randomization was purely cosmetic: `init_runtime` instantiated the randomizer, generated permutation metadata, printed "layout randomized (stack: 16 slots, regs: 8, heap: 32)", and dropped it — no consumer anywhere. Root analysis: native stack frames and register allocation are fixed by the compiler and CANNOT be permuted from runtime code, so those two metadata families are inherently generation-only at this layer; but heap placement IS runtime-controllable, and the runtime owns a genuinely sensitive allocation — the ExecGuard buffer holding executable payload bytes. Root fix: (a) `ExecGuard::new_randomized` places the sensitive region at a seed-dependent page offset inside a larger arena (guard pages still bracket it exactly — an information leak pinning the mapping base no longer reveals where the sensitive bytes land); (b) `StructureRandomizer::heap_padding_pages` derives the placement from the heap layout metadata — the first real consumer; (c) `init_runtime` hoists the randomizer ahead of the guard construction and wires it in when the feature is enabled; (d) telemetry now honestly reports what is real (heap placement randomized; stack/register permutations are metadata-only since native layouts are compiler-fixed) instead of claiming full layout randomization. Witnesses: Rust unit test proves sensitive-region offsets vary with padding and guards still bracket exactly; chain test proves seed-dependent placement diversity across 20 seeds. 260/260 Rust tests pass; Python contract pins at tests/test_linefix_struct_random.py.

- **LA-142 medium FIXED**: residue replacement iterated contiguous `[A-Za-z0-9_]+` tokens, so the entire separators family (`::NX::`, `|NX|`, `--NX-SEP--`) — all punctuation-containing — could never match and the family was silently ineffective while `residue_literals_in` still reported canonical literals in output. Replacement now matches each configured literal as a literal string in one pass, longest-first for deterministic overlap resolution; pure alphanumeric keys keep whole-token boundary guards (no rewriting inside longer identifiers), punctuation-anchored literals are self-delimiting. Witnessed all four directions: separators rewritten, alphanumeric tokens rewritten, embedded identifiers untouched, deterministic non-rescanning single pass. 8/8 existing residue tests green; pins at tests/test_linefix_residue_separators.py.

- **LA-145 low FIXED**: integer diversification's alternate-radix branch was representationally inert — `ast.parse(hex(v))` yields the same Constant VALUE and Python's AST retains no radix, so unparse emitted the identical decimal literal while the family consumed randomness and statistics producing zero structural diversity. The branch now performs a real structural rewrite: `v = a ^ b` with `b = v ^ a`, exact for arbitrary-precision ints including negatives under Python's two's-complement semantics. Witnessed exactness across 80 seeded trials for values including ±2^40 and negative small ints, with BinOp forms genuinely appearing; the XOR identity `a ^ b == v` asserted per-instance. 17/17 existing tests green; pins at tests/test_linefix_rep_diversify_ints.py.

- **LA-239 high FIXED**: farm builds whose AST pre-pass failed were downgraded to uploading the RAW source with only a warning — the windows/darwin blobs were then built from unprotected plaintext while the local blob carried the full AST layer, a silent protection asymmetry (the attacker picks the weak artifact) contrary to the documented farm/local parity contract. The exception path now fails closed with SystemExit before any upload: a farm build that cannot reproduce local protection does not ship. The legitimate no-change case (transform no-ops on trivial source, so raw == transformed, no asymmetry) still proceeds. Pin at tests/test_linefix_farm_ast_failclosed.py.

- **LA-241 high FIXED**: `__main__.nixon` was effectively never produced. The zip loop read `__main__.py` as UTF-8 and compiled it — but the file on disk is `# NIXON_HEADER` + XOR-swizzled binary, which can never decode or parse, so the bare `except` fallback always fired and stored the raw swizzled file instead, leaving the loader branches that expect `__main__.nixon` dead in normal builds. The fix exploits the swizzle's symmetry (same-key XOR is its own inverse): the original mutated source is recovered exactly before compilation, compilation failure fails closed with SystemExit (shipping an artifact without its sealed payload is strictly worse than no artifact), and the silent-fallback branch is gone. Evidence: behavioral pin proves the swizzled file really is non-compilable (the original bug) and the recovery path yields exactly the original compilable source end-to-end through marshal; two full pipeline builds complete rc=0 with the new path; pins at tests/test_linefix_nixon_payload.py.

- **LA-243 high FIXED**: `build-farm --resume <run-id>` read the supplied run id and then called `farm.trigger_and_wait()` without it — dispatching a brand-new workflow run and waiting on that, the exact opposite of resuming. Root-fixed by splitting responsibilities: `trigger_and_wait(resume_run_id=...)` validates the id (non-numeric rejected up front — GitHub run ids are numeric, and waiting a full deadline cycle on an id that can only 404 is a dishonest failure mode), skips both the dispatch POST and the newest-run discovery when resuming, and delegates to the extracted `_wait_on_jobs` shared by both paths so resume and fresh builds observe identical job-wait/failure-evidence behavior. Behavioral pin proves: no dispatch POST happens when resuming, the wait targets the supplied run id, and the existing failure-mapping/download machinery is reused unchanged. Pins at tests/test_linefix_farm_resume.py; tests/test_build_farm_network.py green.

- **LA-245 high FIXED**: the emitted hostile-host wrapper ended in `except Exception: pass` — if the default-on anti-debug hardening function itself raised, detection and enforcement silently did nothing and the payload ran with the real key on a potentially hostile host. The detector-error posture is now fail-closed: any exception in the detection path is indistinguishable from a tampered detector, so the emitted wrapper exits 137 — exactly the enforcement a positive detection produces. Behavioral pins prove both directions: a raising hardening function kills the process before payload execution; a passing one runs clean. Pins at tests/test_linefix_harden_failclosed.py.

- **LA-247 high FIXED**: the adversarial loop measured deobfuscation relatedness only against the OBFUSCATED artifact — but a genuine deobfuscation resembles the original source and therefore has low line overlap with the artifact precisely when it succeeds, so `_is_unrelated_code` rejected successes and the central escalation signal `any_genuine` inverted exactly when deobfuscation worked. Copy-paste detection correctly stays artifact-relative (regurgitating the input is not progress); relatedness is now credited against either reference — partial unwraps still share lines with the artifact, successful deobfuscations resemble the original source, which is read fresh each round after the rebuild since improvements mutate it. Behavioral pins: genuine output now escalates, copy-paste and truly-unrelated output still rejected. Pins at tests/test_linefix_adversarial_genuine.py.

- **LA-250 high FIXED**: offline ASCII renaming renamed class-body members unconditionally but attribute accesses only when the receiver's class was statically proven — a parameter annotated with the class is not proof, so `c.渋` survived while `渋 = 1` became `var01 = 1`, guaranteeing AttributeError at runtime. Renaming a member is a commitment to changing that interface everywhere; accesses now rename consistently whenever the attribute name matches any renamed member in the program (consistency beats proof; duck-typed collisions are the documented accepted trade-off of a best-effort readability transform, strictly less harmful than certain breakage). Witness: the audit's reproduction now executes printing 1.
- **LA-251 high FIXED**: PEP 695 type-parameter declarations (`def f[渋](x: 渋)`) were never renamed — the `type_params` child list is separate in the AST and manual traversal skipped it in both analyzer and transformer, while annotation USES renamed — producing references to undefined names. Both visitors now traverse `type_params`, with collector+transformer handlers for TypeVar/ParamSpec/TypeVarTuple declarations. Witness: the audit's reproduction renames consistently and executes. Pins at tests/test_linefix_ascii_rename_consistency.py.

- **LA-254 high FIXED**: the documented comma-separated `--skip obfuscate,relay` form was rejected — tokens were treated as indivisible stage names. Both namespace loops now split comma-separated tokens, matching the documentation; whitespace separation still works, unknown stages still fail closed.
- **LA-255 high FIXED**: `--verify all no-x` could not selectively negate — `all` expanded to the whole catalog before iteration, so a later `no-x` entry never applied. Expansion now happens inline in order, so negations apply to entries the expansion actually produced; unknown negations still fail closed. Pins at tests/test_linefix_cli_namespaces.py.

- **LA-258 high FIXED**: `stage_ir_compile` wrote IR text via subprocess but the in-process `ir_module` object stayed None unless the unrelated preservation branch happened to run — so `--verify coverage-map` ordinarily hit the explicit "No IR module available" skip even in IR-enabled builds: the requested verification silently did not run while the build succeeded. The stage now compiles the module in-process from the same input it shells out for, and a mismatch failure fails closed (emitting IR text while unable to represent it in-process is a pipeline inconsistency). Pins at tests/test_linefix_ir_module_survives.py.

- **LA-259 high FIXED**: the ephemeral-ISA path always consumed fresh `secrets.token_bytes(32)` even for `--seed` builds — two identically-seeded builds emitted different opcode maps, defeating reproducibility and making CI failures impossible to reconstruct exactly. The seed now derives deterministically via sha256("ephemeral-isa:<seed>") when `--seed` is given, while unseeded builds keep fresh entropy (per-build variation is the feature there). Witnessed both directions: identical seeds produce identical maps, distinct seeds differ. Pins at tests/test_linefix_ephemeral_isa_seed.py.

- **LA-260 high FIXED**: `stage_package` wrote `artefact_manifest.json` immediately after copying the payload, but later stages mutate the same artifact (diagnostic marking, proof-section injection, adaptive adversarial rewriting) without regenerating it — feature classification then consumed stale hashes/gates as if they described the final artifact, corrupting the exercised/live evidence chain. The manifest is now regenerated against the post-mutation bytes immediately before classification consumes it, and a regeneration failure fails closed rather than classifying against stale evidence. Behavioral pin proves the recorded hash tracks current bytes across a mutation. Pins at tests/test_linefix_manifest_regen.py.

- **LA-261 high FIXED**: the crypto-binding stage chained `opts.payload` — the original unobfuscated source — into both the fragment chain and the generated `crypto_chained_*` artifact, so the "self-contained chained-decryption executable" decrypted and executed pre-obfuscation plaintext, not the protected artifact the pipeline claims to bind. The chain now binds the obfuscated intermediate and fails closed when no protected form exists (chaining plaintext is the exact failure this feature exists to prevent). Behavioral pin proves artifact bytes never contain the input plaintext verbatim. Pins at tests/test_linefix_crypto_chain_target.py.

- **LA-262 high FIXED**: four formal-proof report modes (proof-carrying Item 91, fragment-safety 93, mutation-safety 96, JIT-reassembly 97) proved hard-coded toy examples — fixed arithmetic identities, fixed toy fragments, fixed pseudo-IR strings — whose PASS results did not depend on the payload, generated IR, mutations, or JIT output, then wrote certificates into the build evidence chain as assurance for the artifact. The stages no longer fabricate: when no build-produced subjects exist in the prover's formalism, each writes an explicit NO_CERTIFICATES.txt marker stating exactly that (and warning that pre-fix certificates in the directory are not artifact evidence), and logs the honest absence instead of PASS lines. The prover machinery itself is genuine (pin proves it verifies true equivalences and rejects false ones) — only its build.py usage was theater. Deep follow-up scoped: exporting real transformation/mutation/fragment pairs in prover-consumable form would let these modes emit genuine certificates; until then honesty is the correct behavior. Pins at tests/test_linefix_proof_honesty.py.

- **LA-263 medium FIXED**: `stage_fhe_vm` fell back to compiling `args.payload` — the original unobfuscated source — whenever the IR module failed to propagate, so FHE compatibility/benchmark evidence described different code than the artifact being built. The primary root cause (discarded IR object) was repaired in LA-258; this removes the dishonest fallback itself: the conflict-degradation layer already disables fhe_vm when IR is skipped or aborts explicitly-requested combinations, so reaching the stage without an IR module is a pipeline inconsistency — it now refuses honestly instead of emitting wrong-input evidence. Behavioral pin proves the stage produces no evidence without IR. Pins at tests/test_linefix_fhe_ir_input.py.

- **LA-267 high FIXED**: when the in-process obfuscator import failed, the subprocess fallback first emitted `log("ERROR", ...)` — but every ERROR increments the global error count and build.py refuses a successful exit whenever that count is nonzero, making the intended recovery path inherently fatal even when the fallback produced valid output. A failure being actively recovered is now WARN; ERROR remains for cases the fallback itself fails (surfaced by run()). Pin asserts the premise (only ERROR increments the fatal count) so a future change to that mechanism breaks the pin rather than silently re-fataling recovery. Pins at tests/test_linefix_obf_fallback_fatal.py.

- **LA-268 medium FIXED**: `--lowering` is an operator-requested transform, but every exception in the lowering path was swallowed as a nonfatal LOWERING-phase log — the requested protection could be completely absent while the build exited successfully (the error-count gate never trips on non-ERROR). Failures now log ERROR so the build fails honestly; the success path is unchanged. Complement of LA-267: recovery-in-progress is WARN, unrecovered failure of a requested feature is ERROR. Pins at tests/test_linefix_lowering_failclosed.py.

- **LA-269 high FIXED**: the pipeline encrypted program.o into encrypted.o first, then ran entropy flattening — which rewrote the plaintext object after encryption, so the encrypted artifact still contained unflattened bytes (the advertised protection never shipped); worse, when the object was absent it selected the encrypted output as input, which fails the stage's own ELF magic check. The stage now runs strictly before encryption so flattened bytes are what get encrypted, never selects the encrypted blob as input, and fails honestly when no ELF object exists. Pin asserts ordering positionally (flatten strictly before encrypt) so a future reorder breaks it. Pins at tests/test_linefix_entropy_ordering.py.

- **LA-270 high FIXED**: `stage_generate_payload_h` embedded crypto binding immediately when the flag was on — but the current build's fragments cannot exist at payload.h generation time, so a persistent build/ directory supplied stale fragments from a previous build; later the pipeline generated fresh fragments and re-ran the embed, which appended a second copy of the same `NIXON_CRYPTO_BOUND_DATA*` definitions — stale binding data, duplicate C++ symbols, or both. The embed is now deferred until after fresh fragment generation (the late pass), and re-embedding strips any previously embedded block first so the header always carries exactly one copy bound to the freshest fragments. Behavioral witness: two embeds leave exactly one definition, fresh bytes present, stale bytes gone, original header content preserved. Pins at tests/test_linefix_payload_h_embed.py.

- **LA-271 high FIXED**: variant-pool generation passed the literal string `"target"` as the function name — essentially no real payload carries it — so generation returned the source unchanged and the advertised runtime-switchable variant pool never materialised. The stage now resolves real payload functions (classified crown jewels first, then any classified function, then any top-level definition), fails closed when no target exists, and generates/injects per function from the EVOLVING source — variants are full-source rewrites, so generating everything up front and injecting sequentially would silently discard earlier injections; the interleaved ordering is pinned. Metadata records the real target names. Behavioral witness: a two-function payload yields 8 variant files, both functions targeted, output valid Python with identical runtime results. Pins at tests/test_linefix_variant_pool_targets.py.
- **LA-272 critical VERIFIED already fixed** in a4e31e25 (ledgered addendum 46): full load_ir/embed_watermark/ir_module_to_text round-trip wired, zero-marker/missing-IR refuses metadata. Pin tests/test_linefix_watermark_embedding.py passes 4/4.

- **LA-273 high FIXED**: JIT template generation fell back to the fixed constant seed 42 whenever no seed was configured — every unseeded build produced identical, predictable templates. Real-function iteration was already repaired in-tree; this closes the remaining defect: seeded builds derive deterministically (reproducibility stays opt-in via --seed, matching LA-259), unseeded builds draw fresh per-build entropy. The sidecar-integration half of the audit note was already addressed by the earlier stage07 JIT-template API repair (ee183742) which wired the template into jit-enabled builds. Pins at tests/test_linefix_jit_seed.py.

- **LA-275 high VERIFIED already fixed**: all five cited advanced-protection stages (variant-pool, provenance, dataflow, JIT, adaptive-loop) raise RuntimeError on failure rather than logging SKIP — repaired in the earlier audit-F9 window — and the build.py call sites are unwrapped, so the raises are fatal to the build as required. Ledger-closed without new code.

- **LA-274 high FIXED**: `stage_vm_compile` compiled every function to orphan `.vm` sidecars while claiming crown-jewel protection — nothing consumed the output and the visible originals remained the executable artifact. Root-fix adjudication: genuine runtime VM protection is delivered by the vm_dispatch pipeline lane (NIXON_VM_DISPATCH / --vm-dispatch), which replaces implementations inside the artifact itself; the stage cannot be that integration and is now honestly scoped — it compiles only classified crown jewels, writes an explicit manifest stating the integration boundary, and reports honestly when no crown jewels are identified instead of implying blanket coverage. Noting for the record: genuinely crypto-classified functions often exceed the VM compiler's real limitations (register pressure, no calling convention for crypto library calls) — those failures now surface honestly through the explicit-enable RuntimeError rather than producing mislabeled evidence. The pre-existing test enshrining compile-everything was reconciled: positive case pins the stage contract with controlled classification, negative case pins no-orphans for standard-only source. 15/15 in tests/test_build_phases_security.py.

- **LA-278 high FIXED**: the ROP runtime sidecar path parsed `opts.payload` — the unobfuscated input — and compiled only the first top-level FunctionDef before breaking. It now requires the obfuscated intermediate (fails closed otherwise, consistent with LA-261), honours the target_functions config falling back to all top-level functions, writes per-function runtime sources with ASCII-sanitised filenames (obfuscated names are frequently non-ASCII), and reports coverage. Pins at tests/test_linefix_rop_coverage.py.

- **LA-280 high FIXED**: HPC validation failures were recorded as status "partial" under the non-error HPC log phase — missing cargo, compilation failures, and failed tests all left the error-count gate untouched, so a requested validation pass could fail completely while the build exited successfully. Failures now log ERROR, tripping the gate; success path unchanged. Same contract family as LA-267/268. Pins at tests/test_linefix_hpc_failclosed.py.

- **LA-277 high FIXED**: the adversarial loop evolved a compiler configuration when the deobfuscation score fell below threshold but only appended it to `adversarial_evolution_history.json` — never applying it anywhere, so the advertised self-improvement loop left the artifact unchanged. The stage now returns the evolved config and the driver applies its obfuscator-feature portion as one validated strengthening re-obfuscation pass over the intermediate (output must parse, identical output means the features already present, application failure is ERROR not silent no-op). Behavioral pin proves the exact machinery produces valid differing output. LLVM pass-parameter evolution is honestly out of scope for re-application: native compilation precedes the loop in pipeline order. Pins at tests/test_linefix_adversarial_apply.py.

- **LA-281 high FIXED**: code-genome evolution silently fell back to fixed toy inputs (`x = 1; y = 2; z = x + y` and a fixed three-instruction IR stream) when no seed file was supplied — and the caller never supplied one, so the evidence was always unrelated to the program being protected. The caller now passes the protected intermediate as the seed; the stage fails closed when no readable seed exists, and the IR instruction stream derives from arithmetic the payload actually performs (BinOp shapes mapped onto harness opcodes), failing closed when no mappable arithmetic exists. Behavioral witness: payload-seeded evolution completes with real IR genome output. Pins at tests/test_linefix_code_genome.py.

- **LA-282 medium FIXED**: SSA mutation silently substituted a hard-coded example_func when real IR was unavailable, writing it as if it were mutation coverage of the payload — downstream readers could not distinguish real coverage from example data. The stage now logs ERROR and produces nothing rather than fabricating coverage. Pins at tests/test_linefix_ssa_sgx_honesty.py.
- **LA-283 medium FIXED**: SGX validation acknowledged a zero-test cargo run as non-evidence in prose but logged it under the non-error phase, leaving validation green. A requested validation pass executing zero tests now fails validation via the error-count gate. Pins at tests/test_linefix_ssa_sgx_honesty.py.

- **LA-286 high FIXED**: temporal-key evolution produced only scheduling metadata while reporting the feature enabled — no ciphertext, key-schedule state, runtime hook, or consumer existed, so the advertised expiring-key protection could not affect execution. The cryptographic truth is now stated in the evidence itself: temporal expiration in a self-contained artifact requires an external key service (anything the artifact carries to re-derive keys decrypts itself). What the stage honestly evidences is machinery correctness, now actually validated in-build: same-genesis chains must derive identical window keys and consecutive windows must differ — at small probe indices, because derivation cost is linear in window index and live indices run ~3e7. No key material is written. Pins at tests/test_linefix_temporal_keys.py.

- **LA-289 medium FIXED**: the poly-engine environment profile carried up to 64 characters of PATH/HOME/USER/SHELL/TMPDIR/LANG/LD_LIBRARY_PATH/PYTHONPATH/DISPLAY verbatim and the stage persisted it into poly_engine_config.json — disclosing user names, directory layouts, and system details with no consumer (the embedded decryptor re-measures the runtime environment per LA-288 rather than reading the file). Key derivation is unaffected (it already happened in memory); what persists is now presence-only structure. Pins at tests/test_linefix_poly_env_leak.py.

- **LA-292 medium FIXED**: malformed benchmark/metrics JSON was swallowed by broad exception handlers, leaving empty evidence indistinguishable from never-collected evidence. Corruption now logs ERROR and records an explicit corrupt marker in the artifact evidence — corruption is worse than absence and must be visible. Pins at tests/test_linefix_corrupt_evidence.py.

- **LA-293 medium FIXED**: critical unsatisfied assumptions were printed but never enforced — the stage always returned its report without influencing the exit status, so a build could proceed successfully after being told assumptions required by its enabled protections were absent. Critical unsatisfied assumptions now log ERROR, tripping the error-count gate; the report is still written. Pins at tests/test_linefix_assumptions_enforced.py.

- **LA-295 high FIXED**: attack-replay mismatches were only printed and written to the report — no ERROR logged, return value ignored — so even when replay correctly detected that a previously resisted attack now succeeds, the pipeline exited successfully. Mismatches now log ERROR per regressed attack, tripping the error-count gate. Pins at tests/test_linefix_replay_failclosed.py.

- **LA-297 high FIXED**: the false-confidence scanner rooted at args.payload's parent directory — for normal use with a payload outside the repository it audited the user's payload directory rather than the obfuscator codebase the stage exists to audit. Root now the repo tree, with the completer half of the fix forced by measurement: the full tree could not scan in budget because 4.7GB of the walk was machine-generated artifacts (single 1.7GB obfuscated outputs in re-bench/builds and tests/fixtures slipping past the shape filters). The detector now prunes builds/fixtures/evidence trees and caps files at 200KB — no human-written source file is near that, generated artifacts are not audit targets. Scan completes in ~40s and examines the implementation it claims to audit. Pins at tests/test_linefix_fc_scan_root.py.

- **LA-298 high FIXED**: FHE validation executed every circuit on fixed inputs [1,2] regardless of the source function's arity or domain, and never compared the decrypted result to plain evaluation — wrong-result encrypted paths still evidenced success. Inputs now derive from circuit arity with deterministic non-trivial values, and the decrypted pipeline result must reproduce plain evaluation at the exact executed point or the function is marked miscompiled. Witness: 2-input add circuit, inputs [1,4], encrypted result 5 == plain 5. Pins at tests/test_linefix_fhe_inputs.py.

- **LA-299 high FIXED**: the FHE stage documented itself as replacing function bodies with FHE circuits while never emitting replacement code, linking circuits, or modifying payload/IR — even a fully "compiled" function remained exactly as protected as before. Full runtime integration of FHE evaluation is a research project, not a fix; the honest remediation states the boundary in both the stage documentation and per-function manifest evidence (integrated: False), so compile-feasibility evidence can no longer masquerade as protection. Pins at tests/test_linefix_fhe_integration.py.

- **LA-300 high FIXED**: kernel-assist documented itself as wiring MemoryGuard configuration for protected regions while only instantiating an executor for feature reporting and writing a manifest — no executor method, MemoryGuard configuration, payload transformation, or runtime hook was invoked, so detected capabilities never protected the artifact. Real wiring requires runtime integration inside the artifact (a feature project); the honest remediation states the boundary in the docstring and manifest (integrated: False). Pins at tests/test_linefix_kernel_assist.py.

- **LA-305 high FIXED**: silent-fallback verification rooted at args.payload's parent directory — same defect class as LA-297, scanning the user's payload tree instead of the pipeline implementation whose fallbacks it exists to verify. Scan root is now the repo tree (the detector shares the LA-297 directory pruning and size caps). Pins at tests/test_linefix_sf_scan_root.py.

- **LA-301 high FIXED**: class-dispatch generated variants of a hard-coded synthetic arithmetic IR with fixed-integer class labels — never payload-derived, never integrated, yet presented as polymorphic protection. Real payload-derived integration is a feature project (the stage receives no IR from the pipeline at all); the honest remediation states the machinery-demonstration scope in both the module documentation and the config evidence (integrated: False, evidence_scope: machinery_demo_not_payload_protection). The underlying specializer machinery itself is real (LA-011). Pins at tests/test_linefix_class_dispatch.py.

- **LA-284 high FIXED**: gpu-hybrid ran only hard-coded toy operations (encrypt_data, branch_main, derive_key) on fixed bytes — never inspecting or transforming the payload, yet presented as hybrid protection. Real payload integration is a feature project; the honest remediation states the machinery-demonstration scope in the module documentation and the result manifest (integrated: False, evidence_scope). Pins at tests/test_linefix_gpu_hybrid.py.

- **LA-291 high FIXED**: research artifact metadata hard-coded the module list — vm_compile, rop_compile, fragment_reassembly, proof_generation et al. were named regardless of whether those stages ran — and the knowledge graph returned fixed attack/target/mitigation relationships. Modules now carry an enabled field derived from the build configuration flags (None when no discernible flag exists — honestly unknown rather than asserted), and the knowledge graph is labeled taxonomy_only: static threat-model enumeration, not build-derived measurement. Pins at tests/test_linefix_artifact_metadata.py.

- **LA-311 high FIXED**: FEATURE_ASSUMPTIONS stored mutable Assumption instances at module scope and register_all inserted those same objects into every tracker — runtime checks mutate satisfied/evidence, so building one report retroactively rewrote earlier reports and concurrent checks interfered. Each tracker now registers a deep copy; module-scope templates stay pristine. Pins at tests/test_linefix_assumption_shared.py verify no shared objects between trackers or with the registry templates.

- **LA-309 medium FIXED**: security summary checked the numeric value >= 0.4 warning heuristic before the explicit status == "bad" branch, so a metric explicitly marked bad with a high numeric value displayed as Warning. Explicit statuses now dominate; heuristics apply only to undeclared metrics. Pins at tests/test_linefix_bad_status.py.

- **LA-308 medium FIXED**: generate_all accepted a build-specific knowledge graph and used it for diagrams, but _generate_tables had no knowledge-graph parameter and always produced threat_model.md from the static default registry — threat tables diverged from the other generated artifacts. The graph is now wired through; when it carries attack vectors, threat entries derive from them with mitigation/target linkage through the graph's own maps (status honestly "unassessed" — it is a taxonomy, not an assessment). The static default remains the no-graph fallback. Witnessed: build-specific vector + linked mitigation appear in the table; fallback path intact. Pins at tests/test_linefix_threat_tables.py.

- **LA-310 low FIXED**: generated self-contained HTML reports interpolated data-carrying values unescaped — metric names/values, failed-test names/errors, recommendations, threat text, and table cells — so markup embedded in any value executed when the report was opened. Root fix at the sinks: _html_table (the central table builder covering benchmark/comparison/threat/coverage tables) escapes all headers and cells; report_generator escapes every data-carrying interpolation. Witnessed: `<script>`/`<img onerror>` payloads neutralized to entities while table structure renders intact. 29/29 artifact/report tests green (no regression — no test depended on unescaped output). Pins at tests/test_linefix_html_escape.py.

- **LA-314 high FIXED**: the re-sign attack row substituted public_key_hex (hex) into a slot the loader base64-decodes — the forgery failed at key decoding before any provenance check the row exists to measure, so a "blocked" verdict evidenced nothing. An informed attacker now writes the slot in the loader's own format: base64 key with the sha256[:16] fingerprint of the ATTACKER's raw key as prefix — self-referentially consistent, so the row measures what actually catches a coordinated re-sign rather than a decode error. Witnessed: slot decodes to a 32-byte Ed25519 key, fingerprint self-consistent, round-trips. Pins at tests/test_linefix_resign_format.py.

- **LA-313 medium FIXED**: the bypass+tamper row ignored _flip_pack_byte's had flag — when the artefact had no matching pack section it ran the unchanged bypassed source and reported it as bypass+tamper, false-positiving the chain conclusions. The row now reports not-applicable (ch_ok = None, which downstream logic correctly treats as neither success nor failure) matching the tamper-only row's existing honesty. Pins at tests/test_linefix_tamper_row.py.

- **LA-312 low FIXED**: the mprotect assumption probe set satisfied=True unconditionally with "Always available on Linux" while never checking the platform — on non-POSIX the required OS assumption still reported satisfied. Now a real probe: the mprotect symbol is looked up in the C library (present on POSIX, absent elsewhere), unknown on probe failure. Pins at tests/test_linefix_mprotect_probe.py.

- **LA-316 high FIXED**: fuzzy replay comparison diluted missing keys into the average — 19 matching keys plus one missing critical key produced (True, 0.95) under default tolerance, contradicting the module's documented contract and letting regressions confined to one important field pass as matches. Missing keys are now total mismatches in both compare_results and _compare_values' dict branch, regardless of how well the rest compare; fuzz tolerance for present keys is preserved (witnessed: audit case → False at sim 0.95, identical → True, within-tolerance change → True). 19/19 existing attack-replay tests green. Pins at tests/test_linefix_fuzzy_missing.py.

- **LA-317 high FIXED**: captures stored binary_hash/source_hash specifically to keep comparisons same-input, but replay never recomputed either — any current paths were compared against the old capture, so changed inputs were misreported as protection regressions or non-regressions. Enforcement now: source divergence means a different protected program, so the result is honestly "incomparable" (match forced False, divergence recorded, attack never even runs) rather than misreported; binary divergence is annotated on the result since new-build regression testing legitimately changes the binary but consumers must see that it changed. Witnessed end-to-end: divergent source -> incomparable + match False. 19/19 existing attack-replay tests green. Pins at tests/test_linefix_replay_hashes.py.

- **LA-315 high FIXED**: the attack corpus was an inflated keyword census — entries created for the first mere keyword occurrence per file regardless of context, test files double-scanned into parallel categories, and release confidence converted the resulting keyword density into a score. Root restructure: entries carry evidence_kind provenance; keyword-scan hits are informational mentions excluded from the severity distribution and attack counts; attack-report entries are documented_analysis; scan_test_files skips files the repo scan already covered; total_attacks counts documented analysis with keyword_mentions reported separately. Scorer-side inversion closed: zero assessed evidence returned PERFECT confidence — now fails closed at 0.0. Two pre-existing tests pinning the census semantics and two pinning the zero-evidence inversion reconciled with documentation. 40/40 corpus+confidence tests green. (Regression pin coverage is in the updated test files themselves.)

- **LA-319 high FIXED**: attack-surface enumeration walked every .py under the repo with no exclusions — including ~1 GiB of generated stego fixtures — and four category scans re-read that corpus; fs_patterns also contained "open(" twice, doubling every open call in the entry census and risk counts. Duplicate removed; the walk now prunes generated/evidence trees (build/builds/fixtures/evidence) and caps files at 200KB (larger .py files are machine-generated artifacts, not the tool's attack surface). Witnessed: zero files under pruned directories, real source still enumerated. Pins at tests/test_linefix_attack_surface_enum.py.

- **LA-240 medium FIXED**: the AST-parity farm upload was written to the fixed predictable name `.nx_farm_payload.py` in the operator's source directory with a plain `open(..., "w")` — a planted symlink there was followed into an arbitrary overwrite and an existing operator file silently clobbered, bypassing the module's own secure-temp pattern. Root fix: the parity payload is written through `obfuscator.secure_temp.secure_write_temp` (O_EXCL random name, mode 0600, system temp dir); nothing keyed off the local filename since the farm upload is remote-renamed `payload.py`, so the change is behaviourally neutral otherwise. Reconciled a pre-existing broken pin in tests/test_runner_attest.py that matched the exception-path temp cleanup instead of the finally-block one (failing on master before this fix). Witnessed: distinct random names, mode 0600, content integrity, O_EXCL refusal of planted symlinks. 56/56 farm/attestation tests green. Pins at tests/test_linefix_farm_tmpfile.py.

- **LA-320 high FIXED**: attestation attack-surface scan was hard-coded to scripts/tee and scripts/sgx — neither directory exists — so the attestation category was empty by construction and threat coverage received a false absence of attestation attack surface. Now scans the pruned Python tree plus Rust runtime source; witnessed 807 entries including obfuscator/attestation.py where there were zero. 29/29 attack-surface tests green. Pins at tests/test_linefix_attestation_scan.py.

- **LA-1017 medium FIXED**: symbolic path estimates were `2 ** count(If/IfExp)` capped arbitrarily at ten branches with a mixed-type string sentinel, ignoring loops, exceptions, recursion, and boolean short-circuit state while claiming to be a symbolic path analysis. Root fix: genuine structural control-flow decision analysis in scripts/verification_diversity/diversity.py — per-scope decision counting across all categories (if/ifexp, bool short-circuit operands, except handlers, match cases, comprehension conditions, loops), direct+indirect recursion detection over the module call graph, loops/recursion honestly flagging `paths_input_dependent` rather than being silently bounded, and a type-consistent saturated `abstract_path_bound` explicitly labeled as the zero-or-one-iteration model. Syntax-error modules fail honestly as parse_failed instead of crashing the pass. Witnessed: loop module flagged input-dependent with correct decision count, mutual recursion a<->b detected, boolop/except/match/comprehension categories all counted, flat module exact bound 2. Pin: tests/test_linefix_symbolic_paths.py (7).

- **LA-321 high FIXED**: hybrid benchmark overall success was computed as 1-(1-max(stage_successes))² — mathematically two independent retries of only the EASIEST phase — reporting 0.99 attacker success even at zero measured complexity and independent of the input artifact. Now the documented sequential model: every phase must succeed, overall probability is the product (0.40 at empty metrics). The stale ordering test asserted hybrid > ai-only which held only under the inflated model; reconciled — under honest semantics the ordering is input-dependent, both must be valid probabilities. 9/9 hybrid-bench tests green. Pins at tests/test_linefix_hybrid_bench.py.

- **LA-1022 medium FIXED**: malformed non-UTF8 proof bytes crashed verification — the deserialization try included `proof_data.decode("utf-8")` but the exception tuple omitted UnicodeDecodeError and certificate-parser ValueError, so binary garbage in a proof section raised out of verify() instead of producing a clean rejection, violating the trust anchor's robustness requirement. Root fix: exception surface broadened to ValueError (covers UnicodeDecodeError + JSONDecodeError + parser value errors) with KeyError/TypeError for missing/wrongly-typed fields. Witnessed: non-UTF8 proof bytes now produce 'Proof deserialization failed' clean failure where UnicodeDecodeError previously escaped; truncated multibyte, malformed JSON, wrongly-typed fields all reject; valid chain unaffected. Pin: tests/test_linefix_verifier_robustness.py (5).

- **LA-323 high FIXED**: LLM benchmark metrics are all defined as "higher = easier to reverse", but the report averaged raw values into bars where higher renders green as protection quality — easily-reversed artifacts scored high/green, an inversion of the evidence. The displayed score is now protection resistance (1 − ease) with the semantics labeled, and per-metric raw values stay visible labeled as ease. Witnessed: high-ease → resistance 0.125, low-ease → 0.875, ordering correct. Pins at tests/test_linefix_llm_inversion.py.

- **LA-325 high FIXED**: decompilation-resistance scoring rewarded invalid and untested artifacts — unparseable protected source returned score 1.0, and when no decompiler was installed the artifact still received static construct credit plus a fabricated 0.3 baseline for a test that never ran. Root fix: unparseable source is invalid evidence scored 0.0 with an explicit invalid marker; untested artifacts score only measured static constructs with decompiler_tested marked honestly; the +0.3 resistance credit now requires the decompiler to have actually run and failed. Witnessed: unparseable → 0.0/invalid, valid plain source never fabricates full credit. Pins at tests/test_linefix_decompile_resist.py.

- **LA-244 medium FIXED**: the verification gate's documented contract ("fail only on real divergence; crashes/timeouts/unreadable artefacts are inconclusive") could not operate because test_command collapsed execution failure and output mismatch into one status='FAIL', and — because the comparison only runs when both sides execute cleanly — a crash also read as match='MISMATCH' (empty comparison). Missing files returned None and the gate's `if res:` guard dropped the variant from the table entirely. Root fix: machine-readable verdict taxonomy — PASS/FAIL only when both sides ran and outputs were actually compared (FAIL = genuine divergence, still fatal), INCONCLUSIVE for crash/timeout/error/unreadable with match='N/A' so missing evidence never masquerades as mismatch; missing files return an INCONCLUSIVE record instead of None. The packed-artefact refusal message now reports both status and match. Witnessed behaviorally: identical outputs → PASS/MATCH, divergent outputs → FAIL/MISMATCH, crashing artefact → INCONCLUSIVE/N-A, erroring original → INCONCLUSIVE, missing file → INCONCLUSIVE record. Pins at tests/test_linefix_inconclusive_verdict.py.

- **LA-327 high FIXED**: AI-layer benchmark counted every prose occurrence of ground-truth words as recovered symbols — main/cached/classify/deliver are common English, so explanation or even negation inflated recall and could flip cracked to true with no actual recovery. Recovery credit now requires structural identification (the model's names field); unparseable prose-only answers score honest zero recall rather than noise credit. Witnessed: prose mention of 4 ground-truth words → 0.0, structural identification of 2/12 → 0.167. Pins at tests/test_linefix_symbol_recovery.py.

- **LA-1023 medium FIXED**: the verifier was not independent of the obfuscation pipeline — optional re-verification imported scripts.proofs.proof_carrying (the producer's proof machinery) and chain parsing/validation imported scripts.certificates, so a compromised pipeline could compromise the verifier's proof logic, voiding the independence the package docstring promises. Root fix: implementation independence — new verifier-local modules scripts/verifier/independent_chain.py (certificate parsing + hash-chain validation, stdlib only) and scripts/verifier/independent_smt.py (expression-bound equivalence re-verification implemented directly on z3); standalone_verifier imports no producer proof/certificate logic anywhere in the verification path. Honest residual scope documented: producer-side inject_proof_section write functionality in binary_reader is explicitly labeled outside the verification trust boundary; full deployment independence requires separate distribution, which the dependency-minimality now permits. Witnessed: x+x ≡ 2x over BV8 reverifies True, forged 3x claim fails closed end-to-end through verify(re_verify_proofs=True), missing bindings/parse garbage fail closed, 51 pre-existing verifier/proof tests green. Pin: tests/test_linefix_verifier_independence.py (6).

- **LA-328 high FIXED**: all three benchmark provider clients passed API keys in curl argv as -H 'Authorization: Bearer <key>' — visible to every local process through the process list for the request's lifetime. Secret headers now travel in a curl config read through an inherited pipe fd (-K /dev/fd/N with pass_fds): the secret never appears in argv and never touches disk (stdin was already taken by the POST body, and tempfile-config would have traded process-list exposure for disk exposure). Witnessed: argv carries only the fd path, secret never in argv, config correct through the pipe. Pins at tests/test_linefix_curl_secret.py.

- **LA-1026 medium FIXED**: CLI verification arbitrarily truncated subcommand coverage — only the first 25 discovered subcommands were invoked, so flags unique to later subcommands were never observed while results read as complete. Root fix: truncation cap removed entirely — every discovered subcommand is exercised, with the independent subprocess invocations running concurrently in a bounded worker pool (SUBCOMMAND_WORKERS=8) so wall time stays bounded by parallelism and the existing per-call timeout rather than by sacrificing coverage; results now disclose subcommands_exercised per module. Witnessed end-to-end: synthetic CLI with 30 subcommands (beyond the old cap) has all 30 helps exercised, every flag advertised, status OK, rc 0. Pin: tests/test_linefix_cli_coverage.py (2).

- **LA-331 high FIXED**: the Kern agent benchmark placed Authorization: Bearer <KERN_API_KEY> directly in curl argv — readable by other local users from the process list for the request's lifetime. Same root fix as LA-328 via the shared helper: the key travels in a curl config through an inherited pipe fd, never in argv, never on disk. Pins at tests/test_linefix_kern_curl_secret.py.

- **LA-246 medium VERIFIED FIXED (by removal)**: the trust-launcher feature whose generated batch/shell launchers interpolated payload/output filenames into command text without escaping (`python "{filename}" %*`, macOS shell) was removed entirely by operator directive in 2dba7145 ("nothing that weakens the end user's machine may exist in the product") — generate_trust_launchers, generate_dummy_cert, the call sites, exports and UI rows are gone from the tree. Verified absent; regression pin against reintroduction of the unescaped-interpolation shape at tests/test_linefix_launcher_escape.py.

- **LA-330 high FIXED**: the Kern agent benchmark copied artifacts byte-for-byte into the tool sandbox and returned file windows/string matches directly as provider-bound traffic, while artifacts can embed licence keys or credentials — violating the repository's redaction requirement. Root fix: every tool result passes through a credential matcher built from the repo's benchmark-secret collectors (env + licence-derived) before entering the provider-bound message chain or stored evidence excerpts; the stored raw answer is redacted likewise. Redaction is identity when no secrets are known. Witnessed: embedded synthetic secret detected by the matcher, clean text passes through. Pins at tests/test_linefix_provider_redaction.py.

- **LA-248 medium FIXED**: subprocess.run(timeout=...) raises TimeoutExpired, but none of the adversarial loop's three wrappers (rebuild_payload, run_benchmark, check_regressions) caught it — a single timed-out build/benchmark/test terminated the entire loop, bypassing the retry/rollback logic and the explicit max_bench_failures accounting. Root fix: each wrapper now catches TimeoutExpired and converts it into that step's ordinary failure result — build False (rollback path), benchmark {"results": {}, "_failed": True} (feeds max_bench_failures), regression False (rollback path). Witnessed behaviorally with monkeypatched timeouts: all three return failure rather than raising; non-timeout rc semantics preserved. 18/18 existing adversarial-loop tests green. Pins at tests/test_linefix_loop_timeouts.py.

- **LA-1029 medium FIXED**: component installation check conflated importability with protection availability — ten hard-coded imports, ImportError-only capture (any other runtime exception aborted the whole check), no interface/instantiation/config/wiring validation, vacuous "all available" claim covering a fraction of the protection tree. Root fix: layered verification matrix in scripts/verify_advanced_protection.py — per-component importability with TOTAL exception capture (one broken component never aborts others), interface-completeness checks on the public symbols the pipeline depends on, deterministic trivial-argument instantiation probes (function-based modules honestly labeled as having no instantiation surface), feature resolution through the canonical shadow_config layer, and pipeline-wiring evidence. Verdict is meaning-bearing: UNAVAILABLE only fails the run when the shipped config enables the feature. Coverage honestly disclosed: 22 verified components enumerated against the 102-module protection tree. Witnessed: RuntimeError-at-import module reported unavailable without aborting a healthy sibling; interface missing/not-callable reported; probes genuinely instantiate; real tree verifies rc=0. Pin: tests/test_linefix_protection_availability.py (6).

- **LA-334 high FIXED**: lowering benchmark parity compared only thunk return values, but mutating list/dict/set methods return None — _eq(None, None) passed even for a shim that dropped the mutation entirely. 18 mutating cases now use a mutation-observing cell returning (result, receiver) so parity covers post-mutation receiver state. Witnessed: correct append → (None, [1, 2]) vs dropped-mutation → (None, [1]), detectable; correct implementations still pass. Pins at tests/test_linefix_lowering_parity.py.

- **LA-249 medium FIXED**: --mode full|patch was accepted and forwarded into _build_llm_prompt but never used — patch mode emitted exactly the full-mode prompt and behaviour, a documented no-op. Root fix: the modes now mean what the flag always advertised — "full" asks for the complete rewritten file; "patch" asks for a unified diff (---/++/@@ format suitable for patch/git apply) of just the deobfuscation edits, and main() writes it as a deobfuscation_<name>.patch artifact rather than saving it under the whole-file deobfuscated_ naming; CLI help text updated to describe the real semantics. Witnessed: full and patch prompts differ materially, patch prompt demands unified-diff output, both embed the source, patch artifact naming distinct. Pins at tests/test_linefix_patch_mode.py.

- **LA-1042 medium FIXED**: uarch cache geometry and RDTSC implementation were technically incorrect in two ways. (1) _get_rdtsc() merely loaded libc and returned None unconditionally — RDTSC is a machine instruction, not a libc export — so all timing silently used perf_counter_ns while the code read as hardware timestamping; root fix builds a genuine x86-64 rdtsc trampoline (rdtsc; shl rdx,32; or rax,rdx; ret) in executable memory via mmap, with honestly disclosed fallback (rdtsc_backend()) on non-x86-64 or W^X hosts. (2) Bit loops used 8/16-byte strides with 64-byte cache lines — consecutive iterations revisited the SAME line, so both bit values produced few-KB L1-resident footprints and the L1/L2 timing differential never existed; strides are now one full cache line so footprints are exactly L1-scale (0-bits) vs L2-scale (1-bits). Witnessed on host: trampoline active and monotonic (TSC-scale reads), strides=={64} in embedded output, footprints exact, deterministic extraction round-trips 'hi', timing extraction recovers 'hi'. Pin: tests/test_linefix_uarch_geometry.py (5).

- **LA-337 critical FIXED**: benchmark-integrity verification never compared against a persistent baseline — fresh verifier each run, detectors always returned baseline_set, near-perfect score printed regardless. Root fix (completed this session): the baseline persists in .integrity_baseline.json — first run establishes it honestly, later runs perform the real comparison; added files now carry a score penalty (15pts, attacker injection was previously unpenalized). Witnessed end-to-end: run1 baseline_set, run2 with tampered+injected files → statuses tampered+added, score 65.0; clean second run stays 100. Pins at tests/test_linefix_integrity_baseline.py.

- **LA-340 high FIXED**: junk injection, subset-sum insertion, and MBA slot insertion all anchored on the naive find("\nstatic ") the shared helper documents as wrong — byte-zero declarations missed, struct bodies spliced into, junk injection silently no-oping, MBA fallback splicing file-scope slots after the first newline potentially inside a function. All three sites now delegate to _declaration_anchor (depth-0, template/struct-aware, always valid). Witnessed: byte-zero static anchored at 0, struct body avoided. Blast: test_c_transform 16/16 green. Pins at tests/test_linefix_decl_anchor.py.

- **LA-1043 medium FIXED**: uarch detection executed untrusted source and hid all failures — exec(source, local_ns) ran arbitrary payload code (side effects included) inside the analysis process, and every exception was swallowed as zero deltas so malformed/malicious input was indistinguishable from absent evidence. Root fix: extraction NEVER executes artifact code — the harness is fully described by integer parameters, so _parse_harness validates buffer size plus per-bit count/stride/offset/xor structure (absent vs ok vs malformed honestly distinguished) and _run_harness measures the artifact's exact memory-access pattern in the extractor's own loop; resource ceilings (64MiB buffer, 64M total iterations) cap verifier-side exhaustion from attacker-chosen parameters; malformed harnesses log ERROR (trips error-count gates) instead of vanishing as silence. Witnessed: embedded payload with open()-side-effect never executes during extract_via_timing/measure_timing_signature/detect end-to-end while 'hi' still recovers; malformed harness errors where genuine absence stays quiet; huge iteration counts rejected in milliseconds. Pin: tests/test_linefix_uarch_noexec.py (7).

- **LA-342 high FIXED**: the subset-sum checker returned 0 on malloc failure, and predicates are ANDed into real branch conditions — memory pressure silently skipped real code, violating the always-true opaque-predicate invariant. Allocation failure now returns true, the only semantics-preserving outcome when the check cannot run. Pins at tests/test_linefix_subsetsum_alloc.py.

- **LA-250 high COMPLETION FIXED**: the original LA-250 fix (688e1444) renamed accesses consistently but left the attribute-STRING interface proof-gated — setattr(obj, "<member>", v) on an unproven receiver kept the original name while every dotted access looked up the renamed one, recreating the exact guaranteed-AttributeError breakage one level down (two pre-existing semantic pins failing red on master demonstrated it: test_unproven_receiver_attribute_is_preserved, test_external_attribute_with_internal_spelling_is_preserved_per_receiver). Completion: getattr/setattr/hasattr/delattr string literals now rename under the same all_member_names consistency rule as dotted accesses — strings naming no class member stay pure data and are untouched. Witnessed behaviorally: setter/getter/hasattr round-trips through the rename, the duck-typed collision case round-trips (5, 9), the audit reproduction prints 1; all 32 renamer tests green including the two previously red pins (no reconciliation needed — their behavioral assertions hold under the completed rule). Pins at tests/test_linefix_attrstring_consistency.py.

- **LA-1047 medium FIXED**: entanglement path history grew without bound — every decision appended to path_history and _decisions with no retention limit, so long-running protected programs accumulated memory linearly in uptime while nothing consumed more than counts/uniques/recent entries. Root fix: bounded diagnostic windows (documented HISTORY_RETENTION=4096, amortized truncation at 2x) plus exact counters — _path_count/_unique_paths in EntangledState, _decision_count in FlowEntangler — so summary semantics stay exact while memory is uptime-independent; unique-path tracking is proportional to distinct program paths (inherent), never to uptime. Witnessed: 100k decisions leave history bounded at ≤8192 entries with path_count exact, state evolution byte-identical across the retention boundary, small-case observable contract (path_history == [1, 2]) unchanged, 14 pre-existing flow-entangle tests green. Pin: tests/test_linefix_entangle_retention.py (5).

- **LA-344 high / LA-345 high FIXED**: the certificate CLI fabricated certificates — synthesized pass(input) text, hard-coded equivalent:True, validated defaulting True, no pass or prover ever run; and validate_chain accepted unvalidated/failed proofs with empty chains vacuously validating. Root fix: empty chains are invalid; CLI verification is attestation-gated (verify_proofs=True everywhere); the demonstration generator now emits honestly self-attested certificates (validated=False, affirmative verdicts removed). Witnessed: generated demonstration chain is now honestly REJECTED by verify (rc=1), empty chain invalid. Pins at tests/test_linefix_certificates.py.

- **LA-348 high FIXED**: cache population printed "attestation: skipped" when gh/token was absent and installed the unauthenticated binary into the verified cache anyway — tooling absence silently downgraded the operator-side trust root. Now fails closed: refuses with nonzero exit unless the operator explicitly sets CI_CACHE_ALLOW_UNATTESTED=1, and even then the output honestly says UNATTESTED. Pins at tests/test_linefix_cache_attestation.py.

- **LA-252 medium FIXED**: canonical config resolution applied bool() to raw JSON values, so malformed truthy values ("false", "0", "yes", 1, containers) resolved enabled — a malformed edit could only ever enable the master gate/features, never disable them, inverting the documented malformed-input rule. Root fix: _strict_bool coercion — only a real JSON boolean counts; anything else is malformed and resolves off (the schema validator independently refuses malformed configs at build time, so this only affects ad-hoc consumers). Applied uniformly to namespace_enabled/master gate, feature union votes, schema-default posture values, and the extras gate. Union semantics preserved: a real true in either table still wins. Witnessed: "false"/"0"/1/"yes"/containers all resolve off, real booleans unchanged. 74/74 config resolution tests green. Pins at tests/test_linefix_config_malformed.py.

- **LA-253 medium FIXED**: resolve_features tolerated a malformed main features table (isinstance check) but called .items() directly on extras.features whenever truthy — a malformed JSON list/string crashed resolution with AttributeError instead of resolving absent under the module's own rule. Now guarded by isinstance exactly like the main table. Witnessed: list/string/null extras.features resolve absent without raising; resolve_extras view normalizes to {}. Pins at tests/test_linefix_config_malformed.py.

- **LA-1055 medium FIXED** + **LA-1056 medium FIXED** (joint): ZK config handling. LA-1055 — any exception reading/parsing config JSON was swallowed and state_file fell back to the CONFIG path itself; syntax errors, permission failures, wrong types, and missing files were indistinguishable, leaving protection posture undefined while the operator believed ZK binding active (exactly the module's own documented bypass). LA-1056 — require_online/proof_cache_size accepted arbitrary JSON types and values including negative cache sizes. Root fix: fail-closed schema validation — ZKStateConfigError raised on unreadable/malformed/missing config files, non-object documents, wrong types, out-of-bounds cache sizes [1, 10^6], and unknown keys (misspellings never silently ignored); absent state_file honestly defaults to offline mode instead of aliasing the config path. Witnessed: malformed JSON/missing file/negative size/stringly-bool all raise with clear reasons; valid configs load unchanged; 37 pre-existing zk_state tests green. Pin: tests/test_linefix_zk_config.py (9).

- **LA-256 medium FIXED**: argparse used const="fail" for bare --validate, so the no-value form was silently fail-strict — while the help text implies the bare form is the non-fatal spelling ("'fail' ALSO aborts") — leaving no documented non-fatal spelling and aborting routine validation runs (including the CI lanes, which invoke it bare) contrary to the CLI contract. Root fix: bare --validate now means non-fatal validation (const="true"); fatal validation is exactly and only --validate fail; boolean spellings true/yes/1/false/no/0 are accepted explicitly and the error message lists the real spellings; help text and generated docs/CLI.md updated. --package all deliberately keeps fail-strict validation (pinned). Witnessed: bare/true → validate without validate_fail, fail → both, garbage still refused. 24/24 package/validate/lane tests green. Pins at tests/test_linefix_validate_flag.py.

- **LA-355 high FIXED**: watermark-strip/tamper probes mutated artifact bytes after self-check stamping, so the outer Merkle/HMAC gate always fired first — both probes passed even with watermark enforcement entirely removed. Root fix: probes re-zero the self-check slots and re-stamp after mutation, so the outer integrity layer passes and the watermark gate alone decides. The stamper deliberately no-ops on stamped artifacts (double-stamping would corrupt the hash filter), hence the re-zero. Witnessed: pre-fix death carried a merkle diagnostic on stderr; post-fix death is the silent watermark kill (stderr empty), rc 137, payload never runs, both probes PASS. Pins at tests/test_linefix_wm_probe_isolation.py.

- **LA-264 medium FIXED**: the skip messages for the self-check and independent-review verification stages told operators to run --verify self-audit / --verify independent-audit — spellings the parser rejects with "unknown name" (the catalog names are self-check and independent-review), so the in-product remediation guidance was unfollowable. Messages corrected; comprehensive audit of all 43 --verify spellings referenced in messages confirms the rest are valid catalog names. Pin asserts every message-referenced spelling is parser-accepted and witnesses that the old spelling really raises. Pins at tests/test_linefix_verify_guidance.py.

- **LA-1067 medium FIXED**: scorecard workflow requested id-token: write although publish_results is false — dead OIDC privilege contrary to the file's own documented least-privilege rationale (the token exists only to authenticate publication to the OpenSSF API). Root fix: elevation removed; permissions are now exactly security-events:write + contents:read. Pin: tests/test_linefix_workflow_gates.py.

- **LA-1070 medium FIXED**: dependency-review coverage narrower than the umbrella claims — the gate fired only on pull_request targeting master, so dependency changes reaching the repository through direct pushes (this project's dominant integration path) or merge queues passed unreviewed. Root fix: triggers extended to push master/main and merge_group alongside pull_request. Pin: tests/test_linefix_workflow_gates.py.

- **LA-1074 medium FIXED**: portable-deep comments contradicted actual triggering — claimed on-demand/weekly execution for cost control while all-checks.yml invokes the workflow through workflow_call on every push (no schedule trigger exists). Root-cause diagnosis from git history: commit 5b49849b ("Every tier runs on every push: I measured the cost wrong") is the operator's deliberate reversal of the cost-control design, so the documentation was the stale half; comments corrected to describe reality. Pin: tests/test_linefix_workflow_gates.py (4 total).

- **LA-357 high FIXED**: claim-evidence cross-referencing was self-certifying and type-blind — only .py files were opened (README/docs/proofs invisible), the file containing the claim counted as its own evidence, generic keys matched unrelated filenames, and has_implementation required only arbitrary def/class text. Root fix: the claim's own file is excluded by absolute path; documentation evidence covers .md/.rst/docs files; proof evidence covers certificates/proof artifacts; filename matching requires minimum key specificity; and evidence must actually reference the claim text/key — a matching filename alone is coincidence, not support. Witnessed: claim file alone yields all-false, independent test counts, markdown documentation now visible. Blast: 13/13 existing claim-verifier tests green. Pins at tests/test_linefix_claim_evidence.py.

- **LA-265 medium FIXED**: _stage_seed claimed to derive per-stage values "so two stages do not share a stream" but hashed only the base seed with no stage identity — every caller (reasoning-traps, function-intent, oram) received the same integer, sharing correlated deterministic streams in seeded builds. Root fix: stage identity is now a mandatory parameter mixed into the hash; empty identities are refused (they would recreate the defect); all three call sites pass distinct stage names. Witnessed: distinct seeds per stage, reproducible per (base, stage), distinct across base seeds, fits the ORAM to_bytes(8) consumer, unseeded fallback unchanged. Pins at tests/test_linefix_stage_seed.py.

- **LA-1076 medium FIXED**: Makefile hid strip failures with shell error suppression — `-strip` commands meant missing/broken strip tools never failed the target, so builds completed without the documented stripping step the relay integrity chain explicitly depends on (integrity CRC computed post-strip). Root fix: strip is a hard build step with correct per-target tools — native uses $(STRIP), Windows cross uses x86_64-w64-mingw32-strip, ARM cross uses aarch64-linux-gnu-strip (host strip on foreign-format binaries is itself a failure mode, not a fallback); no dash-prefix suppression anywhere, manual strip target no longer discards stderr. Witnessed: make -nB core emits bare `strip build/nixon_core.so`, make -nB relay-win emits the mingw cross-strip. Pin: tests/test_linefix_makefile_strip.py (3).

- **LA-359 high FIXED**: the build's claim audit derived scan_root from args.payload — auditing the payload's directory instead of the codebase making the claims (same class as LA-297/305), vacuous for payloads in empty temp dirs. Scan root is now the repository root, and both the detector and the evidence walker prune generated/evidence trees (re-bench, build, etc.) with a 200KB file cap — full-tree scan feasible at ~1.2s/pattern, evidence walk 0.13s. Witnessed: 123 real claim matches found in the codebase. Blast: 13/13 existing tests green. Pins at tests/test_linefix_claim_scan_root.py.

- **LA-1078 medium FIXED**: docker-compose injected `MASTER_KEY` broadly into builder and tester container environments — visible to every child process, crash dump and diagnostic env print. Root cause discovery: nothing in the repo consumes `MASTER_KEY` at all (git grep: only docker-compose.yml and docs mention it; per-build key material is generated inside the pipeline by key_emit, and artifact signing uses `NIXON_SIGN_KEY`/`NIXON_ARTIFACT_ED25519_KEY` scoped to the signing invocation), so the injection was pure exposure with zero benefit. Root fix: removed the key from both service environments entirely, documented the scoping rule in the compose file (any future signing lane must use compose `secrets:` bound to that one service), updated docs/DOCKER.md. Pin: tests/test_linefix_compose_keyscope.py (3) — parses the yaml structurally and asserts no key/seed material in any service-wide environment block.

- **LA-360 high FIXED**: adaptive classification reported per-function pass selections (vm_compile/jit_compile/rop_compile/oram_compile) that never execute — no per-function compile application machinery exists; only ast_obfuscate-derived booleans ship as global pipeline options. Report entries now separate applied_passes from advisory_only_passes with an explicit integration boundary, and the operator-visible print shows "(advisory only, not applied: ...)". Same honest-scoping pattern as LA-274/284/299/300/301. Pins at tests/test_linefix_adaptive_honesty.py.

- **LA-1081 medium FIXED**: extract_blob.py reset `rc = 0` at the tail of every platform loop iteration, so a later valid platform erased earlier truncation/malformed/refusal failures — automation treated malformed artifacts as fully analyzed. Root fix: removed the reset; rc is now sticky, any failure fails the run. Witnessed with a synthetic artifact: truncated NXS1 platform sorted before a valid one now exits 1 (previously 0), all-valid artifact exits 0, unsafe platform key with valid later entry exits 1. Pin: tests/test_linefix_extract_rc.py (3).

- **LA-1083 medium FIXED**: safe_parse.extract_strings latin-1-decoded the ENTIRE run when any byte was invalid UTF-8, corrupting valid UTF-8 identifiers/secrets in the same run into mojibake that evades exact needle matching. Root fix: primary decoding is UTF-8 with errors="replace" (valid sequences byte-exact, bad bytes become U+FFFD); runs that are not valid UTF-8 additionally yield their latin-1 decoding as a SEPARATE candidate string, honoring the probe's deliberate over-inclusiveness without any decoding corrupting another. Corrected the module docstring, which falsely claimed both decodings already used errors="replace". Witnessed: mixed run `café_xval`+\x80+`secrét_key` yields primary with both valid identifiers byte-exact plus U+FFFD, and the mojibake latin-1 decoding only as a separate second candidate. Pin: tests/test_linefix_safeparse_utf8.py (3).

- **LA-266 medium FIXED**: four distributed-protection research phases ran hard-coded canned inputs while logging as enabled protection — cross-process bound fragment_0..2 bytes, distributed VM executed three fixed arithmetic instructions (42+10), multi-host assigned func_a/func_b/func_c, recovery prevention partitioned twenty synthetic instruction strings — all unrelated to the artifact. Root fix: shared _payload_demo_inputs() extracts demonstration inputs from the REAL payload — byte chunks tiling the payload file for cross-process binding, actual payload functions and their call-reference edges for multi-host graphs, the payload's own integer constants as VM-representable arithmetic, and statement-structure descriptors for recovery prevention. Empty/unreadable payloads degrade to honestly-logged empty inputs with NO canned fallback. The distributed-VM manifest now carries integrated: False + evidence_scope: machinery_demo_simulation + program_source, and logs state the simulation scope — payload-derivation makes the demonstration artifact-relevant but these phases integrate nothing, and now say so. Witnessed: payload functions/edges/constants/structure flow through the helper, full payload tiling, canned shapes gone. 106/106 distributed tests green. Pins at tests/test_linefix_demo_inputs.py.

- **LA-1087 medium FIXED**: selfcheck_bypass.py and selfcheck_bypass2.py created tempdirs, copied the protected artifact and licence into them, and never cleaned up — sensitive licence files and artifact variants persisted after probe exit. Root fix: every tempdir is removed in a finally immediately after its run completes (shortest possible sensitive-material lifetime, no reliance on exit handlers), with loud stderr warning on cleanup failure via _rmtree_or_complain — silent best-effort would recreate the same leak shape quietly. Witnessed end-to-end: both probes run in subprocesses against a synthetic artifact+licence with TMPDIR pointed at a test scratch — zero sc-*/bypass-* dirs survive, no licence bytes anywhere in the scratch tree. Pin: tests/test_linefix_selfcheck_cleanup.py (3).

- **LA-1089 medium FIXED**: time-to-recovery correctness reduced algorithm understanding to keyword overlap — quoting two distinctive markers while misunderstanding the algorithm counted as recovery. Root fix: markers are demoted to a measurability pre-filter; correctness now requires a semantic judge verdict (judge_answer: a comparison prompt handed BOTH ground truth and candidate, strictly easier than recovery, requiring correct transformations/inputs/outputs/ordering, explicitly rejecting constant-quoting). compose_verdict is the pure composition: correct = prefilter AND judge, any judge failure fails closed and is reported as such. Witnessed end-to-end with a mocked model: marker-rich answer rejected by judge yields time_to_recovery_s None while prefilter evidence is still honestly reported. Pin: tests/test_linefix_recovery_oracle.py.

- **LA-1090 medium FIXED**: budget_s was passed as per-attempt timeout to ai_probe.call, whose 3 retries plus backoff sleeps (5/15/25s) could stretch a 900 s budget past 2700 s — the stated attacker-cost budget was never enforced. Root fix: timeout is now a hard wall-clock deadline in ai_probe.call itself (all callers benefit): deadline computed once, each retry gets only the remaining time, backoff sleeps are charged against the budget and skipped when unaffordable. Defense in depth in time_to_recovery: answers arriving past budget count as not-recovered-within-budget (over_budget field, honest note). Witnessed: fake opencode binary sleeping 30s with timeout=3 and retries=3 returns in <8s (pre-fix shape ~29s). Pin: tests/test_linefix_recovery_oracle.py (7 total).

- **LA-362 high FIXED**: feature-classification wiring evidence was circular substring matching — the consumer corpus included classify_features.py itself (which carries the FEATURES catalog with every flag name), comments, docstrings, and catalog metadata tables, so even nonexistent flags reported wired=True. Root fix in four parts: (1) the classifier is excluded from its own consumer corpus; (2) comments are stripped via tokenize and multiword string tokens (docstrings/prose) dropped — mentions are not consumption; (3) the verify/research catalog literals are stripped from build.py since 'dest': 'dest' tables are textually indistinguishable from dynamic getattr consumption; (4) wired() is gated on argparse existence, with flag-family resolution so default-on features controlled by --no-X forms resolve correctly. Witnessed both directions: phantoms (--cpu-port, --proof-aware-optimizer, --dist-watermark, --verify-watermark-survivability) all False; real flags (--validate, --cfg-flatten family, --fragment-strings family) all True. Blast: 18/18 green including the pre-existing wired-detection suite. Pins at tests/test_linefix_wiring_evidence.py.

- **LA-318 medium FIXED**: replay refused to run unless BOTH binary_path and source_path existed, even though angr/ghidra/bninja/symbolic runners consume only the binary and the llm runner consumes only the source — a missing irrelevant input fabricated failed replay results instead of evidence. Root fix: explicit per-type input requirements (_BINARY_INPUT_ATTACKS/_SOURCE_INPUT_ATTACKS); each attack requires exactly what its runner consumes, unknown types pass through to the runner's own honest unknown-type failure. The LA-317 hash enforcement now tolerates the absent irrelevant input (uncomputable hash is no evidence of divergence). Witnessed behaviorally: binary-only attacks reach their runner with no source configured and vice versa, required-input refusals intact, no crash in hash recomputation. 22/22 attack-replay tests green. Pins at tests/test_linefix_replay_inputs.py.

- **LA-1093 medium FIXED**: algorithm_overlap decided recovery by lexical overlap after blocklists; numeric/structural markers were collected but not required, so a response describing the wrong construction scored high and the metric gave no evidence of semantic equivalence. Root fix: the semantic judge (judge_algorithm, shared with timing_probe — one oracle, moved into ai_probe to avoid circular import) is now the recovery determination `algorithm_correct`, run on every answer and fail-closed on judge error; overlap survives as an honestly-labeled corroborating statistic. This also rescues correct answers phrased in unanticipated vocabulary, which pure overlap buried as false negatives. Scorer version bumped ai_probe/2 → /3 so metric changes are distinguishable from model changes. Witnessed: wrong-construction answer with >0.3 overlap yields algorithm_correct False; correct answer in fresh vocabulary yields True. Pin: tests/test_linefix_overlap_oracle.py.

- **LA-1094 medium FIXED**: per_marker.loader_terms_matched was computed as gt_terms ∩ algo_terms, misattributing ANY matching payload term to loader vocabulary. Root fix: now intersects loader_vocab with the answer's terms — the field honestly evidences the model describing the wrapper. Witnessed: answer about "identity gate self-check loader" reports those loader terms while payload-distinctive terms (xval/sponge/shuffled) are never mislabeled. Pin: tests/test_linefix_overlap_oracle.py (4 total).

- **LA-370 high VERIFIED FIXED**: the fabrication defect is already closed in-tree by the LA-1549 corrective work — protections default fail-closed to False, requested flags are recorded as provenance only, only tracker-recorded application evidence sets the applied verdict. The audit's exact reproduction (trivial function + only opts.rop=True) now reports ROP coverage ratio 0.0 with requested=True honestly recorded; tracker-recorded evidence still yields honest 1.0. Regression pins at tests/test_linefix_coverage_fabrication.py.

- **LA-1097 medium FIXED**: patch_probe's execution environment copied only the Python artifact with no licence-path input or copying logic — licence-gated artifacts failed the control run for environmental reasons and produced no patch measurements. Root fix: probe_patch_redundancy accepts licence_path, threaded as NIXON_LICENCE into every run's environment (matching the loader's _nx_licence_key resolution) — never copied into the workdir, so no extra sensitive-material copies exist (LA-1087's lesson). Control failure on a licence-bound artifact is now diagnosed honestly: environmental (no token supplied) vs token-present-but-failed, with licence_bound/licence_supplied fields. Witnessed: synthetic licence-gated artifact runs control successfully with token supplied; without token the report says environmental-not-measurement. Pin: tests/test_linefix_patch_licence.py (3); existing test_patch_redundancy.py still green (4).

- **LA-324 medium FIXED**: the text summary rendering path averaged whatever numerics were present in LLM results with no provenance marker — an inconclusive fallback (static estimate / malformed response / all API calls failed) rendered as a bare avg=0.0000 {} line, indistinguishable from a real model verdict (the HTML path had been repaired in LA-1502/1502-adjacent work but the text path was missed). Root fix: the text path now mirrors the HTML provenance contract — inconclusive entries render "inconclusive (<source>) — no measurement" with no fabricated average; real verdicts render resistance (1 - ease) labeled as such, closing the LA-323 inversion in the text path too. Witnessed: static_estimate/malformed_response show provenance, real verdict renders resistance=0.2000 for 0.8 ease, fabricated zero-average shape gone. Pins at tests/test_linefix_report_provenance.py.

- **LA-329 medium FIXED**: report construction in the ai-layer benchmark unconditionally called `payload_path.relative_to(ROOT)` — for any `--payload` outside the repository this raised ValueError *after* the expensive build/model/runtime sweep, before results.json was written, destroying all evidence. Root fix: a `_rel_or_abs()` helper renders repo-relative paths when possible and the absolute path otherwise; both the payload path and the artifact path (which had a local try/except) now go through the one helper. Witnessed: outside-repo paths render absolute without raising; inside-repo paths stay relative. Pins at tests/test_linefix_ai_layer_outside_repo.py.

- **LA-1100 medium FIXED**: target ground truth hard-coded implementation details keyword scoring could reward without behavioral equivalence; behavioral test vectors were mostly absent. Root fix: every one of the 9 targets now carries `vectors` — concrete input/output pairs validated by EXECUTING the target source (validation caught two hand-computed errors in my own initial vectors: hierarchy pipeline 5376 not 8960, threaded_worker ordinals cover the whole item string), so ground truth is behavioral fact. judge_algorithm now receives the vectors as part of the ground truth it checks against — an answer whose described behavior cannot produce the input/output pairs fails equivalence regardless of shared vocabulary. Pin: tests/test_linefix_target_vectors.py.

- **LA-1099 medium FIXED**: target corpus was six small hand-written programs lacking concurrency, file I/O, error handling and larger class structures, so results did not generalize. Root fix: three new targets close the enumerated gaps — threaded_worker (threads+queue+exception-type-collecting error handling, deterministic by sorted join aggregation), file_processor (file I/O, capacity exception type, missing-file paths, larger stateful class), hierarchy (inheritance hierarchy with template-method polymorphism). Each carries spec-precise algorithms text (the equivalents discipline caught an underdetermined spec — sharpened threaded_worker scoring to whole-item ordinals) plus independently-written equivalents in equivalents.py (threadless fold, pathlib idiom, closure factories — zero identifier overlap) with EXPECTED_OUTPUT captured by genuinely executing the originals. Witnessed: tests/test_equivalents.py 31 passed including per-target output reproduction and zero-overlap independence for all 9 targets. Pin: tests/test_linefix_target_vectors.py (5, incl. corpus-coverage pinning).

- LA-375 (high): data_protector level-3 pass ordering hid sensitive locals from ORAM (virtualization rewrote plain-Name assignments first) -- root-fixed: sensitive detection now runs on the pre-virtualization tree, virtualization excludes ORAM-bound names, and ORAM storage switched from struct.pack('<q') (int64-only, died at runtime for 128-bit+ keys) to direct object storage correct for arbitrary-precision ints. Pins: tests/test_linefix_oram_pass_order.py (5).

- **LA-332 medium FIXED**: legacy `function_call` responses got mismatched tool-call IDs — the execution loop synthesized `call_<round>` while `_assistant_message` independently fabricated a different hash-based ID for the conversation history, so the tool response referenced an ID never present in the assistant turn the provider received (protocol errors / dropped tool context). Root fix: normalization happens exactly once per message in `_normalize_tool_calls(message, rounds)`; the execution path and the history entry share the same list objects, and `_assistant_message` no longer re-derives IDs. Witnessed: execution id == history id == `call_<round>` for legacy responses; provider-issued IDs pass through untouched. Pins at tests/test_linefix_legacy_call_ids.py.

- **LA-1103 medium FIXED**: memory-maps probe depends on /proc; on macOS/Windows every open raised OSError and it reported max_maps=0/rwx=0 — "no evidence found" when the truth was "probe cannot run here". Root fix: applicability reported up front (applicable=False with platform and honest note when /proc is absent); even on Linux a run with zero successful maps reads is measurement_failed=True rather than zeros, because a short-lived artifact exiting before the first read is unmeasured, not clean. Pin: tests/test_linefix_memory_platform.py (2).

- **LA-335 medium FIXED**: the native `next` benchmark reused one pre-created `iter([1])` object across all warmup/timing calls — the first call consumed it and every subsequent call raised StopIteration, which the broad outer try swallowed into `native_s = None`, silently disappearing the row into n/a. Root fix (two halves): (1) cases may now declare `nativargs_factory`, a per-call fresh-args producer — mandatory semantics for consumable arguments since the plain/shim thunks re-create their own state per call too; the `next` case uses it. (2) A native symbol that EXISTS but fails to execute now records `native_error` in the row (distinguishing implementation/harness error from legitimate absence), and the markdown renders `ERROR` cells instead of the silent triple-n/a; genuinely absent symbols remain clean n/a. Witnessed: the `next` case now produces native timings with `native_ok=True` across repeated calls; a raising kernel surfaces `native_error` in row and report. Pins at tests/test_linefix_native_consumable.py.

- LA-377 (high): deobfuscation IR dead-code analysis counted ordinary branch terminators as unreachable blocks (audit repro reported 3 dead blocks for 1) -- root-fixed: per-function CFG construction from terminator label references with BFS from the entry block; dead_code_blocks is now the true unreachable-block count. Pins: tests/test_linefix_ir_deadcode.py (5).

- **LA-1109 medium FIXED**: equivalents module contradicted its purity claim — the provenance comment said "reads no files" but equivalent_source() opened __file__, making verification depend on filesystem layout and impossible in frozen/import-only environments. Root fix: filesystem access eliminated entirely rather than the claim weakened — equivalent_identifiers() derives the identifier surface by module namespace introspection (functions/classes/uppercase constants), source_overlap consumes that set, and the idiom test in test_equivalents.py now walks bytecode co_names (which as a bonus cannot be fooled by docstrings quoting the original's idioms — docstrings are constants, not names, so the quoting trap is structurally impossible). verify_equivalents restructured accordingly. Witnessed: 26 passed in test_equivalents.py including the paraphrase-detection guard now exercised through introspected identifiers. Pin: tests/test_equivalents.py itself is the pin (updated in lockstep).

- **LA-1112 medium FIXED**: memory probe's timeout argument was accepted but never used — the only hard waits were fixed 30s process waits while sampling ran unbounded. Root fix: timeout is now a wall-clock deadline over the whole measurement (sampling stops at deadline, final process wait gets only the remaining budget, minimum 1s floor for a clean kill). Witnessed: 30s-sleeping artifact with samples=1000/settle=0.1 completes in <12s with timeout=3 (pre-fix shape: 100s+ sampling plus 30s wait). Pin: tests/test_linefix_memory_probe.py.

- **LA-1113 medium FIXED**: memory scan unioned hits across all samples — cumulative exposure over the whole run was reported as the documented "maximum simultaneous match count in any one sample", inflating results for values exposed in disjoint windows. Root fix: per-sample hit sets; headline secrets_recovered/names_recovered are per-snapshot maxima (the final memory pass and fd scan count as their own snapshots), cumulative exposure reported separately as secrets_cumulative/names_cumulative with hit lists, since it remains operationally interesting but must not be conflated. Pin includes invariant: per-sample max never exceeds cumulative, per-sample hits subset of cumulative hits. Pin: tests/test_linefix_memory_probe.py.

- **LA-1114 medium FIXED**: fd scan read up to 1 MiB of every non-device file the target held open — a hostile artifact could make the probe pull sensitive host files into the probe process. Root fix: every fd validated before reading — fstat must show a regular file, " (deleted)" paths skipped as un-scopable, resolved path must stay inside the artifact's own directory tree (the probe's operational scope), 1 MiB cap retained. Witnessed: canary secret placed only in an outside-the-tree file the artifact holds open but never reads is NOT recovered (pre-fix the fd scan itself would surface it). Pin: tests/test_linefix_memory_probe.py (3 total).

- **LA-1118 medium FIXED**: subset-sum MITM discarded half the witness — on a match it returned only the high-half combination, so the "solution" could not validate or reconstruct the subset (invisible because callers only tested non-None). Root fix: returns both halves concatenated as the full index witness, docstring now states the verifiable contract. Witnessed: multi-element target reconstructs exactly (found an alternate valid subset, still summing correctly — non-unique solutions are genuine); cross-half-required target solved; unsolvable returns None. Pin: tests/test_linefix_subsetsum_witness.py (3).

- LA-391 (high): cross-process worker binding zip-truncated every fragment to 32 bytes (fixed-width SHA-256 digest) -- root-fixed: counter-suffixed stream expansion covers the full fragment length, roundtrip-correct.
- LA-392 (high): transfer-state MACs did not bind fragment_id, so fragment-0 state replayed as fragment 1 -- root-fixed: fragment id inside both transfer and receive MAC inputs; audit reproduction now rejected, same-fragment positive control passes.
- LA-395 (high): multi-binary container metadata (original_len, next_fragment_id, key_id, container counts) was plaintext outside the AES-GCM AAD, so length-field tampering silently truncated reconstruction -- root-fixed: all per-fragment metadata and container counts bound into the encrypt/decrypt AAD; tampered shares now fail authentication and drop out, all-tampered reconstruction fails loudly. Pins for all three: tests/test_linefix_cross_process.py (5).

- LA-397 (high): no-cryptography fallback was PBKDF2-XOR with no authentication, so tamper resistance silently depended on an optional import -- root-fixed: stdlib HMAC-SHA256 over the same metadata fields the GCM AAD binds plus the ciphertext, appended as a tag; decryption verifies before any plaintext use. Witnessed in forced-fallback mode: positive control correct, one-bit mutation rejected loudly. Pins: tests/test_linefix_fallback_auth.py (2).

- **LA-1121 medium FIXED**: integer evaluator let raw ZeroDivisionError escape the documented ValueError contract and used Python floor semantics for FloorDiv while the expressions model C arithmetic (truncation toward zero) — answering a different arithmetic question. Root fix: _c_truncating_div implements C semantics exactly (sign-aware truncation) and raises ValueError("division by zero in artefact arithmetic") inside the validation contract. Witnessed: -7//2 = -3 (not -4), 7//-2 = -3, zero divisor raises ValueError never ZeroDivisionError, width contract intact. Pin: tests/test_linefix_integer_eval.py (3).

- **LA-1125 medium FIXED**: native-blob analysis fell back to the first truthy dict value when no linux key existed — an arbitrary platform's object silently analyzed and only afterward labeled, so cross-platform hardening claims could be based on the wrong object. Root fix: host-keyed selection mirroring the runtime's own key derivation (windows/darwin/android/linux from sys.platform+ANDROID_ROOT); when the host blob is absent the probe reports derived=False with embedded_platforms and an honest reason instead of substituting. Witnessed: artifact carrying only non-host blobs reports the embedded platform list and refuses derivation, single or multiple. Pin: tests/test_linefix_static_probes.py.

- **LA-1128 medium FIXED**: payload-section decoding never verified pack section count nor rejected missing/duplicate indices — a truncated or inconsistent pack produced a partial payload still reported as derived. Root fix: pack integrity validated before trusting any section (count present and matching section count, indices unique and exactly range(count)), per-section HMAC failure now carries the failing index, final verified==count re-checked — mirroring probe_section_decrypt's existing discipline. Witnessed with genuinely valid crypto fixtures (valid pack derives=True proving fixtures correct): duplicate indices refused, missing index refused, count mismatch refused. Pin: tests/test_linefix_static_probes.py (6 total).

- **LA-341 medium FIXED**: the subset-sum pass emitted its helper/arrays unconditionally and wrapped each `if` only with probability 0.2, so small inputs commonly got zero wrapped branches while `ss_predicates`/`transforms_applied` still recorded `subset-sum(3)` — dead helper code plus inflated transform evidence. Root fix: wrapping is decided BEFORE instance generation — eligible standalone `if` lines are scanned first; a source with none returns (source, 0) emitting nothing; when branches exist the pass guarantees at least one wrap; exactly as many instances are generated and emitted as branches actually wrapped, and the returned count is the true wrapped count. No dead helpers, no inflation. Two pre-existing pins enshrined the old dishonest accounting and were reconciled: `test_np_hard_transform.py` asserted count >= 2 / n == 3 on a fixture with exactly ONE eligible branch (now asserts the honest 1), and two `test_transform_solvers.py` pins used one-line sources with no wrappable branch at all (fixtures now contain a genuine standalone `if` line). Pin at tests/test_linefix_subsetsum_accounting.py.

- **LA-343 medium FIXED**: `_unescape_c` handled only a small mapping plus fixed-width hex/octal forms — standard escapes `\a \b \f \v \?` survived as literal letters, one/two-digit octal escapes as literal digits, and variable-length hex escapes misdecoded, so the encrypt/decrypt round trip preserved the WRONG bytes while the transform reported success (permanent string corruption). Root fix: full C-standard decoding — the complete simple-escape set, greedy 1-3 digit octal, greedy variable-length hex truncated to a byte (gcc/clang char semantics), unknown escapes follow compiler practice (drop backslash, keep character). Witnessed: `\a\b\f\v` decode to 07 08 0C 0B, `\1234` is `\123`+literal `4`, `\x4142` truncates to 0x42. Pin at tests/test_linefix_c_escape_decode.py.

- LA-399 (high): build logged key.hex()[:16] -- 8 bytes of the exact unlock keystream key into retained build logs -- root-fixed: derivation still exercised (machinery demo) but no key bytes are logged.
- LA-400 (high): remote-unlock build integration dropped server/client and persisted nothing while claiming configured -- root-fixed: honest integration boundary logged (research demonstration only, nothing persisted/integrated); misleading empty-directory claim removed. Pins for both: tests/test_linefix_remote_unlock.py (4).

- **LA-1136 medium FIXED**: payload-name scoring excluded names overlapping loader vocabulary (main inside __main__) from the numerator but kept them in names_total — full recovery was unreachable and the exclusion invisible. Root fix: exclusions computed as unmeasurable_names (same discipline as memory_probe), reported explicitly, and removed from the denominator; names_declared_total preserves the honest full count alongside. Witnessed: tiny's main reported unmeasurable, measurable names can reach full recovery. Pin: tests/test_linefix_run_scoring.py.

- **LA-1137 medium FIXED**: target names passed unvalidated to T.get — a typo terminated the run with raw KeyError after potentially completing expensive builds/probes. Root fix: all names validated against T.names() in main() before any work; argparse error lists valid targets. Witnessed: `--targets tinyy` exits rc 2 with the valid-target list, zero stdout (no work started). Pin: tests/test_linefix_run_scoring.py (3 total).

- **LA-346 medium FIXED**: `CertificateCollector._compute_hash()` fell back to `str(data)` for arbitrary objects — for AST/IR objects that is a memory-address rendering, so semantically identical inputs produced different certificate hashes across processes while the chain pretended to pin content (and distinct objects of a type with a constant str-form could collide). Root fix: canonical structural hashing — str/bytes hash directly, ast.AST nodes hash through the package's own structural `hash_ast()`, plain containers (dict/list/tuple/set/primitives) hash through a recursive canonical JSON serialization, and anything else raises TypeError: identity-dependent hashing is worse than no hash because it fabricates integrity evidence. All in-tree callers already pass str/bytes, verified. Witnessed: two separately parsed identical ASTs hash equal and match `hash_ast()`; dict key order is irrelevant; arbitrary objects refuse. Pins at tests/test_linefix_cert_hash_canonical.py.

- **LA-350 medium FIXED**: the fail-closed E2E check caught broad `Exception` and recorded `closed=True` — any implementation bug (TypeError, AttributeError, corrupted cache internals) inside `select_from_cache()` passed as intended fail-closed behavior without proving anything about the selection contract. Root fix: closed behavior is exactly (a) selection returns None, or (b) a `SelectionError`-taxonomy raise (NativeUnavailable and siblings — verified the full hierarchy is covered); any other exception records `closed=False` with the exception detail so the stage FAILS and surfaces the bug. Pins at tests/test_linefix_e2e_failclosed.py.

- **LA-351 medium FIXED**: flag-isolation lanes all wrote the same `-o build/<stem>_iso.py` staging file into the shared `build/` tree and expected the same canonical artefact, with every sidecar (manifests, blobs, configs, logs, kernels, fragments) persisting across lanes — residue from one flag could affect the next, so failures could not be attributed to the flag being exercised. Root fix: build output trees are now hermetic per lane. `scripts/common.py` honors an `NX_BUILD_DIR` environment override (default unchanged: `<root>/build`); `isolate_flags.py` creates `build/lanes/<flag>/` per lane and runs the builder with `NX_BUILD_DIR` pointing there, so the staging file, the canonical artefact, and every sidecar land in the lane tree and nothing is shared but the read-only source tree. The FAIL-artifact copy logic now reads from the lane dir. Witnessed: distinct lane dirs per flag, subprocess with NX_BUILD_DIR resolves BUILD_DIR there, default resolution unchanged. Pins at tests/test_linefix_flag_lane_isolation.py.

- LA-404 (high): distributed VM partition never enforced (host labels cosmetic, centralized state) -- root-fixed per honest-boundary pattern: class docstring states it is a centralized orchestration simulation demonstrating dispatch/synchronization machinery, NOT partitioned execution; snapshot host_id documented advisory.
- LA-405 (high): host failure silently skipped instructions fabricating wrong final state (loadi r0,42 ended r0==0) -- root-fixed: fails closed with RuntimeError naming the failed host and pc; stale behavioral pin in test_distributed reconciled.
- LA-406 (high): VM registers accepted unbounded ints but store/serialize crashed on ordinary values -- root-fixed: signed 64-bit machine-word semantics, register writes wrap via _machine_word, memory stores truncate low 32 bits as hardware does; witnessed 2**31 store and 1<<80 serialize crash-free, mul overflow modular. Pins: tests/test_linefix_vm_cluster.py (6).

- **LA-1139 medium FIXED**: post-benchmark watcher looped until final_completion_report.json appeared — no timeout, no liveness check, no distinction between a running benchmark and a dead producer. Root fix: hard deadline (ABSMAX_FINALIZER_DEADLINE_S, default 12h) plus producer-staleness verdict (ABSMAX_FINALIZER_STALE_S, default 2h — a live benchmark writes evidence continually, so a silent tree means a dead producer; empty-tree startup is not staleness evidence, and the watcher must observe a full staleness window before judging). Both failure paths write post_completion_processing.json with the distinct verdict and exit 2 (deadline) / 3 (producer dead) so automation can tell them apart. Witnessed: deadline 0.5s exits rc 2 with verdict JSON written. Pin: tests/test_linefix_bench_tools.py.

- **LA-1141 medium FIXED**: targeted shard's os.environ.setdefault let stale inherited ABSMAX_LIVE_WORKSPACE_ROOT/ABSMAX_OPENCODE_STATE_ROOT override the isolated comparison paths — runs could contaminate or reuse unrelated benchmark state while reporting the intended pre-fix comparison. Root fix: isolation enforced fail-closed — a pre-set root mismatching the isolated path (realpath-compared) aborts with the remedy; unset or already-correct values proceed. Witnessed: stale root rejected with both paths in the message; correct roots pass the guard. Pin: tests/test_linefix_bench_tools.py (3 total).

- **LA-354 medium FIXED**: the CI tamper probes passed whenever the mutated copy failed to print expected output or exited nonzero — never distinguishing a deliberate integrity-gate rejection from a SyntaxError/decode failure/crash/timeout caused by corrupted bytes, so almost any corruption that merely breaks Python parsing satisfied the test without proving the integrity chain fired. Root fix (new shared module `scripts/ci/tamper_probe.py`): (1) corruption is now syntax-preserving — candidate variants are compile()-gated and prefer byte flips inside long embedded data literals (the integrity-checked blob regions) so execution reaches the integrity layer; XOR 0x01 keeps ASCII inside string literals parseable; (2) PASS requires positive gate evidence — kill-ladder exit 137 or the `nx-kill:<reason>` ladder diagnostic on stderr (probe runs with NIXON_LADDER_DEBUG=1); correct output is a hard failure, any other death is `ungated_failure`, and if no parseable variant exists the probe honestly reports `no_probe` rather than passing. All three probe sites wired: runner_execution_test.py, e2e_protected_app.py (recorded with status detail), verify_artefact.py (both c_tamper_detected and c_no_trailing_newline via a gate-evidence runner). Witnessed: a genuine gate artifact probes `enforced`; a gateless artifact reports `ran_correct`; a crash-prone artifact reports `ungated_failure` — never enforcement. Pins at tests/test_linefix_tamper_probe.py.

- LA-410 (high): serialize_deployment wrote the seed plaintext plus every edge rpc_key (keys are only sha256(host pair + seed) -- the blob carried both keys and everything needed to rederive them) -- root-fixed: seed field zeroed, edges serialized keyless (keys re-derive at load), deserialize_deployment requires out-of-band seed provisioning and fails closed without it.
- LA-411 (high): execute_remote_call never executed the callee body and returned success-shaped {"executed_on"} -- root-fixed: honest marshalling result (invocation_marshalled/payload_bytes/executed: False, target_host replaces executed_on); bodies are opaque deployment data in both modes.
- LA-412 (high): multiprocess results fabricated from static metadata regardless of worker outcome -- verified closed by the LA-409 fix (7c9b29cd): parent harvests worker_results and rpc_evidence from actual worker messages; ledger-closed.
- LA-413 (low): deployment seed zero unrepresentable (`or` conflated 0 with absence) -- drive-by fixed with is-not-None. Pins: tests/test_linefix_multihost_deploy.py (6).

- **LA-356 medium FIXED**: `_clean_env()` copied the complete parent environment and removed only four variables, so every other live runtime control (NIXON_AUDITHOOK_PLANT_OFF, NIXON_STDLIB_AUDIT_OFF, NIXON_SNAPSHOT_OFF, NIXON_DRIVER_CHECK, and any future NIXON_* opt-out) stayed inherited — hosted CI or an operator shell could silently alter the protection behavior being measured while probes reported gate results as hermetic evidence. Root fix: deny-by-default — every NIXON_* variable is scrubbed wholesale; the only NIXON settings present are the deliberate probe-local ones (XDG_STATE_HOME isolation, NIXON_LOG_REDIRECT=0) plus whatever a probe explicitly passes through `extra`, making any intentional control visible at the call site. Witnessed: all named opt-outs and even an unnamed future NIXON_* variable are absent from the probe env; extra-passed values win over inheritance. Pins at tests/test_linefix_hermetic_env.py.

- **LA-358 medium FIXED**: claim scoring gave nonzero base credit to unsupported claims — `claim_score = 100 - 100*(1-evidence)*w` meant a completely evidence-free medium claim scored 50 and a low claim 70 before the count penalty, because severity weighting reduced the PENALTY instead of scaling the CREDIT. Root fix: credit is strictly proportional to evidence (`100 * evidence_score`, zero evidence → zero credit at every severity) and severity now only weights the aggregation average, which is the only place it belongs — a critical unsupported claim drags the score down harder than a low one. Witnessed: all severities score exactly 0.0 with no evidence; implementation-only evidence yields ~27 (honest partial credit); full evidence ~97. Pins at tests/test_linefix_claim_score_credit.py.

- **LA-361 medium FIXED**: `classify_from_source` keyed results by bare `node.name` over `ast.walk`, so a method or nested function silently overwrote any same-named function elsewhere in the module (two classes each with a `validate` method yielded ONE entry), and `ast.AsyncFunctionDef` was never matched — async functions were omitted from classification and adaptive protection entirely. Root fix: scope-aware visitation keys results by qualified name (`Class.method`, `outer.inner`), making cross-scope collisions impossible; same-scope rebinding still last-wins, which matches runtime semantics; async functions and async methods classify exactly like sync ones. Consumers iterate items for reporting/counting, so qualified keys are backward compatible for module-level functions (bare names unchanged). Witnessed: A.validate/B.validate coexist, outer/outer.inner distinct, async pbkdf2 function classifies as key_derivation. Pins at tests/test_linefix_classifier_qualnames.py.

- LA-414 (high): migration encryption was a deterministic repeated 32-byte digest (no nonce/counter; two ciphertexts expose plaintext XOR) -- root-fixed: random 16-byte nonce per migration + counter-expanded sha256 keystream, consolidated into module-level _seal_state/_open_state shared by the in-process AND multiprocess-worker paths (the worker had independently re-implemented the broken crypto -- duplication across the process boundary is how it drifted).
- LA-415 (high): migration MAC was length-extension-prone sha256(key+ct+platforms) and deserializer accepted trailing bytes -- root-fixed: stdlib HMAC-SHA256 with compare_digest before any plaintext use, strict parsing rejects trailing/truncated state blobs. Witnessed: nondeterministic ciphertexts, 512-byte counter-expansion roundtrip, tampered mac/ciphertext rejected, multiprocess migration genuinely completes. Pins: tests/test_linefix_migration_crypto.py (6).

- **LA-364 medium FIXED**: `generate_novel_mba_formula()` emitted assignment statements inside a nested parenthesized expression (`(((t0 = z + y) ...`) — compile() raised SyntaxError and any caller received unusable Python. Root fix: the steps are emitted as what they are — a sequence of assignment statements in the function body followed by `return` of the final temp. Witnessed: seeds/complexities (1,1),(7,2),(42,5),(0,0) all compile and execute. Pin at tests/test_linefix_mba_syntax.py.

- **LA-365 medium FIXED**: confidence intervals understated uncertainty for tiny samples on two axes. (1) A single sample produced a zero-width "degenerate" interval — complete certainty where no variance estimate exists; now n=1 returns an honestly unbounded interval (margin=inf, distribution="insufficient-data"). (2) The Cornish-Fisher expansion diverges at small dof — dof=1 yielded ≈9.72 where correct Student t is 12.706; replaced with exact critical values via the regularized incomplete beta function (Lentz continued fraction) inverted by bisection. Witnessed: reference values match to 3 decimals at dof 1/2/5/10/30; a two-sample interval is honestly wide (margin > 50 vs the too-narrow old shape). One pre-existing pin enshrined the zero-width degenerate behavior and was reconciled (tests/test_confidence.py::test_compute_confidence_interval_single_sample now asserts the insufficient-data contract). Pin at tests/test_linefix_ci_honesty.py.

- LA-420 (high): attestation freshness trusted a responder-controlled timestamp outside the MAC -- root-fixed: timestamp bound into the signed response bytes via shared _sign_response helper (the subprocess worker had independently drifted to the pre-fix shape -- same cross-process duplication class as migration; consolidated). Witnessed: forged future timestamp rejected, positive control verifies.
- LA-421 (high): self-destruct flipped booleans but left every NodeState.secret intact -- root-fixed: secret bytes overwritten on destruct, references dropped.
- LA-422 (high): captured responses verified after the responder was marked failed -- root-fixed: verify_response now requires responder existence+liveness. Pins: tests/test_linefix_attestation.py (5).

- **LA-366 medium FIXED**: eight of 24 protection-conflict rules could never fire because their referenced keys never exist in the pipeline namespace — while the conflict report claimed validation coverage. Root fix: the six truly dead rules were removed with honest comments: `obfuscate`/`encrypt` (no such opt-in flags exist; both are pipeline defaults), `single_binary` (default mode, not a flag), and the three `no_cfg_flatten`/`no_opaque_predicates`/`no_mba_subs` toggle rules (argparse store_false flags share the positive destination, so the `no_*` keys never exist AND the mutual exclusion is already structural). The `function_intent`/`speculation_obfuscation` rules turned out NOT dead — those keys are materialized unconditionally by `_set_defaults` before the conflict stage runs — and are now pinned live. The durable root fix is the meta-pin: `test_every_rule_endpoint_is_obtainable` statically extracts every argparse destination (ast-accurate, explicit dest= wins), every namespace setattr key, and every --verify/--research catalog key, and asserts every rule endpoint can actually appear — dead coverage cannot regress. Catalog shrank 24 → 18 rules. Pins at tests/test_linefix_conflict_liveness.py.

- **LA-367 medium FIXED**: configuration conflict detection's `_feat()`/`_any_feat()` inspected only `advanced_protection.features`, ignoring `extras.features` — even though canonical resolution (shadow_config R3) unions both tables per exact key. A config with master gate false, every main feature false, and `extras.features.bitslicing` true produced no master-gate warning even though the feature resolves enabled. Root fix: both helpers now iterate both feature tables with the same union semantics as resolution. Witnessed: the finding's exact mutation now produces the master-gate warning; keys present only in extras are seen; missing extras table tolerated. Pins at tests/test_linefix_conflict_extras_union.py.

- LA-427 (high): watermark-share encryption was deterministic repeating-key XOR -- root-fixed: counter-expanded keystream bound to the per-share nonce in both encrypt and decrypt paths; re-sharding is non-deterministic, >32-byte shares correct.
- LA-428 (high): total_shares was unauthenticated metadata and consistency never enforced -- root-fixed: total_shares inside the per-share checksum (verify uses compare_digest now), extraction rejects mixed-total sets before any reconstruction.
- LA-429 (high): shard_and_distribute joined children before draining queues (classic pipe-buffer deadlock) -- root-fixed: drain first, bounded join, terminate stragglers. Witnessed multiprocess distribution+roundtrip correct. Pins: tests/test_linefix_watermark_crypto.py (7).

- LA-438 boundary completion: module docstring now carries the honest integration boundary -- a single-process coordinator inherently centralizes fragments; module scope is partitioning/noise/verification machinery, genuine recovery prevention is a research integration.

- **LA-374 medium FIXED**: the runtime layout switch was appended after all rewritten statements — unreachable in functions with a return, and otherwise only after every read/write had already used layout zero, so the advertised runtime layout mutation never occurred. A bare `layout = 1` would also have been semantically wrong: physical slots rearrange under the new permutation, so values written under layout 0 must be migrated or later reads see garbage (and overlapping permutations clobber unmigrated slots under naive in-place copy). Root fix: the switch now happens at a genuine mid-body point with correct migration — snapshot every logical slot through the old layout constant, copy through temporaries into the new layout's slots, then flip the index. Statements before the switch physically use layout 0, statements after it use layout 1; execution reaching the switch mutates the real memory layout with behavior preserved. Witnessed: correctness across inputs including negative/zero values; the flip is positioned before the return; migration snapshot+copies precede it; conditional-early-return functions stay correct on both paths. Pins at tests/test_linefix_layout_migration.py.

- **LA-376 medium FIXED**: the ORAM transform constructed `_nx_oram(64)` unconditionally while the slot pool widened to `max(64, len(func_sensitive))` — with more than 64 sensitive variables, slots ≥ 64 indexed missing position_map entries and the artifact crashed on first access. Root fix: the pool width is computed BEFORE construction and the ORAM instance is created for exactly that many blocks, so the address space and the allocation pool always agree. Witnessed: 70/80 sensitive-variable artifacts execute correctly (sum verified), constructor width 70+ tracked the pool, narrow cases still construct 64. Pins at tests/test_linefix_oram_width.py.

- LA-439 (high): noise payloads repeated within each batch (constant key counter + fixed timestamp) -- root-fixed: monotonic per-batch counter keys every message independently and persists across batches. Witnessed 30/30 unique within batch, zero cross-batch overlap.
- LA-440 (high): constant-time analysis computed intervals in shuffled log order (negative/reordered noise treated as measurements) -- root-fixed: per-source timestamps sorted before interval computation; uniform-spacing passes despite shuffle, irregular still fails.
- LA-441 (high): execution workers never execute operations (ops are opaque strings hashed into digests) -- honest-boundary scope note in module docstring: verified machinery is execution-verification itself, distributed execution of a running payload is research integration. Pins: tests/test_linefix_noise_traffic.py (6).

- **LA-378 medium FIXED**: the IR MBA detector's patterns required opcode pairs on the same line, but LLVM emits xor/and/add/shl as separate instruction lines and `.` never matches newlines — real MBA compositions split across instructions were missed entirely, keeping the adversarial-loop score high exactly when the pattern it claims to detect was present. Root fix: dataflow-aware detection `_count_mba_cross_instruction` — parse SSA definitions, walk producer chains depth-bounded, and count compositions whose feeding opcode set covers the same signature pairs the single-line patterns encode. Witnessed: the classic `x+y → (x^y)+2*(x&y)` split across four instructions is detected; plain arithmetic is not. Pin at tests/test_linefix_deobf_simulator.py.

- **LA-379 medium FIXED**: dead-block removal in the deobfuscation simulator was broken in both directions — the dead/junk label line fell through in the same iteration and reset the skip state (dead labels and all their arithmetic survived), and when the skip state did engage the block-terminating br/ret was explicitly dropped, corrupting the terminator structure. Root fix: region-based removal — parse label-to-label regions, then drop dead/junk-labelled regions whole (label, body, terminator — a dead block's terminator is part of it), but only when no surviving block branches into them: a live edge means the name lied and removal would corrupt real control flow. Witnessed: unreferenced dead_x/junk_0 regions vanish completely, surviving terminators intact, live-branched dead-NAMED blocks kept. Pin at tests/test_linefix_deobf_simulator.py.

- **LA-380 medium FIXED**: `success = reduction > 0.1 or reduction < 0` treated negative reductions — the cleaned output having MORE operations than the input — as successful deobfuscation, inverting regression into success. Root fix: success is exactly a material reduction (`> 0.1`); zero and negative reductions are not success. Pin at tests/test_linefix_deobf_simulator.py.

- **LA-381 medium FIXED**: cycle detection emitted the same cycle once per participating start node because the exact-list duplicate check never canonicalized rotations — `a -> b -> c -> a` and `b -> c -> a -> b` are the same cycle and both landed in the list, inflating `total_cycles` and the circular score independent of any real additional dependency defect (117 vs 91 rotationally unique on this repo). Root fix: canonicalize each detected cycle by rotating the lexicographically smallest node to the front before dedup (direction is significant in a directed graph; rotation is not). The pre-existing test that pinned the duplicate emission is reconciled in the same commit. Pin at tests/test_linefix_cycle_canonical.py.

- **LA-383 medium FIXED**: the licence deployment script read `w3.eth.chain_id` but never compared it with the selected preset, so a wrong or malicious `NIXON_DEPLOY_RPC` caused a real gas-spending deployment on an unintended network while output was labeled with the selected chain — and the wrong chain id was signed into the licence. Root fix: `check_connected_chain` aborts before any transaction when the connected chain id differs from the preset, with the exact remediation printed; an explicit `NIXON_DEPLOY_ALLOW_CHAIN_MISMATCH=1` override is available for deliberate nonstandard deployments. Pin at tests/test_linefix_deploy_validation.py.

- **LA-384 medium FIXED**: owner validation checked only the `0x` prefix and length — non-hex characters produced malformed mint calldata AFTER the paid deployment transaction was already sent, and the zero address was accepted, minting a licence token nobody can ever hold. Root fix in depth: `validate_owner_address` validates hex characters and rejects the zero address before any transaction; the contract's `mint()` itself now has `require(to != address(0))` so even a direct caller cannot strand a token. Pin at tests/test_linefix_deploy_validation.py.

- **LA-385 medium FIXED**: the diagnostic key-freshness check read `opts._diag_blob_key`, an attribute nothing in the repository ever assigns, so it always passed the empty string and hard-wired the output to `not-hex` regardless of the real key material. Root fix: `scripts/diagnostic.py::resolve_blob_key` resolves the encrypt stage's actual key sources in order — the `NIXON_ENC_RUNTIME_KEY` env override, then the per-artifact 0600 `<enc_output>.key` sidecar — and the finalizer reports freshness of that real key, or the honest reason (`encryption-skipped-no-blob-key` / `key-file-missing`) when there is none. Only freshness metadata is logged, never key material. Pin at tests/test_linefix_diag_cluster.py.

- **LA-386 medium FIXED**: the diagnostic clock marked only parse/obfuscate plus the package/done pair, so the advertised per-stage timings omitted irgen, llvmgen, encrypt, and relay — the pipeline stages diagnostic mode exists to measure. Root fix: `_diag_mark()` in build.py stamps the clock at the real stage landmarks (Stage 3 IR compilation, Stage 4 LLVM codegen, Stage 5 encrypt, Stage 7 relay), so the report carries a duration for every adjacent pair in the canonical chain. Pin at tests/test_linefix_diag_cluster.py.

- **LA-387 medium FIXED**: the not-for-release marker was appended only as a Python comment, which compilation drops — a `--pytoc` diagnostic build produced an unmarked native artifact while the banner claimed it was visibly marked. Root fix: `mark_diagnostic` now also appends the executable assignment `_NX_DIAGNOSTIC_BUILD = "NIXON-DIAGNOSTIC-BUILD: NOT FOR RELEASE"`, which cython compiles into the native module init so the string lands in the .so/.pyd binary. Pin at tests/test_linefix_diag_cluster.py.

- **LA-388 medium FIXED (verified)**: Shamir coefficients came from non-cryptographic Mersenne Twister randomness. Investigation found the root fix already landed in commit d93d4bd7 (audit batch 1) — `split_secret` generates coefficients with `secrets.randbelow` — and the finding's second site `obfuscator/split_bootstrap.py` shares the same `ShamirSharing.split_secret` implementation, so both call sites are covered by the single fix. What was missing was the regression pin: added pins that coefficients come from the CSPRNG path, that repeated splits of one secret are nondeterministic, and that the split path contains no Mersenne Twister use. Pin at tests/test_linefix_dispersal_keys.py.

- **LA-389 medium FIXED**: payload-share partial keys were derived from one instance-wide master key, stored alongside the share data, and then never read — `reconstruct()` rederived keys from `_master_key`, so removing or corrupting the advertised partial key changed nothing and possessing it was insufficient across instances. Root fix: each share now carries an independent random partial key (`os.urandom(16)`), the instance-wide master key is gone, and reconstruction decrypts with the key each share actually carries — a missing or wrong-length key is a loud ValueError, and a corrupted key never silently yields the payload. Pin at tests/test_linefix_dispersal_keys.py.
