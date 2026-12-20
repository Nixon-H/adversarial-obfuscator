# Security Features, Objectives, and Wiring

**Status:** current audit, 2026-11-10; control surface rewritten to the live
parsers on 2026-12-08, after the first security-default increment.

The 2026-12-08 posture increment (commits `f96dfa03`, `dd9bf835`) changed what
the flag spellings *mean* as a posture statement: protection passes are
unconditional in every build, the individual `--no-<transform>` opt-outs and
the protection tokens under `--transforms` are deleted, `--lowering` defaults
to `all`, the source emitter defaults to O5, and strict detection enforcement
is unconditional since 2026-12-02. The tables below enumerate the **live**
control surface as of 2026-12-08; where a measurement or finding is a dated
artifact of the pre-increment surface the text says so inline.

This document classifies what the CLI options are
*for*, whether they reach the build, and what evidence exists. It deliberately
separates **IP protection** from **licensing**, **provenance**, **anti-analysis**,
and **runtime integrity**, because those are different objectives and a flag in
one category does not buy the others.

Companion documents:

- [`AUDIT-HISTORY.md`](archive/AUDIT-HISTORY.md) — every flag, its parser, default, and
  primary objective. **Historical**: it records the pre-consolidation
  per-knob spellings, which were retired in favour of the
  `--research`/`--verify`/`--package`/`--transforms`/`--access`/`--licence`
  namespaces; [`CLI.md`](CLI.md) is the live reference.
