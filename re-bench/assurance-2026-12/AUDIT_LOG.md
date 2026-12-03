# Security Assurance Programme — Audit Log (2026-12 round)

## Phase 1: Establishment

- Starting SHA: `8cf98632f9574e702708c840b4e1439a49475e15` (master)
- Worktree: `/home/nixon/absmax-scratch/master-wt` (authoritative edit tree, clean at start)
- Remote: gitlab.com/tempt5249/adversarial-obfuscator.git
- Prior state: exhaustive audit remediation already pushed through `8cf98632` in preceding sessions
  (archive quarantine, vocabulary purge, dependency/build correctness, signing-order, exclusion machinery)
- Scratch worktrees present: depsval-wt, cifix/wt, cifix/wt-ci (prunable detached); Projects/ checkout diverged, untouched
- Evidence preservation: no destructive git ops; benchmark artifacts under re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/ immutable

## Programme scope this round

Fresh blackbox + whitebox + TOTP/contract/DLL scenario-matrix campaign against maximum-security
artifacts built from this SHA, per operator directive. External model lanes per AGENTS.md
authorization (opencode-go/deepseek-v4.1-flash primary; tokenharbor fallbacks).

## Round 2 continuation (same day, operator-directed)

- py-spy installed by operator; F1 root-caused from live evidence: recursive LZMA in
  recursive_package, not deadlock. Report updated, pushed de10152f.
- F2 resolved as measurement artifact: 3/3 wrong-shard runs fail closed rc=137 in
  5.2-6.5s. Matrix timeout had been concurrent-build CPU contention. Pushed 95222359.
- F3 remediated: licensing.verify() names wrong-type keys precisely; regression test
  in tests/test_licensing.py (21/21 pass). Pushed 43c95ab0.
- External lanes opened per operator direction: openkodo.dev direct, user-owned key at
  ~/.config/openkodo/key (0600, never printed/committed). Endpoint verified live:
  29 models; deepseek-v4.1-flash-economy + deepseek-v4.1-flash-1017 confirmed present.
  Harness notes: WAF blocks urllib default UA (opencode-benchmark/1.0 accepted);
  gateway intermittently 502s large payloads (retry-with-backoff added); flash models
  are reasoning-first and need large token budgets to reach final content.
- GitHub reachable again; CI matrices in the rapid-push supersession cycle, latest
  queued at 43c95ab0.

## Session continuation (round 3) — commits 67c3df41..e89b5110

- 67c3df41: hostguard value-identity digest hardening + tests/test_hostguard_hardening.py
  regression (external-review remediation batch item 1; item 2 verify_builtin
  classified inherent pre-Python limitation, documented not fixed)
- 7871b7a3: ruff lint fix in test_licensing.py regression test
- 08fe5ac1: ASSURANCE_REPORT remediation completion record
- e89b5110: COVERAGE_LEDGER.md — mechanical inventory: 1027 impl files,
  327k total lines; 220,899 first-party lines in audit scope after explicit
  exclusions (vendored corpus fixtures, generated embedded-data headers).
  Crypto/licensing/totp/hostguard/pipeline-build-path audited; remainder scheduled.
- evidence/codebase_inventory.json committed (machine-verifiable file census)

## CI state at session end

- e89b5110 matrix run 47100311077 in progress, zero failures observed:
  portable artefact windows+macos lanes already green; linux/deep-matrix/
  flag-matrix lanes in progress. Supersession cancellations on earlier SHAs
  were the rapid-push pattern, not failures. VERIFY ON RESUME:
  gh run view 47100311077 — any red lane must be root-caused per Phase 11.

## Exact resume state for next session

1. Confirm matrix 47100311077 green; investigate any failure first.
2. Coverage ledger is the audit-tracking instrument: pick next unaudited
   first-party files by security-relevance (obfuscator/core/pipeline.py
   9413 lines is largest first-party; sources.py 7800; transforms.py 3772).
3. All scenario/external-review evidence in re-bench/assurance-2026-12/;
   55 scenarios zero compromises stands; hostguard hardening pushed.

## Round 5 — commits 35832a91..5ec0f9d7

- F4 REMEDIATED + regression (prior round tail): explicit --native compile
  failure hard-fails the build; argv-explicitness preserves --auto fallback.
- Phase 3 STARTED: mechanical baseline across 45 current-facing docs.
  citation 44/45 (1 false positive = the format example in AGENTS.md),
  D1 malformed links FIXED (4 occurrences), CLI.md flags VERIFIED all real.
