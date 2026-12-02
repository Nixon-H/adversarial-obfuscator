# Native vs Python: execution architecture, feature parity, cross-platform packaging, and migration design

Status: current reference document, evidence-based. Every claim cites the
implementation. Written 2026-12-02 as the stage 3–5 analysis of the native
migration programme; supersedes any informal framing of "Python runtime vs
native runtime" as two independent implementations.

## 1. The fundamental architectural truth (read first)

**The artifact is always a Python program. There is no independent native
runtime.** Evidence, end to end:

1. The shipped artifact's outermost layer is a Python loader script —
   `obfuscator/core/pipeline.py::generate_hybrid_loader_script` emits it as
   text; it executes under CPython in every configuration, including
   `--native-only`.
2. The payload executes through CPython in BOTH carriers:
   - **bytecode fallback**: the AST-transformed payload compiled with
     `compile()` and embedded as marshalled bytecode; the loader execs it
     (`_exec_fallback` in the loader template).
   - **native blob**: the *same* AST-transformed payload compiled to C by
     Cython and gcc into a CPython extension module
     (`obfuscator/core/pipeline.py::build_local_cython`); the loader
     `dlopen`s it (`_load_native`). A Cython extension executes Python
     semantics through the same CPython runtime — objects, reference
     counting, exceptions — merely with the frame loop compiled instead of
     interpreted.
3. ALL enforcement orchestration lives in the Python loader: key-share
   reconstruction, build-salt and operator-mask derivation
   (`_nx_key_reconstruct`), hwid fingerprint collection and unlock
   (`_nx_hwid_unlock`), merkle/HMAC self-check (`_nx_self_check`), CFI chain,
   trial gate, licence/token gates, kill ladder, fork guard, snapshot/stdlib
   audit gates, watermark gate, section-pack streaming, and the dlopen/exec
   dispatch itself.

Consequences the migration programme must respect:

- **"Removing the Python runtime" is not a coherent objective for this
  product** as currently architected: something must execute before any
  native code exists in memory — the bootstrap that decrypts and loads the
  native blob is that something, and it is Python. Even a hypothetical
  compiled launcher embedding CPython would still *be* a Python runtime.
- What CAN be eliminated — and already exists — is the **bytecode fallback
  carrier**: `--native-only` ships artifacts with no marshalled payload
  (`fallback_blob_val = "DISABLED"`,
  `obfuscator/core/pipeline.py` line ~4016). The genuine engineering
  questions are *when that is safe*, *what it costs portability*, and
  *what proof exists that no silent fallback remains*.
- Migrating loader enforcement into native code is bounded by a circular
  dependency: enforcement that must run BEFORE the blob is trusted cannot
  live inside the blob. It could in principle live in a separate shipped
  native library (the `nixon_core.so` pattern), but §5 shows why that buys
  effort-only security at a measured correctness cost.

## 2. What each component actually is

| Component | What it is | Runtime role in artifact |
|---|---|---|
| Python loader (emitted) | Python text outer layer of every artifact | ALL enforcement orchestration + bootstrap + dispatch; always present |
| Bytecode fallback blob | marshalled code object of the transformed payload, compressed/encrypted | executed iff native path unavailable/declined; identical payload semantics |
| Native payload blob (`.so`/`.pyd`/`.dylib`) | Cython-compiled CPython extension of the same transformed payload | preferred carrier when present for the host platform; identical payload semantics |
| `native/enforcement.c` | C compiled INTO every blob: `nx_apply_protections` — prctl/rlimit/PT_DENY_ATTACH anti-dump + signal hygiene | called by the loader after dlopen, before module init; fail-closed if absent |
| `nixon_core.so` (`native/core.cpp` + `whitebox_feistel.cpp`) | whitebox Feistel crypto + CompileToMarshal primitives | non-portable PACKED lineage only: shipped beside the artifact, key-mixed into blob key (`sha256(nixon_core.so)` binding); NOT part of the hybrid-loader maximum path |
| `native/simd_vm.c` | SIMD VM experiment | not wired into shipped artifacts (research/native tooling) |
| `kernel_gen`/`kernel_fast` natives | optional Cython fast-tier for `--lowering` call-shape rewrites | opportunistic acceleration with exact-semantic fallback to builtins; absence never changes behavior |