- [`SEED_ARCHITECTURE.md`](SEED_ARCHITECTURE.md) — seeds vs key material.
- [`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) — measured configuration matrix.
- [`../THREAT_MODEL.md`](../THREAT_MODEL.md) — attacker-by-attacker evidence.

---

## 1. The objectives

| Objective | What it tries to achieve | What it does **not** do |
|---|---|---|
| **Static code obfuscation** | Make source harder to read: names, literals, expression shape, encoding | Stop execution or prove equivalence |
| **Control-flow / data-flow protection** | Make the CFG or data flow harder to reconstruct | Resist a determined dynamic analyst |
| **Anti-debugging / anti-instrumentation** | Detect or disrupt a debugger, tracer, VM, or audit hook | Detect and disrupt a debugger, tracer or audit hook. **Root-level observation is explicitly out of scope** — `LIMITATIONS.md` states no construction here resists a root-privileged analyst (corrected under AI-RE-002) |
| **Counter-REA / deception** | Waste an automated or human analyst's time with decoys and false leads | Provide a measured cost reduction — no study here |
| **Runtime integrity / anti-tamper** | Detect modified code, sections, stdlib, or loader state | Encrypt the code or prevent reading |
| **Cryptographic protection** | Keep payload/strings/sections confidential under a key | Protect against a client that must decrypt; keys are in the client |
| **Payload fragmentation / execution** | Avoid one contiguous plaintext buffer; split loader/sections/VM | Make the plaintext unobservable at run time |
| **Licensing / access gates** | Bind use to a customer, machine, or date | Increase reverse-engineering resistance |
| **Watermarking / provenance** | Mark a build for leak tracing; attribute a copy | Prevent analysis or modification |
| **Packaging / native compilation** | Change the delivered form (native extension, executable, stubs) | A measured obfuscation effect |
| **Verification / formal assurance** | Check that transformations preserve behaviour; produce evidence | Protect the artefact at run time |
| **Research / experimental** | Explore a mechanism; produce measurements | A supported protection claim |

A licensing gate is not obfuscation. A watermark is not obfuscation. A
verification report is not protection. Stated plainly because the CLI surface
invites the opposite reading.

---

## 2. What the audit found

Method: parse both parsers, trace each option's `dest` through the
implementation (regex over `opts.<dest>`, `args.<dest>`, `getattr(...)`,
`options/config.get(...)`), and run representative builds. The full table is
[`AUDIT-HISTORY.md`](archive/AUDIT-HISTORY.md).

| Finding | Evidence |
|---|---|
| **324 unique flags** across the two parsers at the 2026-11-10 audit (270 build, 79 loader, 25 shared names). The consolidation since — the 2026-11-12 namespaces, the LA-237 campaign-flag removal, and the 2026-12-08 posture increment — reduced the live surface to **24 emitter options and 25 loader-build options** (the emitter count includes `--help`; the loader's suppressed help action does not print. The generated tables in [`CLI.md`](CLI.md) are the exact enumeration) | [`AUDIT-HISTORY.md`](archive/AUDIT-HISTORY.md) for the historical count; `python3 scripts/gen_cli_reference.py --check` for the live one |
| Every option except `--version`/`--help` has at least one static consumer | consumer trace; see table |
| **6 flags are metadata-only**: their phase writes a config file that no runtime component reads | `class_dispatch_config.json`, `ssa_mutation_variants.json`, `state_isa_config.json`, `per_exec_recompile_config.json`, `self_healing_config.json`; the Rust modules were archived |
| **2 flags are inert**: `--research temporal-keys` (metadata nothing reads, ~24 s) and `--research crypto-binding` (build-time validation only) | phase logs; CLI notes |
| **Loader-only gates do not exist on `build.py`**: `--access` is a hard refusal there (`SystemExit` with a pointer to the loader CLI), and the retired per-knob spellings (`--trial`, `--hwid`, `--kod`, ...) are unrecognized arguments on both parsers — the live spellings are `--access`/`--licence` sub-options on the loader | parser help and consumer trace |
| **`--watermark` means two different things** | build.py: IR watermark; loader: loader HMAC watermark gate |
| **Loader output is staged next to the payload**, not in `./dist`: `dist-staging/<name>-<time>/` beside the source by default, `<dirname(source)>/dist/` with `--in-place` | `/tmp/hello.py` → `/tmp/dist/hello_protected.py` (verified 2026-11-10, pre-staging); the staging default is in the live parser help |
| **`--opt-level 0` is not a byte-identical copy** | 2,635-byte payload → 6,282 bytes; rename/checksums/string sealing still run |
| **`--skip obfuscate` is the true copy path** | 2,635 → 2,635 bytes, `diff` clean |
| **Strict detection enforcement is unconditional** since 2026-12-02; the retired warn-only fast path and the strictness toggle it shared a dest with no longer exist as spellings | parser: no strictness or fast-path flags remain on either CLI |
| **`--access hwid-lock` without `--access hwid=...` is a hard refusal** | `pipeline.py` exits: `refusing to ship an unlocked artefact` |
| **`--licence token=FILE` overrides `--licence salt=STRING`** | the token's `key_material` becomes the customer salt |
| **`--section-count` has no effect with `--package native-only`** (loader) | section split needs a fallback payload; code skips it |

---

## 3. Protection-relevant flags

This is the short list a protection decision should actually consider.
Everything else is verification, reporting, research, or operational.

### 3.1 Static and semantic obfuscation

`--opt-level 0..5` · `--lowering` (default `all` since 2026-12-08; `none` /
`-family` are the documented cost-tradeoff opt-outs) ·
`--seed` · `--build-id` ·
`--research ssa-mutation` (`ssa-variants=N`) · `--research cfg-mutation`
(`cfg-mutation-variants=N`) · `--research class-dispatch`
(`class-dispatch-count=N`) · `--research struct-random` ·
`--research poly-engine`

Since the 2026-12-08 posture increment the strongest static passes are
**unconditional** rather than flag-selected: the data-layout obfuscation pass
(level 3), the function-intent renaming pass, the speculation-resistant pass,
the advanced-protection feature set, and — at the default O5 ladder — the six
canonical base transforms. The deleted surface, for readers of pre-increment
documentation: the retired `--no-cfg-flatten`, `--no-opaque-predicates`,
`--no-bogus-exceptions`, `--no-mba-subs`, `--no-fragment-strings`, and
`--no-unicode-ids` per-transform opt-outs; the retired `--transforms`
protection tokens (`data`, `data-level`, `function-intent`, `speculation`,
`struct`, `struct-level`, `seed`); the retired `--exclude advanced-protection`
and `--exclude transforms.*` escape families; and the emitter-side
`--transforms` flag itself. None of those spellings parses today.

**Wiring.** The ladder and lowering are live and run. `--research ssa-mutation`,
`--research cfg-mutation`, `--research class-dispatch`, `--research state-isa`,
`--research per-exec-recompile`, `--research self-healing` are metadata-only:
the phase writes a JSON file and no runtime component reads it.
`--research struct-random` produces a `build/` sidecar with no artefact
consumer — it was re-scoped to the research namespace in the increment for
exactly that reason. The function-intent pass and `--research poly-engine` are
experimental.

**Evidence.** Build and run verified on the representative payload. Semantic
lowering parity is tested (`tests/test_lowering_parity_141.py`); shim overhead
is measured at 1.46×–3.84×. **No measurement of reverse-engineering resistance
exists for any of these.**

### 3.2 Anti-analysis, counter-REA, and deception

`--anti-rea-level` (both pipelines) · `--exclude rea` / `--exclude rea.FAMILY`
· `--research adaptive-adversarial`

The exclusion vocabularies differ by pipeline. On `build.py` the families are
`poison`, `honey`, `decoy`, `attention`, `traps`, `storyline`, `llm-resilient`,
`red-team`, `self-critique`, `manipulation`, `prompt`, `false-confidence`,
`multi-agent`, `adversarial` (fourteen). On the loader they are
`rea.compliance`, `rea.cognitive`, `rea.bio` — three coarser layers — plus the
integrity gates of §3.3; bare `--exclude rea` turns every bait layer off on
both. The level vocabularies also differ: `build.py` accepts
`off/stealth/balanced/maximum`, while the loader accepts only
`stealth/balanced/maximum` — there is no `off` on the loader, because
`--exclude rea` is the explicit disable there.

The individual deception knobs (API poison, decoy APIs, honey functions,
reasoning traps, prompt resistance, attention poison, multi-agent deception,
…) have **no per-feature flags** — the retired per-knob spellings were
removed in the CLI consolidation; the layers are default-on and steered only
through the level and the exclusion families above. There is no bare
`--anti-rea` toggle on either CLI: the shields are unconditional, so an enable
switch would be meaningless and a disable switch would be a weakening opt-out.

**Wiring.** The shields are on by default at level `maximum` in **both**
pipelines; `--anti-rea-level` only lowers the intensity. On the emitter
`--anti-rea-level off` disables every counter-REA/deception layer; on the
loader `--exclude rea` is the equivalent.

**Evidence.** Builds and runs. The effect on an analyst is **not measured**. The
BLA paper's numbers do not transfer automatically; no study here reproduces
them.

### 3.3 Runtime integrity and anti-tamper

`--exclude integrity.snapshot` / `--exclude integrity.stdlib-audit` /
`--exclude integrity.audit-hook` (loader opt-outs — the only ones) ·
`--research attestation` ·
`--research challenge-response` ·
`--research rolling-keys` · `--research history-bound-decryption` ·
`--research state-isa` ·
`--verify invariant-engine` · `--access one-shot` (loader) · `--access kod` ·
`--access hostguard` · `--access driver-check` · `--research temporal-keys` ·
`--research crypto-binding` ·
`--section-count` (loader)

There is no strictness or fast-path flag on either CLI: strict detection
enforcement is unconditional since 2026-12-02, and the reduced-noise warn-only
path was removed with it. Section splitting is default-on for sectioned loader
profiles with no opt-out spelling; `--section-count` only tunes the section
count (default 4), and it is skipped under `--package native-only` (the
Campaign G2 `absolute-native-only` profile uses NXS1 without section splitting).

**Wiring.** Frozen-stdlib snapshot, stdlib audit, audit-hook detector and
traceback suppression are on by default in the loader.
`--access kod` arms kill-on-detect. `--access driver-check` is read-only
enumeration. `--research temporal-keys` is inert; `--research crypto-binding`
is build-time only.
Section splitting is on by default in the loader but needs a fallback payload;
it is skipped under `--package native-only`.

**Evidence.** Unit and adversarial tests exist; hosted artifact probes cover
strip/tamper cases. No independent evaluation of bypass resistance.

### 3.3a Memory-exposure boundary (anti-dump): the precise threat model

The anti-dump control (`obfuscator/memguard.py`, loader-emitted, no CLI flag)
protects the payload's runtime plaintext against **an unprivileged
parent-process attacker reading `/proc/<pid>/mem`** -- the exact channel the
PyDeObsBench memory probe uses. It does this in two layers, both measured:

1. A launcher-tracer gate (`obfuscator/launchguard.py::emit_snippet`) reads
   `/proc/self/status` `TracerPid` before memory hardening, the fork guard,
   licence/provenance handling, or key derivation. A nonzero Linux tracer pid
   — or inability to verify one — exits 137. The fork worker repeats the live
   check before returning to plaintext work, and Linux native blobs repeat it
   in a constructor plus `native/enforcement.c::nx_apply_protections` before
   payload initialisation. `strace` and gdb launch through ptrace, so this
   closes the measured zero-interaction launch-tracer path. It is still
   cat-and-mouse rather than a root/kernel boundary: a sufficiently capable
   operator-controlled analyst can patch or intercept userspace checks, and
   libc interposition/`LD_PRELOAD` remains a separate documented residual.
2. `PR_SET_DUMPABLE=0` + `RLIMIT_CORE=0` applied after that tracer gate and
   before any key derivation, blob decode, or dlopen, closing `/proc` memory
   access and core dumps for everything that happens afterwards.
3. The **fork-guard** (added 2026-12-01, pivot shape after measured
   threaded-fork deadlocks): the hardened stage-0 process forks a minimal
   pivot child before any plaintext exists; the pivot -- single-threaded by
   construction the instant fork() returns -- forks the worker, and only the
   worker ever decrypts or materialises payload plaintext. Both descendants
   inherit non-dumpability at birth with no dumpable window at any point in
   their existence, and the worker is forked from a guaranteed
   single-threaded parent, so no foreign-thread lock state reaches the
   payload-bearing process. The pivot does nothing but fork, wait, and
   mirror the worker's exact exit status. The stage-0
   parent only ever holds ciphertext already present in the artefact file
   itself. This closes the fd-open race measured at kernel level: a
   `/proc/<pid>/mem` fd opened before enforcement lands remains readable
   afterwards (the kernel checks ptrace access at open() only), so any purely
   in-process enforcement is structurally racy against a parent attacker.

What is **not** claimed, and why:

- No protection against **privileged attackers** (root, CAP_SYS_PTRACE,
  kernel modules): ptrace access checks do not constrain them at all.
- No protection against a **debugger or ptrace attach by an attacker who
  controls the execution environment**: the artifact cannot prevent being
  run under instrumentation. (Anti-attach friction exists in the native
  enforcement bitmask, but raising the cost is all it does.)
- No guarantee of **plaintext erasure**: CPython gives no erasure guarantee.
  The loader now keeps the effective key in a mutable bytearray and pins it
  with `obfuscator/memlock.py::_nx_mlock`; stream decryption and HWID unlock
  generate plaintext in-place in mutable buffers instead of constructing a
  full immutable keystream copy. Linux native loading decrypts the module
  once into that buffer and native-only artefacts zero the effective key
  before payload initialisation. These are lifetime reductions, not erasure
  proofs: immutable intermediate `bytes` objects created by Python/C extension
  APIs (including PBKDF2/HMAC digests, marshal input conversion, decoder
  temporaries, and frames) may remain until reuse or process exit. Large
  payload `mlock` is fail-soft when `RLIMIT_MEMLOCK` is too small; it is
  reported/accounted through `_NX_MLOCK_STATE`, not silently claimed. Core
  limit inheritance into fork workers is explicitly measured by
  `tests/test_memguard.py::test_fork_child_inherits_verified_zero_core_limit`.
- On Windows there is no `/proc` channel in this form; the in-process
  controls apply best-effort and the fork-guard is absent (no `os.fork`).
- On macOS the Linux-specific pieces degrade by design and the boundary
  differs: there is no `/proc/<pid>/mem` channel at all (the equivalent
  cross-process memory access is `task_for_pid`, which requires the
  taskgated entitlement or root), `prctl` does not exist so the Python
  dumpable-control no-ops there, and the fork-guard's pdeathsig cascade
  silently does not arm -- killing the artefact pid does not cascade to
  descendants on macOS, an availability-semantics limitation only, since
  the confidentiality channel the cascade defends does not exist there.
  The protection macOS artefacts actually get is additive and real:
  `PT_DENY_ATTACH` plus `RLIMIT_CORE 0` inside the native blob's
  `nx_apply_protections` (native/enforcement.c), which blocks debugger
  attachment before payload code runs. Do not claim Linux-equivalent
  anti-dump guarantees for macOS artefacts.
- The stage-0 parent remains momentarily dumpable during interpreter
  startup -- by then it holds only ciphertext and embedded key material that
  the artefact file itself already carries for ungated builds. For gated
  builds (HWID/trial/licence), key derivation happens only in the protected
  child.

Measured validation: fork-child memory opens fail EACCES from birth (5/5
earliest-open races); exit status propagation exact across exit codes and
signal deaths; full memguard suite green on Python 3.10 including the
end-to-end probe.


### 3.3b Fork-guard process architecture -- implementation deep reference

This section documents the exact runtime process architecture emitted into
every hybrid/native-package artefact. Implementation source:
`obfuscator/memguard.py::emit_fork_guard` (the emitted snippet),
`obfuscator/memguard.py::emit_snippet` (the stage-0 enforcement snippet),
`obfuscator/core/pipeline.py::generate_hybrid_loader_script` (emission
wiring), `native/enforcement.c::nx_apply_protections` (in-blob enforcement).

#### Why the architecture exists: the kernel mechanics

Three measured Linux kernel facts force the design:

1. **The `/proc/<pid>/mem` access check happens at `open()` only.** A file
   descriptor opened while the target is still dumpable keeps reading memory
   after `PR_SET_DUMPABLE=0` lands. Measured 2026-12-01: 4/4 preads through a
   pre-opened fd succeeded post-hardening, canary recovered. Self-enforcement
   therefore cannot close the window from inside the process it protects --
   the interpreter must boot before any Python (or any native constructor)
   can execute, and a parent-process attacker opens the fd during that boot,
   in practice at ~0 ms every time.
2. **`execve` resets dumpability.** Measured: `PR_GET_DUMPABLE == 1` after a
   hardened process re-execs itself. Re-exec cannot propagate protection.
3. **`fork()` inherits non-dumpability.** Measured: `PR_GET_DUMPABLE == 0`
   in the child's first instructions; opening its mem fd fails EACCES
   immediately (5/5 earliest-open races). A fork child is born protected,
   with no window at any point in its existence.

The only zero-window mechanism is therefore: never let plaintext exist in
any process that was dumpable at any moment of its life.

#### Process hierarchy

```mermaid
flowchart TD
    U[operator: python artefact.py] --> S0
    subgraph chain["one kill unit on Linux (PR_SET_PDEATHSIG cascade)"]
        S0["stage-0 (the launched process)<br/>hardens itself: PR_SET_DUMPABLE=0, RLIMIT_CORE=0<br/>cancels armed faulthandler timer<br/>forks pivot, then ONLY waits<br/>holds ciphertext only -- never plaintext"]
        S0 -->|fork #1| PV["pivot<br/>non-dumpable by inheritance<br/>single-threaded by construction<br/>arms death-cascade vs stage-0<br/>forks worker, then ONLY waits"]
        PV -->|fork #2| WK["worker<br/>non-dumpable since birth<br/>forked from a single-threaded parent<br/>arms death-cascade vs pivot<br/>verifies PR_GET_DUMPABLE==0 (NIXON_MEM_REPORT)<br/>ONLY process that ever derives keys,<br/>decodes blobs, dlopens, runs payload"]
    end
    WK -.->|exit code / signal| PV
    PV -.->|mirrored exactly| S0
    S0 -.->|mirrored exactly| U
```

#### Stage-by-stage execution sequence

1. **Stage-0 initialisation.** Python boots the artefact script. The emitted
   loader text runs `_NX_MEM_HARDENING = _nx_mem_harden()` FIRST -- before
   any key derivation, blob decode, or dlopen. `_nx_mem_harden` (emitted by
   `emit_snippet`) applies `prctl(PR_SET_DUMPABLE, 0)` and
   `setrlimit(RLIMIT_CORE, {0, 0})` through ctypes, verifies each result,
   and appends the outcome to `$NIXON_MEM_REPORT` when set. Ordering is
   load-bearing and pinned by
   `tests/test_memguard.py::test_fork_guard_is_emitted_after_enforcement`:
   enforcement must precede the fork (or the child inherits nothing) and
   the fork must precede all plaintext work.
2. **ctypes pre-resolution.** `_nx_fork_guard` resolves
   `ctypes.util.find_library("c")` and loads the CDLL handle BEFORE any
   fork. Measured reason: `find_library` spawns `/sbin/ldconfig -p`, and a
   fork child that spawns subprocesses hits inherited-lock deadlock (below).
   The child inherits the open handle; no post-fork loads occur.
3. **Faulthandler disarmament.** `faulthandler.cancel_dump_traceback_later()`
   executes in stage-0 pre-fork. Measured reason: the CI harness arms the
   watchdog before running the artefact in-process; a fork child inherits
   the watchdog's internal lock in locked state (the thread holding it does
   not cross the fork) and deadlocks at interpreter finalisation -- the
   worker prints correct output, then the chain hangs. The lock can only be
   released where the thread is alive. This is not diagnostic tampering:
   post-fork stage-0 only ever waits, so the watchdog had nothing to
   diagnose, and a genuinely hung artefact still fails through the harness's
   outer subprocess timeout. No-op when no timer is armed (every direct
   execution).
4. **Fork #1 -- the pivot.** `os.fork()` failure means the protection cannot
   be established, so the artefact dies `_exit(137)` rather than run the
   payload exposed (fail-closed). In the parent, `_nx_fg_wait_mirror(pid)`
   runs -- see below; it never returns.
5. **Pivot.** Single-threaded the instant `fork()` returns. It arms the
   death cascade (`_nx_fg_arm_death_cascade`: `prctl(PR_SET_PDEATHSIG,
   SIGKILL)` via the inherited CDLL handle, plus a `getppid()` re-check that
   closes the race where stage-0 died between fork and prctl -- exiting 137
   if already reparented) and forks again. Fork failure: `_exit(137)`,
   fail-closed. It does nothing else -- no imports, no ctypes, no
   allocation-heavy work. Its residual exposure to inherited-lock deadlock
   is confined to `fork`/`waitpid`, which the interpreter's atfork handlers
   reinitialise.
6. **Fork #2 -- the worker.** Issued from a guaranteed single-threaded
   parent, so the worker inherits no foreign-thread lock state at all. This
   pivot shape is what eliminates the threaded-fork deadlock class by
   construction rather than by luck.
7. **Worker.** Arms the cascade against the pivot, verifies inheritance
   (`prctl(PR_GET_DUMPABLE)` -- recorded as `fork_guard child_dumpable=0`
   in `$NIXON_MEM_REPORT`), and returns `True` from `_nx_fork_guard`. Only
   now does loader execution continue: key derivation, section/blob decode,
   temp-write, `dlopen`, `nx_apply_protections()` (the blob's own native
   enforcement, redundant on Linux where inheritance already protects, and
   the primary macOS control via `PT_DENY_ATTACH`), `PyInit`, payload
   execution.
8. **Termination.** `_nx_fg_wait_mirror` in each parent waits with
   `waitpid(child, 0)` (retrying on `InterruptedError`, `_exit(1)` on other
   errors). On child exit it `_exit`s with the identical status; on child
   signal death it re-raises the same signal against itself
   (`os.kill(os.getpid(), sig)`) so kill-ladder deaths (137/SIGKILL)
   present identically to the outer world, falling back to
   `_exit(128 + sig)`. Exit codes and signal deaths therefore propagate
   exactly through both layers -- pinned by
   `tests/test_memguard.py::test_fork_guard_preserves_exit_semantics`
   (exit 0/42/137 and SIGKILL mirrored).
9. **Kill-unit semantics (Linux).** Because both descendants arm
   `PR_SET_PDEATHSIG`, killing the artefact pid kills the pivot, whose
   death kills the worker: the artefact remains one kill unit, preserving
   the pre-fork single-process contract that test harnesses and operators
   rely on. Verified by the tamper/kill lanes (24/24).

#### Failure modes at each stage

| stage | failure | behaviour |
|---|---|---|
| memguard prctl | nonzero rc | recorded in report as `failed(errno=N)`; execution continues on platforms where the control does not exist (macOS/Windows parity with pre-fork-guard behaviour) |
| ctypes/libc resolution | exception | `_nx_fg_libc = None`; cascade arms become silent no-ops; the fork chain itself still protects (inheritance does not need libc) |
| fork #1 fails | exception | `_exit(137)` -- no payload without protection |
| fork #2 fails | exception | `_exit(137)` -- same |
| parent dies before child arms cascade | reparenting | `getppid() in (0, 1)` re-check exits 137 immediately |
| waitpid error | non-interrupt exception | `_exit(1)` in the waiting parent |
| build-time emission failure | exception | the BUILD fails (since `dbb3c9fe`); before that commit the artefact silently shipped without the guard -- audited and corrected in Phase 19 |

#### Boundary distinctions the architecture maintains

- **Payload confidentiality** (mandatory): plaintext never exists in a
  memory-readable process. Provided by construction, not by timing.
- **Linux native-blob staging** (mandatory): the plaintext extension is held
  only in a memory-backed `memfd_create` inode and reached through
  `/proc/self/fd/N`; it never has a tempdir directory entry. Linux memfd
  failure refuses native execution instead of silently re-creating the
  measured `_nx_*.so` hardlink exposure. Non-Linux hybrid-loader platforms
  lack this kernel primitive and remain documented tempfile-tier platforms.
- **Enforcement confidentiality** (best-effort, ceilinged): the stage-0
  enforcement text is readable Python because it must execute before any
  blob exists on disk -- the native blob cannot carry the enforcement root
  because decoding the blob is itself one of the operations that must be
  protected. Moving the root into the blob is circular: you cannot dlopen
  protection before you have protection. What the blob does carry is the
  pre-payload enforcement layer (`nx_apply_protections`), which is the
  primary control on macOS.
- **Availability vs confidentiality**: the death cascade is an availability
  property (one kill unit); even total cascade failure cannot expose
  plaintext, because every plaintext-bearing process is non-dumpable
  regardless.
- **Build-time vs runtime enforcement**: build-time fail-closed means a
  broken emission breaks the build, never the artefact's guarantee;
  runtime fail-closed means a broken fork kills the run, never exposes
  the payload.

#### Platform matrix (measured or documented; no universal claims)

| platform | channel defended | mechanism | status |
|---|---|---|---|
| Linux | `/proc/<pid>/mem` pre-opened fd race | fork inheritance + PR_SET_DUMPABLE + pdeathsig cascade | fully implemented, kernel-measured |
| macOS | no `/proc` channel exists; `task_for_pid` requires entitlement/root | fork chain harmless overhead; real protection is `PT_DENY_ATTACH` + RLIMIT_CORE in `nx_apply_protections`; pdeathsig cascade absent (no prctl) -- artefact is not one kill-unit there | partial by platform semantics, documented |
| Windows | no `/proc` channel in this form | no `os.fork` -- in-process enforcement only, same guarantee as pre-Phase-18 | unchanged |

Validation anchors: `tests/test_memguard.py` (emission ordering, birth
non-dumpability, exit semantics, subprocess-driven e2e probe),
`tests/test_fallback_path_integrity.py` and the 21 other wiring suites
(in-process namespace inspection with the guard neutralised for harness
safety only), and the CI matrix (274 green lanes including macOS artefact
build/execution).

### 3.4 Cryptographic protection and key handling

`--sign-key-env` · `--licence salt=STRING` (loader) · `--licence token=FILE` ·
`--licence env-only` · `--licence bootstrap-encrypted` · `--licence chain` ·
section splitting (loader; default-on, no opt-out spelling) ·
`--web3 shards=URL1,URL2` (loader) · encrypted payload/string paths (no user flag)

**Wiring.** The artifact core is sealed with the ChaCha20-Poly1305 (RFC 8439)
construction in `obfuscator/core/artifact_aead.py`: the payload is
LZMA-compressed first, then sealed as `ciphertext ‖ 16-byte Poly1305 tag`
under a random 32-byte key, with the 12-byte nonce stored in the loader beside
the key and the fixed AAD `nixon-artifact-core-v1`. The build side requires
the `cryptography` package — if it is missing the build **fails** rather than
downgrading, and the runtime decryptor embedded in the loader is a small
stdlib-only pure-Python implementation of the same construction that verifies
the tag (constant-time comparison) **before** releasing even compressed
plaintext. There is no fallback path: the earlier AES-CTR/fast-XOR blob
streams and the AES-256-GCM envelope cluster were deleted on 2026-11-29 after
an audit showed zero production consumers. String sealing uses ChaCha20
(`obfuscator/string_crypto.py`; the loader's `--transforms string-key-env=NAME`
can derive the key from an environment variable instead of shipping it);
section seals use HMAC. Keys come from `secrets`/`os.urandom`. The build id
salts the effective key but is public; the customer salt/licence key material
is a capability, not a server secret.


**Key derivation chain and split bootstrap.** The effective payload key is
never the raw embedded key. The derivation is
`obfuscator/key_emit.py::derive_effective_key`: `xor(key, sha256(build_id))`
(mask cycled), plus — for customer-bound builds — a second domain-separated
mask `sha256(b"nx-customer:" + salt)`. Consequence: two builds of the same
payload for two customers do not share a payload key; a transferred artefact
does not decrypt. `apply_operator_key_mask` adds optional operator-held
shards (`NX_SEAL_SHARD`/`NX_TABLE_SHARD`, deliberately never embedded — the
artefact records only the public binding fact; lengths are encoded in the
transcript so concatenated shards cannot collide). Each shard supplied at
build time must be exactly 64 hexadecimal characters (32 random bytes) and pass
a byte-diversity sanity floor; the same validation runs when a bound loader
reads the runtime shard, and malformed or obviously patterned values are
refused with `ValueError`. Both shards are optional independently; with neither
set at build time the derivation is the identity, preserving unbound builds.

The bootstrap key path uses a split random mask at build time
(`obfuscator/split_bootstrap.py`, unconditional): Shamir `n=3, k=2` reusing
the implementation in `scripts/dispersal/payload_dispersal.py`. Because that
implementation works over GF(251) — where key bytes >= 251 do not roundtrip —
the mask is first mapped to its ASCII-hex encoding and the *hex bytes* are
what get split (lossless for any mask). The Shamir fragments reconstruct a
random mask `R`, never payload-key material; the separate XOR-share literals
embed `xor(raw_key, R)`. Neither representation alone yields the raw or
effective key, and the loader combines them inside one derivation path before
the public build-id salt and any customer/operator masks.

At runtime the decoder is fragmented so no single function contains the full
decode path: `_nx_sb_collect()` knows where the shares live, never the math;
`_nx_sb_combine()` knows the Lagrange interpolation, never the locations;
`_nx_sb_raw_combine()` sequences collection, combination, and holder deletion
for the loader's key-combine hook. This control-flow fragmentation and the
non-contiguity of key material are real, but the literal line spacing is only
cosmetic layout noise. All assignments ship in the same artifact, and a single
regex pass can collect all five literals, so there is no meaningful spatial
separation or cryptographic threshold secrecy against a static analyst. True
threshold secrecy would require externalizing at least one share. Honesty note
carried from the implementation: a corrupted share does not always raise (~6%
of single-bit tail flips land back inside the hex alphabet and combine to a
wrong-but-valid mask); the residual wrong key then fails downstream at the
authenticated-decrypt step, which is the real backstop. Fail-closed means
malformed shares always raise and wrong keys never decrypt — not that
corruption always raises at combine time.

**Evidence.** Execution verified (default, sectioned, licence-bound). The
sealed-section tag was changed from an unkeyed digest to HMAC after an audit
finding. No independent cryptographic review is recorded here; do not describe
the scheme as "secure" beyond "the client can decrypt it".

### 3.5 Licensing, hardware binding, and access gates

`--licence token=FILE` · `--licence env-only` · `--licence salt=STRING` ·
`--access trial=SPEC` · `--access expire=YYYY-MM-DD` · `--access hwid=STR` ·
`--access hwid-lock` · `--access lock-hwid=STR` · `--access name-gate` ·
`--access rename-internal` · `--access bind-mac` ·
`--access allow-countries=US,DE` · `--access block-countries=RU` ·
`--access allow-regions=R1` · `--access block-regions=R2` ·
`--access webhook=URL` · `--research remote-unlock` · `--access one-shot` ·
`--access kod` · `--access hostguard` · `--access driver-check`
(all on the packed loader)

**Wiring.** These are loader-only. `build.py` does not accept them at all:
`--access` is a hard refusal there, and the retired per-knob spellings are
unrecognized arguments.
`--access hwid-lock` requires `--access hwid=...` — the loader refuses to
build otherwise.
`--licence token=FILE` subsumes `--licence salt=STRING`. The licence gate is
spelled through the unified `--licence` flag (`token=` / `env-only` /
`bootstrap-encrypted` / `chain`) since 2026-11-12, when the per-knob
`licence-` prefixed spellings were removed; the access gates followed the
same consolidation into `--access` sub-options.
All access gates are opt-in — none runs without its flag.

**Network licence envelope crypto is `nx-ntru-v2`** since 2026-12-08 (commits
`342b3b60`, `420a5001`): a proper sparse-trinary NTRU round trip
(`N = 509`, `q = 2048`, `p = 3`) sealing the HWID request to the Cloudflare
licence worker, implemented in `obfuscator/core/license_ntru.py`. The retired
v1 algebra could not round-trip at all (its even-weight `f` is never
invertible modulo a power-of-two `q`). Operational consequence: legacy v1
envelopes and legacy array-shaped worker keys are rejected explicitly — the
worker answers 403 rather than falling back — so migrating a deployment means
**redeploying the worker and reissuing the artifacts**; there is no
compatibility shim by design. [`CLI.md`](CLI.md) carries the operator-facing
migration notes.

**Enforced as of 2026-11-12 (previously accepted-but-ignored):**
`--access expire=YYYY-MM-DD`
now arms a real deadline gate — the boot sequence compares the wall clock to
the embedded date and follows the sibling-gate pattern (hash-chain divergence
in signal mode, exit in the strict-enforcement posture that has been
unconditional since 2026-12-02); before this the date sat in
`VAR_EXP_DATE` unread. `--access block-countries=...` /
`--access block-regions=...` now arm the
geofence: the loader's `Geofence` class takes the blocked lists and rejects a
matching location, where previously only allow-lists were enforced and the
blocked values were substituted into the template but read by nothing.
Geofence and expiry run-time checks call external IP/location services; a
failed lookup fails closed in the geofence gate.

**Evidence.** The licence gate was verified: an artefact built with
`--licence token=` exits 1 without the token and 0 with it. With
`--licence env-only`, a token file placed beside the artefact is ignored and
only `NIXON_LICENCE` is accepted; the token's `key_material` is not in the
artefact. A forged 64-hex token fails with `Magic Mismatch`: the pack-time and
runtime `k_dec` paths now mix the token mask, rather than only checking that a
token exists. With `--licence bootstrap-encrypted`, the loader string table is
also token-bound; a 502 KB build fails without the token and runs with it.
With `--licence chain`, the loader performs a read-only `eth_call` against the
ERC-721 contract named in the signed token and refuses the token if the signed
owner no longer matches. The build also verifies the Ed25519 token signature
and pins the canonical payload hash, so a forged token with the same
`key_material` but changed metadata fails with
`licence token does not match the pinned token`; the build requires
`NIXON_LICENCE_PUBLIC_KEY`.
This is access control, **not** reverse-engineering resistance: the code is
still readable.

**Measured defect.** `--access trial=1s` and `--access hwid=... hwid-lock`
did **not** reach
the standard packed-loader artefact: both builds still ran past expiry / on the
wrong identity, and the gate symbols were absent
([`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §6.9). Treat trial/HWID as wired
into the hybrid-loader path only until that is fixed.

