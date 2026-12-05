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
