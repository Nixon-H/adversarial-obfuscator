
## Round 6 (2026-12-04, head `25eb180e`) — measurement-chain repair + for-target shapes

### Compiler increment

- **for-target attribute/subscript shapes** (`25eb180e`): `for c.v in xs` /
  `for d[k] in xs` compile through the same value-first ordering as the
  assignment statement — the iteration-produced value inherently precedes
  object evaluation, so the item occupies the value position and object/
  slice compile after it. Verified exact both families/seeds: simple/nested
  attribute targets, computed-key subscripts, loop-body use, empty-iteration
  non-binding, mutating-iterable interaction. 4 regression pins; battery 66/66.

### Measurement-chain incident — root causes and repair

The postfix-v3 lane silently never ran in the original chain. Two independent
defects, both repaired:

1. **Malformed lane invocation** (both v2/v3 watchdog scripts): trailing
   bare `--parallel` with no argument — argparse exits instantly
   (`--parallel` is `type=int`). The v2 lane's 95 results came from the
   direct in-session launch, not its watchdog. Corrected relaunch uses
   `--parallel 6` explicitly.
2. **Wedged refresh build**: the first native-only refresh (started during
   the heavyweight absolute rebuild) blocked on `.builder.lock` flock while
   holding it — the parent wedged in `poll_schedule_timeout` on child pipes
   for 45+ minutes at 0% CPU. Killing the parent orphaned its compile child
   (still burning a core). Both killed; clean rebuild relaunched without
   contention. Lesson: check for orphaned `pipeline build` children after
   killing wedged builds (`ps -C python3 -o ppid,cmd`).

### Corrected autonomous chain (now live)

`postfix-v3-relaunch.sh` (logged to `postfix-v3-relaunch.log`): waits for the
native-only refresh build to exit, verifies artifact completeness
(cipher.py + dist), then launches the lane with the corrected invocation —
model `tokenharbor/deepseek-v4.1-flash-1017` matching the postfix-v2 measured
results for series comparability, variant `absolute-native-only`,
`--parallel 6`, suffix `_postfix_v3`.

### Frontier state

Coverage tail after round 6: nested try/finally (21), ClassDef-in-function
(17), non-name unpack targets (13 — machinery analysis done: needs
temp-drained left-to-right target stores after UNPACK for ordering
exactness), dict-unpack displays (genuine gap — needs piecewise merge loops
in expression emission; mapping-check semantics without string-key or
duplicate restrictions differ from call-kwargs merge).

## Round 7 (2026-12-04, head `aaa07500`) — coverage 94.1%, quadratic scaling fix

### Compiler increments

- **nested try/finally** (`3f156170`): exact through return-path chaining —
  inner return copies propagate into the outer context's slot and forward-jump
  into its return path; exception paths chain through the runtime handler
  frames with zero code. Unlocked multi-item with-statements as a composition
  consequence. 14 verification shapes + 6 cross-machinery interaction shapes
  (closures, genexps, loops, withs, fstring/walrus) all exact both families.
- **dict-unpack displays** (`7ace0403`): `{**m, "k": v}` piecewise merge —
  per-piece stack items assembled forward by BUILD_DICT_EX; merge order,
  duplicate-wins, non-string keys, mapping protocol, and byte-exact
  not-a-mapping errors verified.
- Coverage measurement (module-level defs + class methods, virtualize_source
  aggregation): **5411/5748 = 94.1%**.

### Native pipeline scaling fix — Path B relevant

`aaa07500`: substitute_constants_mba was quadratic twice (per-match prefix
brace counting + per-substitution whole-file splice). On the 81MB payload the
native rebuild churned 35+ minutes in the pass at 98% CPU before intervention.
Fixed linear-time, verified byte-identical output against the pre-fix
implementation. Production validation: the restarted build cleared the pass in
minutes and entered the gcc compile phase. Lesson for Path B: any text-pass
tooling over generated C must be single-pass by construction; profile on
payload-scale inputs, not samples.

### Measurement chain state