### 3.6 Watermarking and provenance

`--watermark` · `--verify verify-watermark` ·
`--verify verify-watermark-survivability` ·
`--research dist-watermark` · `--research dist-watermark-shares=N` ·
`--research llm-fingerprint` · `--research fingerprint-model=NAME` ·
`--research uarch-watermark` · provenance poison/replacement (no direct
flags — they ride the default-on counter-REA `poison` family)

**Wiring.** `--watermark` on `build.py` embeds an IR watermark; with
`--skip irgen` it logs a conflict and the string is **not** present in the
artifact (verified: `grep` count 0). On the loader it is an HMAC-tagged runtime
gate. Provenance poisoning is provenance obfuscation, not a watermark.

**Evidence.** Watermark gate tests and hosted strip/tamper probes exist.
Survivability is a research instrument, not a guarantee.

### 3.7 Packaging and native compilation

`--package pytoc` / `--package pyinstaller` / `--package cross=TARGETS` /
`--package rust-exe=PATH` / `--package python-dll=PATH` (`build.py`) ·
`--package native` / `--package native-only` / `--package compile` /
`--package cloud` / `--package layers=N` / `--package zips=N` /
`--package portable` (packed loader — same flag name,
different sub-options) · payload-in-C-header stage (`build.py`; on by
default, off via `--skip generate-payload-h`) · `--research simd-vm`