- D4 OPEN: 324-flag claim needs AST/parser-introspection extraction —
  recommended method: import the parser builder and enumerate argparse
  actions rather than regex (regex lower bound found 160).
- Phase 2.1 continues: pipeline.py sections clean so far; queue =
  compile_payload_to_cython remainder analysis, native blob chain
  (1147-1188, 820-852), verify_on_blockscout (1480-1515).
- CI: supersession pattern continues by design; job-level greens only.
  Terminal-HEAD full-matrix completion remains the closure requirement.

## Round: dynamic binary analysis + native-library matrix (2026-12-13)

- Static lane closed: objdump/readelf/nm evidence complete; F5 symbol-strip fix
  pushed at 0188ee52 (unstripped nixon_core.so leaked WBC/FHE/ORAM taxonomy +
  construction strings; `-s` now at all three link sites, regression-pinned
  both directions). Ghidra headless import produced no usable output this
  round — objdump coverage assessed sufficient for the symbol/string/constant
  surface; Ghidra decompilation-quality assessment remains queued as optional.
- DYNAMIC_BINARY_ANALYSIS.md: memory acquisition refused (EIO, non-dumpable
  enforcement — even gdb-as-ptrace-parent got EACCES on inferior memory);
  correct execution under gdb impossible (terminates SIGTRAP even with
  signal passed through — dyn1c); strace tolerated, correct output, no
  plaintext crosses the syscall trace surface.
- NATIVE_LIBRARY_MATRIX.md: 6 scenarios, zero compromises. Embedded-blob
  tamper classes all fail closed rc=78 in seconds (the documented post-
  AI-BUILD-001 native-only guard). Companion .so manipulation proven
  architecturally irrelevant — artifact is native-only yet executes correctly
  with no/garbage companion: native layer derives entirely from embedded
  integrity-verified blobs. Wrong-platform coverage by construction; runtime
  cross-platform confirmation queued behind multi-platform build infra.
- Harnesses + raw results: /home/nixon/absmax-scratch/assurance-run/analysis/
  (dynamic_lane.py, dll_matrix.py, *_results.json, dyn1b/1c outputs).

### Resume chain
1. Commit+push this evidence batch (scanner running at cutoff).
2. Optional: Ghidra decompilation-quality assessment of stripped-vs-unstripped
   nixon_core.so — quantifies what F5 actually denies an attacker.
3. pipeline.py audit queue: verify_on_blockscout, loader-template family.
4. Phase 3 claim-level doc reads (MAXIMUM_SECURITY, ARCHITECTURE).
5. CI terminal-HEAD matrix completion in quiet window — still open.

## NXS1 key-provenance question — CLOSED (2026-12-13, static analysis)

Question carried since the blob-format analysis: the embedded blob surface is
NXS1-sealed ciphertext, but is the unseal key itself recoverable from the
artifact? Trace of `_nx_key_reconstruct` in the emitted loader
(obfuscator/core/pipeline.py ~line 3180):

1. `_BLOB_S0`/`_BLOB_S1` shares are embedded in the artifact, XOR-combined
2. masked with `sha256(_NX_BUILD_ID)` — also artifact-resident
3. customer mask applied; 2-of-3 Shamir when split-bootstrap is armed

**Answer: depends on build binding — CORRECTED after tracing
`_nx_customer_mask` (pipeline.py ~line 3110).** The initial reading of
`_nx_key_reconstruct` suggested full artifact-resident recovery; that reading
was wrong for shard-bound builds. The mask composition is build-id salt, then
customer/licence mask, then the operator-shard mask, and the implementation
states it directly: "when either shard was present at build time the artefact
alone does not carry enough material to decrypt offline." The maximum-local
artifact was built shard-bound (it requires NX_SEAL_SHARD to execute), so:

- **black-box static attacker (no shard): NXS1 is genuinely key-gated** —
  the embedded blobs do not decrypt offline; MAXIMUM_SECURITY.md's
  "encrypted, unrecoverable" black-box verdict is accurate
- **customer-model attacker (has the shard, as customers must): offline
  decryption succeeds** — and MAXIMUM_SECURITY.md discloses exactly that in
  its own customer-model column ("decrypted offline (NXS1 envelope, verified
  SHA-256-identical to runtime capture)") plus the structural-truth prose:
  "client-side confidentiality against the customer is not achievable by any
  client-side control." Phase 3 verified-consistency: the docs pre-registered
  precisely what the implementation trace confirms. No overclaim found.
- legacy unbound builds: operator mask is the identity, so those artifacts
  remain self-decrypting by construction — documented in the same docstring,
  consistent with the compatibility contract.