## 3. Feature inventory: bytecode fallback vs native blob

Both carriers execute the SAME AST-transformed source
(`build_local_cython` applies `apply_ast_mutation` with the same options as
the fallback before compiling — fail-closed since 2026-11-17). Differences:

| Feature | Bytecode fallback | Native blob | Evidence |
|---|---|---|---|
| Payload semantics | full Python | identical (same source, same transforms) | `build_local_cython` AST application |
| `func_transform` pass | applied | **NOT applied** — disabled in native mode | `ast_options` construction: `'func_transform': not getattr(args, 'native', False)` |
| `reflection` pass | applied | **NOT applied** — disabled in native mode | same site |
| String sealing / all other transforms | applied | applied identically | 2026-11-17 fail-closed fix |
| Anti-dump enforcement | loader Python ctypes block (emitted only when a Python path to plaintext exists) | `enforcement.c` inside the blob, verified before init | enforcement.c header + `_load_native` call ordering |
| HWID node-lock | sealed content | sealed content (since `b416e87e`) | REGRESSION_TRACEABILITY F5 |
| Execution speed | interpreter | compiled frame code — faster; no unmarshal step | Cython nature |
| Symbol visibility | bytecode names obfuscated per transform layer | C-level symbols leak internals (`checksum`, `_nx_call_remote` measured round 4) | round-4 shapes lane |
| Confidentiality class | falls to customer-model attacker | identical class — effort higher, class unchanged (100/100 records recovered statically round 3) | round-3 native lane |
| Platform reach | any CPython of the gated version | only platforms/archs/python-versions a blob was compiled for | §4 |

### What is actually lost in native mode today

`func_transform` and `reflection` are the two transform families disabled
when `--native` is selected. They are disabled because they emit dynamic
Python constructs (runtime function re-wrapping / introspection-driven
rewrites) that Cython's static compilation model cannot faithfully compile
— a silent semantic-drift hazard, so the build correctly turns them off
rather than compile them wrongly. **This is the complete list of
intentional native-mode transform exclusions found in the build logic**;
everything else in the gate set (hwid-lock, trial, KOD, driver-check,
name-gate, watermark, provenance, VM dispatch, shard keying, sectioning)
is loader-resident and therefore identical across carriers BY CONSTRUCTION —
the loader does not care which carrier it ultimately dispatches to.

### Silent degradations audit (negative result)

Reading the build logic for native-mode conditionals finds no other
transform or protection silently dropped in native mode. The one
behavioral difference beyond the two exclusions is operational: native
compilation can FAIL (Cython/gcc errors, unicode/latin-1 emission, exotic
constructs), and the build then ships fallback-only with a warning — a
loud degradation, not a silent one (measured-defect comments at
`pipeline.py` ~6198 require placeholder substitution failure to kill the
build rather than ship an artefact advertising native).

## 4. Cross-platform native packaging — the honest picture

**A Linux `.so` cannot execute on Windows or macOS.** The design
acknowledges this with the platform-keyed blob dict:

- `obfuscator/core/pipeline.py::find_native_blobs` collects per-platform
  binaries from `.native_blobs/`: `.pyd` → windows, `.so` → linux,
  `.dylib` → darwin, `*.android.so` → android. The artifact embeds the
  dict `{'windows':…,'linux':…,'darwin':…,'android':…}` and the loader
  selects the host platform's entry at runtime.
- Each entry is ALSO architecture-specific (x86_64 vs arm64) and
  CPython-version-specific (a cp311 extension does not import into cp313;
  ABI tags). The dict has no architecture or ABI dimension — one binary
  per OS, so the OS entry must match the build host's arch/interpreter.
- Compiling those binaries requires running Cython+gcc/msvc on each
  target platform (or cross-compile toolchains of escalating fragility):
  **per-OS build infrastructure is required for multi-OS native artifacts.**
  The pipeline contains farm infrastructure for distributed builds, which
  is the designed answer to matrix compilation.

Runtime behavior when no compatible blob exists:

| Build mode | Behavior on blob-less platform |
|---|---|
| default (fallback present) | runs the bytecode fallback — correct, portable, loud-or-silent per build log but deliberate |
| `--native-only` | nothing Python remains to run; the artifact refuses — correct fail-closed behavior for a locked deployment |
| `--portable` | no native content at all by construction; pure-Python single file, runs on any gated CPython |

**Single-file distribution vs universal portability — they are not
equivalent, and the product offers each at the expense of the other:**
the single `.py` artifact is always one file; universality comes either
from the pure-Python portable build (no native benefits) or from embedding
a per-platform binary matrix (build-cost heavy, and the matrix is one
binary per OS with no arch/ABI dimension today). There is no configuration
in which one artifact delivers native execution on every OS — that is a
property of compilation targets, not of packaging.

## 5. Migration feasibility analysis — what can move native, what cannot, why

### 5.1 Already native (pre-programme)

- Payload frame execution (Cython carrier).
- Anti-dump enforcement (`enforcement.c`, in-blob, verified before init).
- Optional lowering fast-tier (`kernel_fast`) with exact-semantic fallback.

### 5.2 Migratable in principle, negative value in practice — REJECTED with reasons

Loader-resident enforcement candidates: hwid fingerprint collection, PBKDF2
key derivation, merkle/HMAC self-check, trial/licence gates, key
reconstruction.

1. **Circular trust dependency**: this enforcement decides WHETHER the
   native blob may load. Implementing the decision inside the blob
   inverts the dependency; implementing it in a second shipped native
   library (`nixon_core.so` pattern) does not — but:
2. **The security gain is effort-only, and the campaign measured what that
   is worth**: round-3 recovered 100/100 native-carrier records statically
   with the customer shard; round-4 patched every client-side gate under
   the white-box model. Enforcement on the customer host is soft in ANY
   language because the customer controls the interpreter AND the binary.
   Moving the same logic from Python to C raises per-attack hours without
   changing the outcome class — while:
3. **The correctness cost is real and measured**: F1 (the hwid fingerprint
   mismatch) happened precisely because two implementations of one
   derivation drifted. Every enforcement function duplicated in C must
   reproduce byte-exact behavior (fingerprint formatting, PBKDF2 inputs,
   hash chunking, filter semantics) or legitimate customers brick. The
   round-3 Docker-bridge fragility finding shows how thin the margin
   already is with ONE implementation.
4. **Portability cost**: every C enforcement addition multiplies the
   per-platform build matrix from §4.

Conclusion with evidence: migrating loader enforcement to native is
REJECTED as a programme objective — it spends correctness and portability
to purchase analysis-effort increases of a class the benchmark campaign
already proved irrelevant to the outcome. This is exactly the
"cannot be migrated without compromising correctness, security,
portability, or maintainability" case the programme charter anticipates;
the alternative (operator-shard + remote split) is already the measured
control for the same risk.

### 5.3 Genuinely valuable native-direction work — the actual programme

1. **Carrier parity closure**: investigate whether `func_transform` and
   `reflection` can be made Cython-safe (they are the only two native-mode
   exclusions). If a pass is fundamentally interpreter-dependent, document
   it as a permanent bytecode-only feature and make the CLI say so.
2. **`--native-only` as a first-class deployment mode**: formalize the
   platform matrix story (per-OS blob production, arch/ABI dimension),
   with fail-closed behavior and operator-visible matrix reporting.
3. **No-silent-fallback proof infrastructure**: tests proving that in
   native-only mode no configuration of failure invokes the Python
   fallback, and that in default mode fallback use is deliberate.
4. **Runtime enforcement stays Python — documented as architecture, not
   as debt**: the loader bootstrap is inherently pre-native; see 5.2.

## 6. Python components: runtime vs legitimate non-runtime

**Runtime (in artifact), inherently Python and staying so:** the loader
(bootstrap + enforcement orchestration + dispatch). Eliminating it is
eliminating the product's execution model, not modularizing it.

**Runtime carrier, eliminable per-deployment:** the bytecode fallback —
already optional (`--native-only`); elimination is a deployment-scoping
decision with the portability cost of §4, not a code-deletion exercise.