The loader's `compile` token parses but sets a destination nothing reads —
inert; the cloud compile path is `cloud`/`platform=github`. The `stego` token
was removed with the feature on 2026-12-06 and now exits unknown-option.

**Wiring.** `--package pytoc` and `--package pyinstaller` are best-effort and
never fail the build. `--package native-only` builds locally or on the farm
and disables the fallback and section split. Recursive layers are the dominant
build-time cost and are strictly opt-in: the non-interactive default is 0
layers (the old default of 100 performed a hundred-layer pack on every
scripted build); `--package all` uses 25, which makes a hardened build
practical.

**Evidence.** Builds and runs; no measurement that native packaging resists
analysis better than source obfuscation.

### 3.8 Verification and formal assurance

`--validate` / `--validate fail` · `--verify verify-preservation` ·
`--verify verify-preservation-formal` · `--verify verify-mutations` ·
`--verify verify-jit` ·
`--verify verify-mba` · `--verify prove-vm` · `--verify prove-fragments` ·
`--verify proof-coverage` ·
`--verify proof-soundness` · `--verify verification-bundle` ·
`--verify evidence-ledger` ·
`--verify confidence-interval` · `--verify security-gates` ·
`--verify require-live-features=LIST` ·
`--verify claim-verification` · `--verify self-check` · `--verify independent-review` ·
red-team reports (no direct flag — the `red-team` counter-REA family is
default-on; `--exclude rea.red-team` turns it off)