## Round-close 2026-12-13 (continuation)

Additional closures this round: Ghidra lane complete (GHIDRA_STATIC_ANALYSIS.md
— near-source reconstruction, Kerckhoffs-consistent verdict); NXS1 key
provenance closed WITH correction (shard-bound builds genuinely key-gated;
customer-model decryption disclosed verbatim in MAXIMUM_SECURITY.md — Phase 3
verified consistency, no overclaim); verify_on_blockscout + auto_deploy_contract
sections audited clean.

### Repository state — CRITICAL
gitlab/master was externally force-replaced by root commit 7f389d8d "CI
verification snapshot (LFS-stripped; source-complete)" — unrelated history,
lacks the campaign chain. Local commits d7443fc1 + 06ba2f28 hold all evidence;
NOT pushed (force-push would destroy the snapshot — awaiting operator decision).
All work safe in /home/nixon/absmax-scratch/master-wt.

### Resume chain
1. Operator decision on remote reconciliation (force-push vs re-base vs hold).
2. pipeline.py loader-template family audit sections.
3. Phase 3 remaining claim-level reads.
4. CI terminal-HEAD matrix completion — blocked on the same remote question.

## Loader-template family section map (resume anchor)

- `generate_hybrid_loader_script` lines 2242-4801 (2,559 lines) — the emitted
  enforcement loader generator; largest single security-critical function in
  the tree. Audit in slices of ~300 lines, recording verdicts per slice in
  COVERAGE_LEDGER.md. Start at 2242.
- `polymorph_cpp_stub` 4914-4941, `_run_loader_transforms` 8163-8178.
- Already clean this campaign: _licence_runtime_helpers, key-material sections,
  native blob chain (3 sections), verify_on_blockscout, auto_deploy_contract.

## Native RE-resistance programme — Phase 0 toolchain recon (2026-12-13)

Programme accepted per operator directive (baseline-first, per-transformation
measurement, no overclaim — full text in session history).

Toolchain findings:
- clang 19.1.7 present — supports NEW pass-manager plugins via -fpass-plugin:
  obfuscation passes CAN be prototyped as a small out-of-tree LLVM pass .so
  without building the full OLLVM fork
- gcc 14.2.0 present with plugin dir (libcc1plugin only)
- NO OLLVM installation — upstream clang has no -mllvm fla/bcf/sub passes;
  full OLLVM build is a multi-hour LLVM compile, NOT yet done

Experiment plan (next session, in order):
1. Freeze baseline: exact Ghidra measurements of current nixon_core.so already
   preserved (27/155 near-source, 4s analysis, ghidra_decompile.txt)
2. Build obfuscation pass plugin (out-of-tree LLVM pass, clang-19 -fpass-plugin):
   basic-block splitting + opaque predicates first, flattening second
3. Compile nixon_core.so baseline-vs-obfuscated with identical other flags
4. Run identical Ghidra harness on both; measure: functions recovered,
   pseudocode faithfulness, CFG ambiguity, analysis time, binary size,
   execution correctness + runtime performance delta
5. Verify security invariants intact (rc=78 matrix re-run, execution correct)
6. Record per-transformation benefit in evidence chain; no defeat claims

## Native obfuscation experiment — measured results (2026-12-13/14)

Artifacts preserved in /home/nixon/absmax-scratch/obfax/:
NxObfaxPass.cpp/.so (v1 primitives), NxFlattenPass.cpp/.so (flattening),
nxcore_baseline.so (39,304B), nxcore_obfax.so (43,400B), nxcore_flat.so
(55,688B), ghidra decompile outputs for baseline/obfax variants.

MEASURED — v1 primitives (block-split + opaque predicates):
- compiles clean, crypto roundtrip EXACT-MATCH, +10.4% size
- Ghidra: exported-function reconstruction IDENTICAL (WBC_new 14 lines both,
  same structure); pseudocode inflation only +7%. VERDICT: correct but
  ineffective — trivial splitting is neutralised by the decompiler's own
  block merging. Not worth integrating.

MEASURED — CFG flattening (reg2mem + dispatcher-switch, hand-rolled pass):
- +41.7% binary size, pass compiles, library loads, WBC_new/del roundtrip OK
- CRYPTO VERDICT: encrypt rc=0 but decrypt rc=-1 — SEMANTICALLY BROKEN.
  First root cause found+fixed (entry conditional destruction); deeper
  corruption persists (loop-carried PHI/switch-interaction class). 
- C++ exception-heavy source forces per-block EH exclusion; invoke-using
  functions skipped entirely — partial coverage even when correct.