**Legitimately Python forever (non-runtime):** the entire build pipeline
(AST transforms, key management, packaging, Cython invocation), CLI,
provisioning tooling, test infrastructure, benchmark/research tooling,
the Cloudflare worker generator (Python-worker target), and the worker's
own server runtime (Pyodide/workerd Python — a Cloudflare deployment
target, not an artifact).

## 7. What this means for the fallback-removal objective (stage-5 design verdict)

The honest design: **the bytecode fallback cannot be removed from the
product without either (a) destroying cross-platform reach for
single-binary distribution, or (b) mandating a per-platform build matrix
for every customer artifact.** Both are legitimate operator choices —
which is why `--native-only` exists as a choice. The correct engineering
deliverable is therefore:

- keep the fallback as the portability mechanism it is;
- make native-only deployment rigorous, tested, and matrix-aware;
- prove no-silent-fallback in native-only mode;
- close the two carrier-parity gaps or document them as permanent;
- record the enforcement-migration rejection with its evidence (this document).

Removing the fallback code path outright is measurable-negatively-valued:
it deletes the portability mechanism while purchasing no security (the
fallback is not the weak link — the operator shard is the linchpin in
every carrier, and the remote split is the only logic protection, per the
ten-lane measurement).


## 8. Investigation thread: the reflection-alias open question (2026-12-02, UNRESOLVED)

Late investigation found that `reflection` is not an independent transform: the CLI alias
map (`obfuscator/core/pipeline.py` line ~113) maps `'reflection': 'dynamic_code'`, and the
options dicts carry BOTH `'dynamic_code': True` and `'reflection': <bool>` keys. The
native-mode exclusion `'reflection': not getattr(args, 'native', False)` therefore has an
unresolved semantic: if the transformer consumes the canonical `dynamic_code` key (still
True in native mode), the `reflection=False` entry is a SILENT NO-OP and nothing was ever
excluded for that family; if some path reads `reflection` directly, the exclusion is real.
The same question applies to `func_transform`, which has no alias entry at all. This is
exactly the class of silently-ignored-option defect the programme charter prohibits —
RESOLUTION REQUIRED: trace which keys `apply_ast_mutation`/`ObfuscationTransformer`
actually consume, and either (a) confirm the exclusions are real, or (b) fix the native-mode
exclusion to target the canonical keys, or (c) remove the vacuous entries and document that
native mode never excluded these families. Recorded here rather than resolved because the
trace was interrupted; the question is small and precisely stated.


### RESOLUTION (same day): both keys are dead — the native-mode "exclusions" never existed

`apply_ast_mutation` (`obfuscator/core/sources.py` line ~864) reads ONLY
`options.get('dynamic_code')` — never `reflection`; and `func_transform` has NO consumer
anywhere in `obfuscator/` (zero `options.get('func_transform')` reads). Consequences:

1. **The native-mode exclusions were silent no-ops**: native artifacts always received the
   same transform set as the bytecode carrier, because the keys the native branch flipped
   are dead. The carrier-parity gap documented in §3 is therefore ILLUSORY — full transform
   parity already exists across carriers. (Positive for parity.)
2. **Dead configuration surface is itself a defect class**: two option keys pretend to gate
   transforms that either don't exist (`func_transform`) or live under a different name
   (`reflection`→`dynamic_code`). An operator reading the code would believe native mode
   drops protections; it does not. Corrective action APPLIED (commit `6ebfca77`): both dead keys removed
   (behavior-preserving — 54/54 transform/pipeline tests pass), and
   `tests/test_ast_options_no_dead_keys.py` now statically enforces that every key in
   hallmark-identified ast-option dict literals has a consumer tree-wide or a verified
   whitelist entry — the exact "silently ignored option" check the programme charter
   requires. The deeper audit established that the canonical-alias keys
   (junk/decoys/minify/call_indirection/const_unfold/dataflow/fragmentation/variant_pool/
   provenance) exist ONLY in the OPT_LEVEL_TO_AST input-normalization map, never in real
   ast-option dicts — the dead-key universe was exactly the two removed keys.