**Wiring.** Live. These check the build or produce evidence.

**Evidence.** They are not runtime protections. A green proof means the
transform preserved the tested property; it does not mean the artefact is hard
to reverse.

### 3.9 Research-only and experimental

`--research fhe-vm` · `--research oram` · `--research sgx` · `--research tee` ·
`--research gpu-execution` / `--research gpu-hybrid` · `--research hpc` ·
`--research kernel-assist` · `--research cpu-port` ·
`--research uarch-diversity` · `--research code-genome` ·
`--research synthesis` · `--research adversarial-bench` · `--research adversarial-loop` ·
`--research adaptive-classifier-loop` · `--verify classify` ·
`--research io-research`

**Wiring.** Names exist and some phases run, but they have no security
evaluation. Seven are **on by default** because they are non-destructive,
cheap, non-cancelling, and consumed by the evidence chain: `gpu-hybrid`,
`uarch-watermark`, `uarch-diversity`, `fhe-vm`, `io-research`,
`kernel-assist`, and `rop` — the IR/LLVM-dependent four stand down
automatically in stage-skipping builds. Opt out per-feature with
`--research no-<name>`. `--research code-genome` is real but
expensive (1,500 evaluations at defaults; did not finish in 300 s on a
three-line file).

---

## 4. Cross-pipeline audit