- VERDICT: DO NOT INTEGRATE. Shipping would be the exact silent-degradation
  class this project exists to catch. Hand-rolled flattening is not
  production-grade; the correct paths are (a) real OLLVM fork build
  (multi-hour, Linux-only without further work — conflicts with the
  all-platforms requirement), or (b) selective virtualization of the ~5
  highest-value functions through the project's own VM-ISA toolchain,
  which is platform-portable by construction.

EXPERIMENT INFRASTRUCTURE VALIDATED: the measurement loop itself works —
same-source dual compiles, ctypes crypto roundtrips, identical Ghidra
harness both sides. Any future transformation can be scored in minutes
against this rig. That rig is the durable deliverable of this round.

### Resume chain for the native-obfuscation lane
1. Choose path: OLLVM fork build (hours, linux-first) vs selective VM
   virtualization of key-derivation/licence/integrity functions (portable).
2. Whichever transformation: must pass ctypes crypto roundtrip EXACT-MATCH
   on encrypt AND decrypt + the rc=78 matrix + legitimate artifact execution
   BEFORE any integration discussion. No exceptions.
3. Only then: Ghidra before/after measurement + per-platform validation.

## Payload-reconstructability analysis — opened (resume anchor)

Objective: enumerate exactly how customer-model reconstruction works and its
weaknesses, then fix what's fixable. Established entry facts:
- payload ships serialized as marshal or NYSER1 inside the NXS1-sealed blob
- VM transform hooks exist in pipeline.py (mutating isa etc.)
- OPEN QUESTION 1 (decisive): were the bytecode/VM transforms actually APPLIED
  in the maximum benchmark build, or merely available? Determine from the
  build invocation in re-bench raw results / orchestrator logs — then measure
  what pycdc/uncompyle recovers from the real decrypted payload.
- OPEN QUESTION 2: NYSER1 (magic NYS1) is the lambda-template serializer —
  already marshal-hook resistant; does the maximum build use it for payload?
  If yes, reconstruction requires understanding NYSER1 templates rather than
  stock marshal — measure how much that actually costs a reverser.