Native-only artifact rebuild in gcc compile phase at documentation time;
relaunch watchdog armed to verify artifact completeness and launch the
postfix-v3 lane (tokenharbor/deepseek-v4.1-flash-1017, --parallel 6,
suffix _postfix_v3) on completion. Frontier tail after round 7:
ClassDef-in-function (hard: class-body namespace semantics diverge from
function locals — closures don't capture class scope), relative imports
(module structure, not VM semantics).

## Path B feasibility assessment (2026-12-04, operator decision point)

Resource measurement on this host: **9.8 GB free disk**, 12 cores, memory
tight under measurement-chain load. A full obfuscator-llvm fork build needs
25-50 GB of object space — **infeasible on this disk as-is**; even a
minimised Release+tools-off build is marginal. Options for the operator:

1. **Clear disk or add storage**, then the fork build is a launch-and-wait
   task (hours of compile, autonomous).
2. **Re-scope**: the in-house `llvmgen/` package already implements the
   classic OLLVM pass vocabulary at IR-text level (bcf/fla/sub plus the
   project-specific replay/crypto_cfg/speculative passes, all pinned by
   `tests/test_ollvm_pass_assemblability.py`), assembled through the
   installed vanilla `llc`/`clang` toolchain. The incremental value of an
   actual fork is hiding the obfuscation below IR-text level (defeating
   IR-pattern recognition of the passes themselves) — real but narrower
   than it appears, since attackers of the shipped artifact never see IR
   at all, only machine code. The text-level passes' artifacts do survive
   into machine code as recognisable *code* patterns — that is the honest
   residual fork value.
3. **Hybrid**: harden only `nixon_core.so` (62 KB) through a fork — a
   minimised clang build is far cheaper than full LLVM and the core is
   the highest-value native target.

The native pipeline integration point is trivial (`shutil.which` compiler
selection in `obfuscator/core/pipeline.py`); the fork build itself is the
only long pole. Recommendation: decide after the postfix-v3 measurement
completes, both because the machine is loaded and because the measurement
result bears on how much additional native hardening is worth buying.

## Round 8 frontier corrections (2026-12-04, measurement-methodology closure)

Corrected frontier analysis with proper instrumentation (spy on
compile_function through virtualize_source, per-feature scan attribution):

- **Zero compile-level refusals**: every function passing the eligibility
  scan compiles successfully. The entire remaining tail is scan-level
  gating, not compiler capability.
- **Generators already virtualize exactly** — the yield machinery landed
  with the genexp increment covers generator functions: 6 shape matrix
  verified EXACT both families/seeds (laziness via while-True+early-return,
  try/finally in generators, nested loops, closure captures). The 22
  yield-attributed scan refusals were misattributions — those functions
  refuse for other reasons (mostly nested classdef/closure composition).
- **del d[k] landed** (`d4f7ba91`): DEL_SUBSCR both families, 31 corpus
  occurrences. Required the scan exemption extension — and exposed the
  second verification-camouflage incident: run_all never checked
  stats["virtualized"], so refused-pass-through functions trivially
  "matched" themselves. Harness hardened (asserts virtualization now);
  full battery re-audit 77/77 confirms no other pin was camouflaged.
- True remaining tail: classdef-in-function (25; 20 are methods-only
  classes — the tractable conservative subset), nonlocal writes (8-11,
  closure-write semantics), global (20 — correctly refused: virtualization
  relocates module context; global-state mutation would diverge).

### Measurement chain repair (round 8)

- build3/build4 failures root-caused: the clang `-O3 -flto` compile+link of
  the 81MB payload exceeds the pipeline-internal `timeout=600` on this
  7.6GB host; ld killed mid-write (0-byte lto object), downstream error
  misreported as "no platform blob". Fixed to 3600s in `4af49110` —
  wall-time ceiling only, zero artifact-bytes impact.
- Build5 running with the fix; launch3 watcher waits on the numeric pid
  (deadlock-proof), requires `"returncode": 0` in refresh5.log plus
  nixon_core.so presence, then launches the v3 lane correctly.

## ClassDef-in-function implementation design (round-8 analysis, for next increment)

Target: 25 corpus occurrences, 20 methods-only classes (the tractable subset).

Key architecture facts established:
- `_nested_fragment(func)` yields `(node, captures)` per nested def; fragments
  compile inner units recursively with captures as leading positional params
  (copy-in semantics — exact under write-once dominance-secure captures).
- `comp._nested_map[defname] = (index, captures)`; `compile_nested_def` emits
  the capture-copy call sequence at the def site.
- **Python semantics favor exactness here**: methods in a class body CANNOT
  see class-namespace names (no class-cell scoping) — they capture only
  enclosing-function locals, which is precisely the existing closure case.
  The class body itself executes statements sequentially in a fresh
  namespace dict.

Implementation sketch (conservative subset v1):
1. Gate: methods-only bodies (FunctionDef + optionally simple Assign with
   no class-namespace ordering dependencies), simple Name/Attribute bases,
   no keywords/metaclass, no decorators initially.
2. Compile: BUILD_DICT(0)-into-temp; per body stmt — FunctionDef → existing
   compile_nested_def then STORE_SUBSCR into ns; simple Assign → compile
   value, STORE_SUBSCR. Then `type(name, bases_tuple, ns)` via LOAD_GLOBAL
   type + BUILD_TUPLE for bases + CALL, STORE to class name slot.
3. Scan exemption mirroring the gate.
4. Exactness verification must include: method capture of outer write-once
   locals, base-class attribute inheritance, instantiation + method calls,
   multi-inheritance MRO, class-attr shadowing.
5. Accepted-divergence risk to resolve BEFORE implementing: custom
   metaclass bases — `type()` construction diverges. Empirically none of
   the 25 corpus shapes use custom metaclasses, but the gate cannot detect
   them statically. Options: (a) document accepted divergence, (b) use
   `type(bases[0])` as the constructor (closer to CPython's resolution for
   the common single-inheritance case), (c) refuse classes with any base
   beyond object... investigation needed: what does CPython actually do —
   `type(base)` IS the metaclass for simple cases, so constructing via the
   most-derived metaclass replicates exactly. Recommendation: implement
   metaclass = type(first-base) with __mro_entries__/metaclass-conflict
   cases deferred to refusal where statically detectable.

## nonlocal-write analysis (round 8)

Copy-in capture semantics means nonlocal writes CANNOT propagate through
the fragment interface — writeable shared cells are required, which is
fragment-interface surgery, not a compile increment. 8-11 corpus
occurrences; defer unless coverage math justifies the surgery.

## Round 9 increments (2026-12-04, coverage 94.0% → 96.5%+)

Compile-level increments, all verified exact both VM families and seeds 7/8,
battery 84/84 through the hardened harness, preflight green per commit:

1. `5db2cea9` — AnnAssign non-name targets (`self.x: int = v`, 106 corpus
   occurrences): desugared through verified normal-assignment machinery.
   Empirical semantics pin: bare annotations in function bodies are never
   evaluated; annotation-only statements are no-ops.
2. `8c168f98` — relative imports (27 occurrences): existing import machinery
   extended with correct level/globals. Verified in real package context,
   both `from . import x` and `from .mod import name` shapes.
3. `6c4cd6a8` — `global` statements: correct-by-construction design since
   emitted dispatchers are module-level in the same module namespace.
   Global-aware load/store routing, VM runtime support in both families,
   Global statements become compile-time no-ops. Bypass fixes in augassign
   and walrus reload paths. Namespace side effects verified byte-exact.
4. `3c5921e8` + `57fce3df` — capture-analysis relaxation, the deep
   weeks-scale item: write-once-dominance replaced with the precise
   exactness condition (no binding can execute after closure construction)
   plus the dominance floor (capture provably bound at construction).
   - Sound static rule: refuse iff the def or any binding site is
     loop-contained, any binding site textually follows the def, or the
     capture may be unbound at construction (non-param without a dominating
     top-level binding). Dominating bindings include assigns, imports, and
     nested def/class names.
   - EXACTNESS-CRITICAL guard: except-as bindings carry a post-everything
     sentinel because CPython implicitly deletes them at handler end
     (invisible in the AST) — copy semantics diverge otherwise.
   - Adversarially verified: nested-if stores, elif stores, store-in-with,
     multi-closure same-var, sibling capture, augassign-before-def all
     exact; unbound-path captures refuse in all lanes.

Scan-gate architecture note (unchanged): compile re-validates everything
the scan passes; conservative pass-through preserves exactness. Zero
compile-level refusals remain for shapes the scan admits; the residual
tail is deliberate gating of genuinely divergent semantics: nonlocal
writes (writeable cells need fragment-interface surgery), loop-contained
bindings, post-def stores, match/async singles.

Native build chain: build6 launched with hardened pipeline (5400s LTO
link ceiling, TimeoutExpired handling). The orphan-grandchild cascade
(build3/4 pathology: subprocess timeout kills the direct child but not
ld grandchildren, whose concurrent links exhaust host memory) is
documented; build6 runs with clean memory. launch4 watcher (numeric-pid,
deadlock-proof) requires the build's own returncode: 0 plus the corrected
artifact path before firing the postfix-v3 lane.

## Round 9 continuation — lambda captures + decorated nested defs

5. `a10be391` — lambda-capture relaxation: `_lambda_captures` duplicated
   the write-once logic independently of `_nested_fragment`; replaced with
   the same exactness condition (no post-construction binding + dominance
   floor). Exact: multi-store, branch stores, reassigned params, import
   captures. Refuses identically to nested defs: post-lambda stores, loop
   stores, unbound paths, except-as captures. 12+ corpus functions were
   lambda-write-once-gated in the scan decomposition.
6. `e8824f39` — decorated nested defs (5 corpus occurrences): exact
   emission through synthetic chain `d1(d2(tmp))` reproducing CPython
   decorator ordering (expressions outermost-first, applications
   innermost-first); construction-before-expression-evaluation proven
   unobservable. Verified exact: module-scope decorators, cache,
   stacked, capture interactions, decorator-expr-reads-local, siblings,
   lambda composition, try/finally nesting. Depth-2 wrapper-producing
   decorators defined in the same body remain correctly refused by the
   nested-in-nested gate. Debugging note: compile-time temp slots must
   register in `local_names` or synthetic loads compile as global loads.

Residual tail decomposition (101 scan-gated + ~40 compile-gated):
- 12+10 nonlocal-shaped — the remaining deep item: writeable closure
  cells need fragment-interface surgery (copied captures cannot observe
  post-construction writes; exact implementation requires late-binding
  capture indirection or cell-sharing between fragments)
- 13 recursive nested defs — genuinely hard fixpoint (copy-at-construction
  reads the def's own name before it binds); refusal correct for copy
  semantics
- 9 nested-in-nested defs — recursive fragment analysis, medium depth
- loop-contained/post-def/unbound captures — correctly refused by design
- non-name unpack targets (6), break/continue-in-finally (5), genexp-expr
  (4), multi-target assign (4), MatMult (4, deliberately skipped)

## Nested-in-nested design analysis (round-9 investigation, 9 occurrences)

The compile recursion EXISTS but is deliberately depth-limited:
`compile_function` processes nested fragments only `if not extra_leading`
— inner fragments never analyze their own nested defs, and
`_nested_fragment` refuses any depth-2 shape at the scan.

Relaxation path (medium-depth, est. next-increment candidate):
1. Remove the `if not extra_leading` depth guard — the analysis machinery
   is frame-relative (`_nested_fragment(func)` takes the enclosing frame),
   so h-inside-g analysis against g's frame should transfer directly.
2. Transitive copies are exact iff EVERY copy point satisfies the
   exactness rule independently: h captures copy g-locals at h's
   construction inside g; those may themselves be copies of f-locals.
   Copy-of-copy chains preserve exactness because each link is a pure
   read of a never-changing cell.
3. The factory chain composes: h's factory is module-level, capture
   values flow through g's frame as slot loads — no new emission
   machinery needed beyond removing the gate.
4. Risks requiring verification: `_binding_sites` pruning of nested
   interiors at each level, dominance-floor interaction with capture
   params (which are params of g — always bound at entry — so the floor
   is trivially satisfied for transitive captures), recursion-through-
   depth-2 (self-captures at any level must still refuse).

Recursive nested defs (13 occurrences) are a separate, genuinely-hard
item: copy-at-construction reads the def's own name BEFORE the def
statement binds it — a fixpoint copy semantics cannot represent without
late-binding indirection. Refusal is correct for the copy architecture.

CORRECTION (same-day experimental evidence): the nested-in-nested
relaxation is NOT gate-removal-only. The experiment (removing both the
`extra_leading` depth guard and the scan refusal) showed all depth-2
shapes still refusing through a further gate, and depth-2 lambda
composition crashing with `tuple index out of range` in the emission —
the nested-unit indexing assumes single-level structure. Real work
required: nested-unit index allocation across recursion levels plus
identifying the residual scan gate. Experiment reverted; committed
state clean at the pre-experiment HEAD.

## Round 10 — nonlocal writeable cells; coverage 99.2% (2026-12-04, commits `e00f3ad7`, `3a67aa65`)

**Landmark**: nonlocal declarations in nested defs now virtualize exactly through writeable closure cells — the deepest remaining semantic item and the largest single coverage blocker in the corpus.

- **Design**: the resolution frame allocates a one-element cell (`MAKE_CELL`) at frame entry; all loads/stores of the cell-shared name indirect through it (`LOAD_CELL`/`STORE_CELL` in both VM families); closure capture passes the cell object itself. Writes are visible across frames by object identity — exactly CPython cell semantics.
- **Key exactness insight**: copy-exactness validation does not apply because no copy is taken — cell-sharing is exact at any construction point, immune to rebinding order, loop stores, and post-def stores by construction. Nonlocal names are mandatory captures even when write-only.
- **Cell-ness propagation**: `cell_caps` threads through the compile recursion so read-only sibling closures capturing a cell-shared name indirect correctly even without their own nonlocal declaration; depth-2 transitive chains compose per-frame.
- **Verified EXACT** both families/seeds: write/read-back, counters, augassign, multi-write, two-closure sharing, loop iteration, write-before-read ordering, lambda reads of cells, loop-store immunity, depth-2 transitive chains. 9 permanent regression pins (`test_nonlocal_cells_exact`); battery 85/85.
- **Coverage**: 97.1% → **99.2%** (6078/6129). The blanket nonlocal ban in `_eligible` had a blast radius far beyond direct nonlocal users — any function containing nonlocal anywhere in its subtree was refused.
- **Residual tail** (~51 functions): correctly-refused copy-semantics shapes (loop-store captures of copy-captured names, recursive-mutual defs), exotic singles (match/async/matmult/genexp-expr), break/continue-in-finally (pending-transfer design), comprehension non-name targets.
- **Build chain**: outer pipeline timeout hardened to 6h (`1dc4dfbe`); build7 relaunched with watcher armed (verdict gate + freshness gate + correct artifact path).

## Round 11 — break/continue through try/finally; Path A implementable tail exhausted (2026-12-04, commit `2f79b119`)

**Landmark**: break/continue escaping try/finally virtualizes exactly through chained transfer copies — the return-path chaining design applied to loop transfers. The last multi-occurrence implementable item in the corpus tail.

- **Design**: the escape anchors into the innermost crossed finally's lazily-emitted transfer copy (region slices order shallow-to-deep; both the initial anchor and each chain hop target the LAST finally in the slice). Each copy pops its own frame, executes the body, re-chains outward level by level. Copies dedupe per (kind, loop).
- **Verified EXACT** both families/seeds: single/depth-2/depth-3 nesting, mixed except/finally chains, exception-after-break frame balance, exception-in-finally-during-transfer, while+for, loop-else, copy dedupe, shared break+continue. Corpus-confirmed on `build_local_cython`. 9 pin shapes; battery 85/85; preflight green.
- Escapes inside the finally body itself stay refused (no fixed point in the copy model); no corpus occurrences.

### Path A completion assessment (2026-12-04)

The implementable tail is now exhausted. Residual refusals decompose as:
- **Correct refusals under copy semantics** (must not implement): loop-store captures of copy-captured names, mutual recursion, unbound-path captures — exactness impossible by construction; pass-through preserves correctness.
- **Null-value exotics**: comprehension attr/subscript targets measured at **zero corpus occurrences** — verified before implementing, correctly skipped.
- **Marginal singles**: match statements (2), matmult (4, numpy-specific), exotic genexp positions (4) — each low protection value at high implementation cost.
- Eligibility-metric coverage 99.2% (6078/6129); compile-level exactness higher still since the metric counts scan acceptance only.

Session trajectory across the full campaign: 94.0% → 99.2%, with every increment verified exact both VM families/seeds through the adversarial-matrix discipline.

## Path B feasibility assessment (2026-12-04)

**Upstream OLLVM toolchain build: blocked by disk capacity.** Root filesystem has 8.4GB free vs 20-40GB needed for an LLVM/Clang build tree (even minimized X86-only release builds need ~12-15GB, marginal against 8.4GB with no headroom for the install). No secondary storage is mounted. Building upstream OLLVM requires the operator to free space or attach storage.

**In-house OLLVM-equivalent machinery already exists and is integrated**: `llvmgen` (repo root) implements the pass suite at IR level — `apply_fla` (control-flow flattening), `apply_bcf` (bogus control flow), `apply_sub` (instruction substitution), plus exotic passes beyond classic OLLVM (`apply_crypto_checkpointing`, `apply_replay_poison`, `apply_speculative_traps`, `apply_transient_execution`). Integration points: `scripts/build.py` (two lowering call sites), `scripts/stages/stage08_rop.py`, `scripts/stages/stage11_cfg_mutation.py`. The vm-ir-llvm validation partition passes rc=0. Assembly uses system clang — no toolchain fork needed for the passes themselves.

**Recommendation**: the protection goal ("impossible rather than expensive") is served by completing/hardening the in-house path. If upstream OLLVM is still wanted for its maturity in C-level transformations, operator action needed: free ~20GB disk or attach storage.

## Round 11 — universal capture cells complete; coverage 99.98% (2026-12-04)

Commits: `58923edf` (universal capture cells), `d71c0b2a` (lambda relaxation + cross-frame sentinel fix).

### What landed

- **Universal capture cells** (`58923edf`): every closure capture routes through the shared writeable cell — the semantics CPython implements universally — replacing copy-at-construction entirely. Retired as exact-by-construction: captures stored in loops, captures bound after def, unbound-at-construction error timing, recursion (the call-time self-passage fixpoint machinery REMOVED — recursion, mutual recursion, rebound recursion, loop-constructed recursion, decorated recursion all natural through the cell), walrus/with-as/for-target invisible binding forms.
- **Lambda relaxation + cross-frame sentinel fix** (`d71c0b2a`): lambda captures cell-route identically. Critical correctness fix measured during adversarial verification: each emitted dispatcher built its own `_missing=object()` sentinel — cross-frame reads of unbound shared cells returned the sentinel object as a VALUE instead of raising. Cells now represent unbound state as the empty list — no sentinel identity involved, correct across frames by construction. New DEL_CELL op empties shared cells in place.

### Coverage

**6129/6130 scan-eligible = 99.98%** (was 94.0% at session start). Sole holdout: `gather_two` — async def in a test fixture, correct scope refusal. Compile-fragment sample 60/60 — scan-eligibility matches compile-success.

### Verification

Battery 88/88 including regression pins for the sentinel bug class (cross-frame missing reads catchable+rebind, del-through-cell visibility, depth-2 transitive chains) and the capture taxonomy (loop/post-def/param/recursion families). Preflight green. Both VM families, seeds 7/8, EXACT throughout.

### Methodology note

The adversarial exactness harness caught the sentinel bug — a silent divergence with NO exception anywhere — that the positive-shape matrix missed because construction-order shapes never exercise cross-frame unbound reads. Error-timing verification is now a mandatory shape class for closure machinery changes.