A handful of flag names exist on both parsers. Shared name does **not** mean
shared behaviour — and most loader gates have no `build.py` spelling at all.

| Flag | `build.py` | Packed loader | Difference that matters |
|---|---|---|---|
| `--opt-level` | default **5** since 2026-12-08 (was 4) | default **None** = full set (O5-equivalent) | `--opt-level 5` is redundant on the loader; the default already is the maximum on both |
| `--watermark` | IR watermark; needs IR | HMAC-tagged loader watermark gate | Different mechanism, different failure mode |
| `--access ...` | **refused**: hard `SystemExit` with a pointer to the loader CLI | the live gate namespace: `hwid=STR hwid-lock lock-hwid=STR trial=SPEC expire=DATE bind-mac one-shot kod hostguard driver-check name-gate rename-internal allow/block-countries=… allow/block-regions=… webhook=URL net-url=URL vm-threshold=N` | Loader only; the retired per-knob spellings (`--trial`, `--hwid`, `--kod`, ...) are unrecognized arguments on **both** parsers |
| `--licence token=FILE` | **not accepted** (unrecognized) | key bound to token; `salt=STRING` is the per-customer mask | Packed loader only — `build.py` has no payload key |
| `--exclude ...` | `rea` / `rea.FAMILY` (14 families) only — the `advanced-protection` and `transforms.*` escape families were removed 2026-12-08 | `rea` / `rea.compliance` / `rea.cognitive` / `rea.bio`, `integrity.snapshot` / `integrity.stdlib-audit` / `integrity.audit-hook` | Same flag name, different family vocabularies |
| `--package ...` | `pytoc` `pytoc-out=` `pyinstaller` `cross=` `rust-exe=` `python-dll=` `all`/`everything` | `native` `native-only` `compile` `cloud`/`cloud=` `platform=` `layers=N` `zips=N` `portable` `all`/`everything` — the `stego` token was removed with the feature on 2026-12-06, and `compile` parses but has no consumer (inert) | Same flag name, disjoint sub-options |
| `--transforms ...` | **flag deleted** 2026-12-08 (unrecognized) | operational tokens only: `remote` `remote-bundle=` `remote-cloudflare=` `remote-cloudflare-name=` `string-key-env=` — the protection tokens (`data` `function-intent` `speculation` …) were deleted because the passes are unconditional | Same flag name; what remains is key management and split shaping, not protection selection |
| `--lowering` | source lowering, default `all` since 2026-12-08; self-contained inlined shim since the 2026-12-08 native pipeline fix | loader lowering, default `all` | Both; `none` / `-family` are the cost-tradeoff opt-outs |
| `--output` / positional | `-o` is a staging path; final `build/<name>_obfuscated.py` | output beside the source: `dist-staging/<name>-<time>/` by default, `<dirname(source)>/dist/` with `--in-place` | Different conventions |
| `--payload` | payload flag | `build` subcommand takes a positional `source` | Parser-level name collision |