- OPEN QUESTION 3: Python bytecode decompilability is a hard floor —
  pycdc/uncompyle reconstruct standard bytecode well. The only real raises:
  VM-interpreted execution (if actually applied), opaque runtime state,
  and remote-split logic (already proven strongest — "not present —
  unrecoverable" held even customer-model for the pricing logic).

## Native obfuscation lane — state after reg2mem iteration
RegToMemPass wired upstream of flattening; decrypt still rc=-1 uniformly —
corruption class deeper than SSA demotion (switch-terminator partial
flattening leaves direct edges bypassing the state machine). CONCLUSION:
hand-rolled flattening needs full terminator coverage engineering — out of
session scope. The measured verdicts stand. Path decision (OLLVM fork vs
selective virtualization) still the gate for integration work.

## Payload-reconstructability — decisive findings (2026-12-14)

FINDING P1 — the maximum benchmark artifact carries NO VM virtualization.
Authoritative build_command.json (final_rebuild_post_rollback/absolute/cipher):
transforms = data/data-level=3/function-intent/speculation/string-key-env,
lowering=all, packaging layers — no vm dispatch anywhere in the invocation.
Payload reconstruction resistance in the 70-scenario evidence therefore rests
entirely on data-transforms + renaming + lowering — explaining the documented
customer-model "complete reconstruction" verdict. This is the measured root
weakness behind the user's concern.

FINDING P2 — the vm_dispatch machinery EXISTS and is now default-on, but the
protection is nominal for real payloads. pipeline.py §9 audit comment
(2026-11-19/2026-12): the transformer was unreachable until wired on
NIXON_VM_DISPATCH, now default 'alternate' — HOWEVER "the conservative
allowlist only virtualises simple numeric functions." The interesting payload
logic — control flow, string handling, object manipulation — never enters
the VM even in new default-on builds. Python bytecode floor applies to
everything else: pycdc-grade reconstruction.

WEAKNESS REGISTER for the fix lane:
- W1: benchmark artifact predates/omits VM virtualization entirely (measured)
- W2: allowlist restricts virtualization to simple numeric functions even
  when enabled (implementation-documented)
- W3: everything non-virtualized hits the standard-bytecode decompilation
  floor — no intermediate protection tier
FIX DIRECTION (queued, multi-session): widen the virtualization allowlist
in verified increments (each function class needs semantic-preservation
tests through the vm/ interpreter), and consider re-benching the maximum
artifact WITH dispatch enabled to measure reconstruction-cost delta end
to end. Correctness gate unchanged: full regression + real artifact
execution before any protection claim.

## W2 quantified exactly — vm_dispatch.py ISA ceiling

The VM instruction set (obfuscator/vm_dispatch.py line 46-50): CONST/LOAD/
STORE, arithmetic, comparisons, boolean logic, jumps, RANGE/ITER_NEXT,
tuple/list construction, augmented assignment. **There is no CALL opcode, no
attribute access, no subscripting, no exception model.** Eligibility scan
(_eligible, line 353) therefore structurally excludes every function that
calls anything, touches an object attribute, or uses strings-as-objects —
i.e. all realistic payload logic. "Simple numeric functions" is not a
conservative policy choice that can be widened by configuration: it is the
hard ceiling of the implemented ISA.

FIX COST now estimable: widening coverage means extending the ISA with
CALL/LOAD_ATTR/STORE_ATTR/IMPORT/exception ops plus interpreter support in
vm/interpreter.py — the difference between a numeric-leaf virtualizer and a
general Python bytecode VM. Weeks-scale correctness-critical engineering,
NOT a flag flip. Honest intermediate option: even partial widening
(CALL + LOAD_ATTR for whitelisted builtins) would cover a meaningful
function class. This is the real decision input for the protection roadmap.

## Native obfuscation experiment — COMPLETE matrix (all primitives measured)

Substitution pass (NxSubstPass) results — the final primitive:
- implementation correct: crypto roundtrip 4/4 EXACT-MATCH (encrypt+decrypt)
- substitution verifiably landed: xor/and instruction density 221 -> 420
- GHIDRA VERDICT: zero measurable effect. mean reconstruction lines identical
  (53/53), WBC_decrypt_ex identical (80/80 lines), pseudocode unchanged.
  ROOT CAUSE: Ghidra's decompiler carries algebraic normalisation rules —
  (a^b)+2*(a&b) is in its simplification rulebook and collapses back to a+b
  before pseudocode emission. Classic substitution is cosmetic against a
  modern decompiler. This is the documented reason real resistance requires
  control-flow transformation, not arithmetic rewriting.

FINAL MATRIX:
| primitive       | correctness | size delta | ghidra delta | verdict |
| block-split+opq | exact       | +10.4%     | +7% lines    | ineffective |
| substitution    | exact       | 0%         | 0%           | fully neutralised |
| flattening      | BROKEN      | +41.7%     | (moot)       | correct impl = multi-day compiler engineering |

STRATEGIC CONCLUSION (evidence-backed): no cheap pass-plugin path yields
meaningful native reconstruction resistance. The only real lanes are
(a) production-grade flattening/virtualization — multi-day compiler work,
linux-first, conflicting with the all-platforms requirement; or
(b) investing the same effort in the Python VM-ISA widening, which protects
the payload itself (the asset that actually matters), is portable by
construction, and has a measurable reconstruction-cost ceiling far above
anything native-machine-code obfuscation can reach. The measurements say B.

## VM-ISA widening — implementation blueprint (from architecture read)

Architecture confirmed: transformer (obfuscator/vm_dispatch.py, 847 lines)
converts eligible function bodies into custom VM bytecode; the interpreter
ships as GENERATED SOURCE embedded in the artifact (emit_vm_a switch family,
emit_vm_b threaded family); execution via per-op handler functions with
per-build shuffled opcode encoding (seed-diversified).

Exact integration points for CALL widening (in dependency order):
1. OPS tuple (line 46): add CALL, LOAD_GLOBAL, LOAD_ATTR — encoding shuffles
   automatically (seed-derived), no additional crypto work
2. emission: compile Call/Attribute/Name-global AST nodes into the new ops —
   the existing node walkers in the transformer show the pattern
3. runtime handlers: the emitted interpreter template needs handler defs —
   LOAD_GLOBAL reads from a globals dict passed into the dispatcher wrapper
   (the wrapper must thread func.__globals__ through); CALL pops callable +
   nargs and invokes; LOAD_ATTR does getattr with constant attr name
4. eligibility: relax _check_loads_resolve for names that are resolvable
   globals at transform time — CRITICAL correctness rule: only names that
   are module-global or builtin may pass; closure cells stay unsupported
   (they genuinely can't resolve through __globals__)
5. verification gate per increment: semantic-preservation tests comparing
   virtualized vs original across input matrices BEFORE any coverage claims;
   the project's own tests/test_vm_dispatch* suite is the harness pattern

Correctness risks ranked: (1) mutable-globals capture semantics — runtime
resolution via __globals__ is correct-by-construction here; (2) method calls
need LOAD_ATTR+CALL composition — test self-calls carefully; (3) exceptions
inside calls propagate through the interpreter boundary — needs explicit
pass-through testing; (4) recursion — virtualized function calling itself
resolves through globals correctly IF the module-level def name is rebound
properly — pin with a factorial/fibonacci test.

Effort estimate stands at weeks-scale for full coverage; CALL+LOAD_GLOBAL
alone (no attrs) already covers pure-functional logic — a meaningful first
increment measurable via pycdc reconstruction-cost delta.

## 2026-12-12 — VM-ISA widening campaign: pipeline integration verified end-to-end

Increment chain this campaign (each regression-gated 13/13 + preflight green):
break/continue (781be523) → bitwise/floordiv/in-compare/dict/set ops + lazy-cmp
exactness fix (b0f5ba8d) → try/except/raise with CPython-exact stack-depth
unwinding (2cb5ef97) → ast.Expr compile + pipeline ordering fix (72e57d95) →
comprehensions (948424cc) → slices + in-function imports (9ba4e245) → chained
comparisons + augmented assignment + STORE_ATTR (68575c34) → starred/keyword
calls + starred displays (090dd815) → general iteration + callable-valued
calls + AnnAssign (3baab138) → try/finally inline-copy model (8cd1a240) →
varargs/kwonly/kwarg (bb54c190).

Wide-corpus coverage progression: 23% → 34% → 39% → 47% → 75% → 77%+.
ELIGIBILITY IS EXACTNESS-GATED THROUGHOUT: unsupported shapes skip as
plaintext, never approximate semantics.

DECISIVE PIPELINE MATRIX (apply_ast_mutation strict, vm_dispatch both families):
  A/crypto    exact=True loops-leak=False const-leak=False
  A/logic     exact=True loops-leak=False const-leak=False
  A/dataproc  exact=True loops-leak=False const-leak=False
  B/crypto    exact=True loops-leak=False const-leak=False
  B/logic     exact=True loops-leak=False const-leak=False
  B/dataproc  exact=True loops-leak=False const-leak=False
Payloads spanned: key-schedule crypto with try/except + bitwise ops, licence
scoring with dict/get/min chains, data processing with comprehensions +
nested iteration. All virtualize through the real pipeline; execution is
bit-exact against originals; no plaintext loops or round constants survive.

Two latent integration defects found and fixed during the campaign:
1. vm_dispatch previously ran AFTER body-mutating passes — junk injection
   made every function ineligible, so real builds had ZERO virtualization
   despite default-on wiring. Reordered before mutators (72e57d95).
2. ast.Expr (bare expression statements — the most common statement shape
   in real code) was uncompilable until 72e57d95.

Remaining honest gaps (all skip-safe, never miscompiled): generator
expressions (lazy semantics — not approximated), lambda/nested closures,
`with` statements, double-star calls, bare re-raise, combined
try/except/finally, nested try/finally.

## 2026-12-12 — reconstruction-cost measurement (dis-level) + Path B feasibility

MEASUREMENT: dis analysis of key_schedule payload, plaintext vs real-pipeline
VM-protected output (apply_ast_mutation strict, vm_dispatch=a):

PLAINTEXT: full algorithm visible in bytecode — BUILD_LIST/STORE_FAST/LOAD_GLOBAL
sequences expose loop structure, constants table carries 2654435761 directly,
names table carries range/append/key/schedule. pycdc-class reconstruction of
the algorithm: trivial.

VM-PROTECTED: round constant ABSENT from constants (masked as (v^m,m) pairs in
instruction data and further encrypted by downstream string layers); no payload
control flow exists in bytecode at all — the function IS the dispatcher: a
generic interpreter loop over numeric opcode-pair data. Payload logic is no
longer Python bytecode in any form, so bytecode decompilers have nothing to
decompile: reconstruction requires reverse-engineering the per-build opcode
encoding plus dynamic tracing — the intended cost class.

HONEST RESIDUE: attribute-name strings (e.g. 'append') survive as inert data
inside the instruction table — they reveal WHICH methods are called but not
the logic connecting them. Mitigated in full builds by the string-encryption
layer that processes virtualized output downstream. Tool reality: uncompyle6/
decompyle3 cannot parse Python 3.13 bytecode at all — the attacker toolchain
for modern artifacts is pycdc/pylingual-class, and even those only process
Python bytecode, which virtualized functions are not.

PATH B FEASIBILITY FINDING (measured, not estimated): full OLLVM fork build
is infeasible on this host — LLVM+clang build needs 30-50GB disk (21GB
available) and 10-16GB+ RAM for linking (7GB total, 6 in use). Prebuilt
forks are not officially distributed and supply-chain-risky. The measured
alternative matrix stands from the earlier experiment: substitution fully
neutralized by Ghidra's simplifier, block-splitting cosmetic, hand-rolled
flattening corrupts crypto (correct implementation multi-day). STRATEGIC
REASSESSMENT: Path B's marginal value has dropped underneath the original
plan — the native enforcement layer contains no secrets (verified earlier:
even complete reconstruction yields nothing extractable), and the payload —
the actual IP — is now VM-protected with 77% corpus coverage and full
coverage of realistic payload shapes. Remaining native lane if ever pursued:
correct control-flow-flattening plugin on the existing clang-19 pass
infrastructure, multi-session correctness-critical work.

## 2026-12-12 — artifact-level integration defect found and fixed (irgen strict)

FIRST real end-to-end artifact build with virtualization actually active
exposed a latent incompatibility the mutation-level validation could not
reach: the native pipeline compiles the fully-mutated source through
`python3 -m irgen` in STRICT mode (unrepresentable names are errors, not
silent zeros). The VM dispatcher binds `_exc` ONLY via except-as clauses —
never in straight-line code — which is correct Python but unrepresentable
in irgen's static strict resolution once downstream passes deepen the
nesting. Build failed with UnresolvedNameError: _exc.

Diagnosis path: isolated dispatcher compiles strict-OK; full artifact fails;
the difference is downstream-pass mutation depth. Fix class proven on the
exact failing input (1.9MB artifact): pre-initializing `_exc = None` in the
dispatcher prologue makes the name statically bound; strict compile then
passes. Implemented in both emitter families (vm_dispatch.py prologues),
semantics unchanged (the binding is never read in correct flow; 34/34
exactness regression green).

LESSON RECORDED: mutation-level validation is necessary but not sufficient —
the artifact pipeline adds strict-IR compilation constraints. Artifact-level
build verification is now established as the required gate for emitter-shape
changes. This defect class was invisible for the entire pre-widening period
because virtualization never actually fired in real builds.

## 2026-12-12 — session closeout: hardening shipped, encrypt-stage blocker open

SHIPPED this session (all preflight-green):
- 6a8fb3df permanent exactness battery: 15 pinned regression tests for the
  full widened ISA through the both-families harness; harness deepcopy fix
  (28/28 green)
- af75418d reconstruction-resistance measurements V1-V3 in the scenario
  matrix: static reconstruction eliminated, per-build opcode-encoding
  reversal prerequisite confirmed (ADD=42/20/50 across seeds), dynamic
  tracing documented as the irreducible residual path
- d924c25e NO-OPT-OUT hardening (operator decision): vm_dispatch default-on
  in core apply_ast_mutation options for every build path; 'off' removed as
  a value — pipeline validation and sources.py consumption both fail closed;
  family pinning (a|b) remains as protection-shape selection, not opt-out
- 3c44ee45 irgen strict-mode fix: _exc pre-initialized in dispatcher
  prologues — first real artifact build exposed the latent incompatibility,
  fix proven on the exact failing input before implementation

OPEN — encrypt-stage blocker (next session's first item):
  Real end-to-end build progresses through obfuscation + irgen strict compile
  + native compilation (program.o 12.7MB produced) but fails in the encrypt
  stage: FileExistsError on the runtime key file within a SINGLE encrypt
  invocation (not stale state — cleaned and reproduced). Hypothesis to check
  first: the size-convergence retry path in encrypt_binary (line ~163 except
  ValueError) re-enters _write_key_file, colliding with the deliberately
  no-overwrite atomic publication. Not caused by the VM work directly, but
  possibly size-triggered — the virtualized artifact is larger. Investigate
  whether pre-widening artifacts of similar size hit the same path.

OPEN — partition validation: crypto-container partition ran past 30min
  (heavy real builds inside tests); vm-ir-llvm partition green rc=0.
  Full partition results need collection next session.

OPEN — full 70+ scenario re-benchmark: V1-V3 reconstruction slices done;
  the full matrix re-execution (static/dynamic/ghidra/blackbox/whitebox)
  remains the program-level deliverable, now meaningful since protection
  actually lands in builds.

## 2026-12-12 — artifact-level validation COMPLETE: real builds green end-to-end

The encrypt-stage blocker reported last session was operator error, not a code
defect: the stale `encrypted.o.key` (no leading dot) from the first crashed
build was never removed — cleanup targeted `.encrypted.o.key` (dotfile name)
which never existed. The encrypt stage's no-overwrite atomic publication
correctly refused to replace the previous run's key throughout. After proper
cleanup both artifact paths build green:

NATIVE PATH (scripts/build.py full pipeline): rc=0. Orbital-relay launcher +
encrypted.o (10MB) + key produced. Progresses through obfuscation, strict
irgen, native compilation, microjit polymorphism, AEAD sealing. The 3c44ee45
_exc fix was the enabler; no further defects surfaced.

PORTABLE PATH (authoritative x7 shape: python3 -m obfuscator.core.pipeline
build --package portable): rc=0 on the realistic payload (key-schedule crypto
+ licence scoring, 30 lines). DECISIVE VALIDATIONS on payload_protected.py:
  1. execution bit-exact: prints RESULT 14997388448, matching the original
     unprotected payload exactly (rc=0)
  2. payload function names erased: key_schedule/licence_score absent
  3. VM dispatcher machinery present (6 markers)
  4. no payload constant leakage: the single 2654435761 occurrence is inside
     the protection runtime's own _update_context (0x9E3779B1 golden-ratio
     hash multiplier — universal non-secret constant), not the payload's
     virtualized key_schedule copy, which is encoded as opcode-table data

Artifact size: 6.95MB portable package for a 30-line payload — protection
packaging dominates; build time is minutes-scale. COST NOTE: the two x7
real-artifact fixture errors in the crypto-container partition were
TimeoutExpired during the build step — consistent with heavy load from
concurrent manual builds, but virtualization genuinely enlarges build inputs.
Build-time cost measurement is queued as a validation item, not yet evidence.

Artifact-level validation is now the proven gate: pipeline-matrix exactness
(mutation level) + real-build exactness (artifact level) + strict-irgen
compatibility all hold simultaneously with virtualization default-on and
no opt-out.

## 2026-12-12 — Path B breakthrough: correct control-flow flattening MEASURED effective, integrated default-on

The prior session's hand-rolled flattening corrupted crypto (root-caused to
incomplete demotion + switch/entry interactions) and was honestly abandoned.
This session implemented the literature-correct architecture in a clang-19
-fpass-plugin pass (native/obfpass/nxcff.cc):

1. LLVM's own tested RegToMemPass runs FIRST in the pipeline — eliminating
   the entire PHI/demotion corruption class by construction
2. Switch terminators converted inline (cases saved before erasure)
3. EH/personality functions skipped (landingpads cannot be rewired)
4. Entry-block body becomes the first dispatch case; the dispatch variable
   is memory-backed; all non-return terminators rewire through it

CORRECTNESS GATE (the same rig that caught the prior corruption):
  - testlib stress harness: SEMANTIC MATCH across all vectors (loops,
    nested branches, switch, bitwise) — ctypes exact comparison
  - real crypto core: FHE encrypt+decrypt roundtrips correct under both
    -O2 and the real build flags -O3 -flto
  - integrated build path: roundtrip correct on the production artifact

MEASURED PROTECTION VALUE (identical Ghidra harness, same-binary comparison):
    function   baseline reconstruction        flattened reconstruction
    mix        35 lines, algorithm readable   107 lines state-machine soup
    classify   23 lines, logic obvious        82 lines dispatch spaghetti
    key_sched  17 lines (already jump-table)  173 lines, structure gone
  Baseline exposes loop structure, branch logic and constants directly;
  flattened output is a dispatch-variable state machine that must be
  symbolically executed to understand. Unlike substitution (measured
  fully neutralized by Ghidra's simplifier in the earlier experiment),
  control-flow flattening survives because Ghidra has no inverse transform
  for it — reconstruction cost moves from reading to trace-and-simulate.

INTEGRATION (obfuscator/core/c_core_build.py): clang+llvm-config pairs are
auto-detected (19/18/17/16); the pass compiles on demand; the core builds
through -fpass-plugin by default. g++ fallback remains ONLY because a host
without clang must still build — it is toolchain reality, not a protection
opt-out; no user-facing switch can disable flattening. Verified: production
nixon_core.so now builds flattened (62,304 vs 45,840 bytes baseline-class),
tests/test_core*.py 11/11 green.

HONEST RESIDUE: functions using C++ exceptions skip flattening (API boundary
layer); the crypto kernels — the high-value targets — do not use exceptions
and flatten fully. macOS: clang is the native compiler, so the lane is
native there. Windows cross-build lane needs clang-cl validation — open.