Features that are unconditional everywhere therefore have **no rows** because
they have no spellings: the Shamir split bootstrap, section splitting
(`--section-count` only tunes the count), strict detection enforcement, the
data-layout/function-intent/speculation protection passes, the
advanced-protection set, and the counter-REA shields. The pre-increment
opt-out spellings for the ladder transforms (the six retired `--no-*` flags)
do not parse on either CLI.

The full per-flag table is [`AUDIT-HISTORY.md`](archive/AUDIT-HISTORY.md) (a historical,
pre-consolidation audit — its spellings are the retired ones).

---

## 5. Evidence classification

`scripts/classify_features.py` reports **122 `LIVE (unverified)`** and **7
`DEAD CODE`** features (the seven archived Rust modules). "LIVE (unverified)"
means the call graph reaches the code; it is **not** artefact evidence and
**not** a security result.

| Feature group | Implemented | Reachable in build | Tested | Experimentally evaluated | Independently verified | Status |
|---|---|---|---|---|---|---|
| AST ladder | Yes | Yes | Yes | Build + run only | No | **Implemented** |
| Semantic lowering | Yes | Yes (`--lowering`) | Parity tests | Performance 1.46×–3.84× | No | **Implemented; performance measured, resistance not** |
| Counter-REA / deception | Yes | Both pipelines | Build/run | No analyst study | No | **Implemented hypothesis** |
| Runtime gates | Yes | Loader | Unit + adversarial | Artifact probes | No | **Implemented; bypass resistance unverified** |
| Payload/string encryption | Yes | Both | Tests | Build/run | No crypto review | **Implemented; client-side by construction** |
| Section splitting | Yes | Loader | Tests | Build/run | No | **Implemented** |
| Licensing / HWID / trial | Yes | Loader | Tests | Token gate verified | No | **Implemented; access control only** |
| Watermark | Yes | Both | Tests | Strip/tamper probes | No | **Implemented; survivability research** |
| Packaging / native | Yes | Best-effort | Tests | Build/run | No | **Implemented, best-effort** |
| Metadata-only mutation flags | Phase writes JSON | **No runtime consumer** | Build only | No | No | **Inert / metadata-only** |
| `--research temporal-keys`, `--research crypto-binding` | Yes | Build | Build only | No runtime effect | No | **Inert / build-time only** |
| Seeds / reproducibility | Yes | Build | Unit | Measured | No | **Source emitter deterministic with `--seed`; loader partial** |
| Verification / proofs | Yes | Build | Yes | N/A | No | **Assurance, not protection** |

The 7 dead-code features: variant pool, CFG mutation, class dispatch, SSA
mutation, state ISA, per-exec recompile, self-healing. The variant pool is a
advanced-protection config feature, not a CLI flag; the other six are the flags listed
above. Their stages still run and write metadata; their runtime modules were
archived and no consumer reads the metadata. Treat the flags as build-time
diagnostics, not protections.

---

## 6. What does not increase reverse-engineering resistance

- **Licensing, trial, HWID, expiry.** These decide whether the program may run;
  they do not make the code harder to read. A cracker reads the same code and
  patches the gate.
- **Watermarking and provenance.** These attribute a copy. They do not impede
  analysis.
- **Verification, proofs, coverage, evidence ledgers.** These assure the builder
  that a transformation preserved behaviour. They do not execute on the target.
- **Report-only flags** (`--verify metrics`, `--verify survivability`,
  `--verify protection-roi`, `--verify claim-verification`). They produce evidence, not
  protection.
- **Inert and metadata-only flags.** They produce files nothing reads.
- **Packaging alone**, without a measured attacker study. A native form is a
  different artefact class, not a demonstrated resistance gain.
- **Enabling every flag.** It increases build time, size, and failure surface;
  the measured maximum-flag build did not complete in 600 s.

---

## 7. Evidence gaps

1. **Attack measurement is bounded, not a study.** A deterministic-probe +
   single-LLM probe exists in [`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §7;
   no frontier-analyst study exists.
2. **No independent cryptographic review.** [`CRYPTO_REVIEW.md`](CRYPTO_REVIEW.md)
   is first-party.
3. **No measurement of counter-REA/deception effect** beyond the bounded probe.
4. **Trial/HWID gates did not reach the standard packed-loader artefact.**
   Measured in [`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §6.9:
   `--access trial=1s`
   and `--access hwid=... hwid-lock` builds still ran past expiry / on the wrong
   identity, and the gate symbols were absent from the artefact.
5. **Size is not a proxy for protection**: repeated builds of the same config
   varied from 1.46 MB to 8.25 MB.
6. **The seven dead-code features still have `--research` names**; a reader can
   mistake their metadata for runtime protection.
