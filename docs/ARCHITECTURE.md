# Architecture and Implementation

**Status:** branch-specific architecture snapshot for `remediation-pin-anchor`
(audit starting commit `37a066a0`), **not** a description of `master`. Where
this document and the code disagree, the code wins; where it and a dated
design record disagree, this document wins.

**Profile scope (2026-12-21).** Statements below describe the full product
unless marked otherwise. Campaign G2 evaluates the narrower
`absolute-native-only` profile: native compilation, VM dispatch,
licence/shard/release-pin key binding, runtime gates and memory hardening are
active; bytecode fallback, section splitting/moving decryption, Unicode
identifiers and counter-REA bait on the native blob are inactive; the native
payload uses the custom NXS1 stream envelope (unauthenticated, no tag/MAC,
malleable; not AEAD), while the artifact-core ChaCha20-Poly1305 AEAD path and
section-splitting modules apply to other profiles. See the G2 profile activation
table in `paper/main.tex` and `docs/CRYPTO_REVIEW.md` §2.11.

**Built-in cryptographic profile for new native builds (2026-12-21).**
`nx-crypto-v2` is selected automatically by the existing `--package native`
and `--package native-only` flags (no new CLI flag): RFC 5869 HKDF-SHA256 key
derivation, fresh 96-bit random nonces, ChaCha20-Poly1305 NXAE2 envelopes
with full header/context AAD, tag-before-decrypt verification, and stricter
key wipe points. Native-only builds have no fallback; native package keeps
its existing section/fallback layer keyed from the v2 root PRK, with no
legacy NXS1 decoder. Historical G2 artifacts remain their original
`nx-g2-nxs1-v1` NXS1 format. `nx-crypto-v2` is locally tested and documented
in `docs/CRYPTO_ARCHITECTURE_V2.md`; it has **not** been independently reviewed
or used in Campaign G2 measurements.

Related: [`EMITTER_PIPELINE.md`](EMITTER_PIPELINE.md) (pass order inside the
packed emitter), [`contracts.md`](contracts.md) (overlapping subsystems),
[`../irgen/SPEC.md`](../irgen/SPEC.md) (IR), [`ROADMAP.md`](ROADMAP.md)
(historical phase design).

---

## 1. Design goals

The system is a **source-to-artefact protection pipeline** with four goals,
in priority order:

1. **The artefact must run.** A build that produces an un-runnable artefact is
   a defect, not a trade-off. The `e2e` gate exists because this failed
   repeatedly.
2. **Each layer must be independently switchable.** A user can take the AST
   ladder alone, or add lowering, packaging, loader gates, and licensing. A
   layer that cannot be isolated cannot be evaluated.
3. **The emitted artefact must carry its own checks.** Integrity, licensing,
   and anti-tamper decisions are made in the artefact where a stage supports
   it — with the explicit caveat that client-side decisions are attacker-editable.
4. **Claims must be measurable.** Every security claim should have a test, a
   gate, or a documented reason it cannot have one.

The fourth goal is why the repository contains a research programme and a
`THREAT_MODEL.md` with an evidence taxonomy. It is also why several features
are labelled inert or experimental rather than removed.

---

## 2. Two artefact producers

There are two entry points, and they are not variants of one thing.

| | Source emitter | Packed loader emitter |
|---|---|---|
| Command | `python3 scripts/build.py --payload P` | `python3 -m obfuscator.core.pipeline build P` |
| Output | `build/<name>_obfuscated.py` | `<dirname(source)>/dist-staging/<name>-<epoch>/<name>_protected.py` (+ `_dbg`) by default (`dist/` with `--in-place`), `nixon_core.so` |
| Payload form | transformed Python source | loader + encrypted payload blob |
| Payload key | none | per-build blob key |
| Applies | AST ladder, lowering, IR/LLVM/encrypt, packaging, native backends | shared AST/lowering subset + counter-REA shields, loader gates, licensing, attestation; section splitting and artifact-core AEAD only for profiles that enable them (inactive in G2 `absolute-native-only`; NXS1 stream envelope is unauthenticated, not AEAD) |
| Licensing flags | refused (no key to bind) | accepted |

The distinction is load-bearing. The source emitter has no encrypted payload,
so it cannot bind a licence token to a key. The packed emitter has a loader, so
it can apply trial, HWID, watermark, section splitting, and the kill ladder.

Both are documented from their live parsers in [`CLI.md`](CLI.md):
30 options for `build.py`, 38 for the loader CLI, plus the
`--verify`/`--research` namespaces (there is no `--skip`/`--exclude` surface — removed 2026-12-09 with the rest of the weakening controls).

---


## 3.0 Build pipeline overview

The two producers share nothing but the payload source. Verified stage
order for each (source emitter stages from `scripts/build.py`, packed
emitter from `obfuscator/core/pipeline.py::build_project` +
`generate_hybrid_loader_script`):

```mermaid
flowchart LR
    subgraph SE["source emitter: scripts/build.py"]
        direction TB
        P1[payload.py] --> C1[conflict check] --> A1[AST ladder O0-O5]
        A1 --> D1[dataflow/MBA/provenance] --> IR[Nixon IR / LLVM / encrypt]
        IR --> OUT1["build/&lt;name&gt;_obfuscated.py<br/>transformed source, no loader, no key"]
    end
    subgraph PE["packed emitter: obfuscator.core.pipeline"]
        direction TB
        P2[payload.py] --> TR[transforms + counter-REA shields]
        TR --> PK[package: native Cython blob<br/>and/or bytecode fallback]
        PK --> GEN["generate_hybrid_loader_script:<br/>enforcement + fork-guard prefix,<br/>gates, licensing, split bootstrap,<br/>section pack, template fill,<br/>rename, string-table, signing"]
        GEN --> OUT2["dist/&lt;name&gt;_protected.py<br/>loader + sealed payload, per-build key"]
    end
```

The distinction matters operationally: only the packed emitter produces an
artefact with a loader, so licensing, trial, HWID, watermark, the
memory-protection chain, and the kill ladder exist only on that path (§2);
section splitting and artifact-core AEAD are profile-dependent (inactive in
G2 `absolute-native-only`, which uses unauthenticated NXS1). The source emitter
is the right tool when the consumer needs inspectable transformed source rather
than a sealed artefact.

**Profile-specific exclusions (packed native-only).** The shared native AST
configuration is `native_ast_options()` in `obfuscator/core/pipeline.py`
(fragment strings, renaming, flattening, opaque predicates, bogus exceptions,
MBA, dead/junk code, checksums, call obfuscation, exception flow, residue
random, VM dispatch, semantic lowering). For the `absolute-native-only`
profile it explicitly sets `unicode_ids=False`, omits counter-REA bait keys on
the native path (bait remains in bytecode paths), disables the bytecode
fallback, and `_wants_sections` excludes `native_only` so section splitting
and moving decryption are inactive. The native blob is wrapped with the NXS1
effective-key stream envelope (custom SHA-256 counter-mode XOR; no authentication tag/MAC, malleable, not AEAD); the artifact-core ChaCha20-Poly1305 AEAD path
is used by other/non-hybrid packaging paths, not the measured native-only
profile. See the Campaign G2 profile activation table in `paper/main.tex`.

## 3. Source emitter: core path

`scripts/build.py` is a long orchestration file. The stages that matter on the
documented path, in order:

```
payload.py
  │
  ├─ stage_check_conflicts         reject unsound flag combinations
  ├─ stage_obfuscate               AST ladder (O0–O5), 17 canonical flags
  ├─ stage_classify (optional)     route functions: standard / crown-jewel / JIT
  ├─ stage_provenance_removal      strip names, metadata, docstrings
  ├─ stage_dataflow_obfuscation    affine encoding, value splitting, MBA
  ├─ stage_generate_config         config/default.json → build context
  ├─ stage_generate_payload_h      embed payload for native stages
  ├─ stage_ir_compile              Python AST → Nixon IR (SSA-like)
  ├─ stage_variant_pool            clone crown-jewel functions
  ├─ stage_watermark_embedding     IR-level watermark (BCH)
  ├─ stage_llvm_codegen            Nixon IR → LLVM IR → object; OLLVM passes
  ├─ stage_rop_compile             ROP-oriented compilation (opt-in)
  ├─ stage_encrypt_binary          AEAD (ChaCha20-Poly1305) encryption + ELF patch
  ├─ stage_vm_compile              VM bytecode for crown-jewel functions
  ├─ stage_jit_generate            encrypted JIT templates
  ├─ stage_compile_relay           Rust relay (native launcher)
  ├─ stage_cross_compile           optional cross targets
  ├─ stage_runtime_manifest        build manifest
  └─ stage_package                 copy into build/, write reports
```

The exact ordering and the optional stages around it are visible in
`scripts/build.py`; the list above is the load-bearing path, not every branch.
Every stage runs in every build: stage skipping was removed with the rest
of the weakening surface on 2026-12-09, because a build that emits less than
the maximum artefact is itself a weakening surface.

### 3.1 AST transforms — fixed at maximum

`obfuscator/opt_levels.py::resolve` returns the level-5 transform set
unconditionally. There is no level ladder any more: the 2026-12-09 excision
removed `--opt-level` and every other posture selector, because anything that
reduces security must not exist as an option at all. Weakening values fail
closed rather than silently shipping a lesser artefact.

The full canonical set therefore applies in every build: the six base flags
(`cfg_flatten`, `opaque_predicates`, `bogus_exceptions`, `mba_subs`,
`fragment_strings`, `unicode_ids`) plus all eleven extras, on top of the
always-on passes (symbol rename, integrity checksums, string sealing,
adversarial injection). The individual `--no-<transform>` opt-out spellings
were removed in the 2026-12-08 security-default increment; the ladder itself
followed on 2026-12-09.


### 3.2 Semantic lowering

Semantic lowering rewrites covered call sites to `_nxk_*` kernel calls across
20 families and a verified 140 operations — every family unconditional since
the 2026-12-09 excision removed the `--lowering` selector along with the rest
of the weakening surface. The registry is in
`obfuscator/lowering.py`; the pure-Python reference kernel is
`obfuscator/lowering_shim.py`; the native kernel is emitted on the
`--package pytoc` path (`obfuscator/kernel_gen.py`). The source-emitter path emits a
shim import unless the native-kernel swap or the self-contained packed-path
variant applies; `obfuscator/lowering.py::lower_source_self_contained` inlines
the shim for artifacts that must not depend on a top-level shim module.

Measured overhead of the Python shim is **1.46×–3.84×** per family
(`obfuscator/lowering_DESIGN.md`; reproduce with
`python3 scripts/benchmark/lowering_perf.py`). Vendor-native claims of
0.19×–1.56× describe a native kernel and are **not reproduced** here.

### 3.3 IR and LLVM

`irgen/` implements a typed, SSA-like IR (`irgen/SPEC.md`) with a Python→IR
compiler, optimizer, and passes. `llvmgen/` lowers IR to LLVM IR and applies
OLLVM-style passes (bogus control flow, control-flow flattening, instruction
substitution). The IR is also the substrate for watermarking, variant pools,
fragmentation, and the VM compiler.

### 3.4 Encryption and runtime

`encrypt/` implements AEAD (ChaCha20-Poly1305) encryption of `.text`/`.rodata`
with an ELF patcher and an authenticate-before-decrypt stub; key material is
published as a mode-0600 sidecar and wiped before payload entry. `runtime/` is a Rust runtime (decryption, integrity, memory
scrubbing); `relay/` is a Rust launcher. The current judgement on the Rust
runtime is in [`RUNTIME_DECISION.md`](RUNTIME_DECISION.md): it is **not
load-bearing** for the source emitter.

---

## 4. Packed emitter: pass order

The packed emitter is where the loader gates live. Inside `build_project`, the
order is (from [`EMITTER_PIPELINE.md`](EMITTER_PIPELINE.md)):

1. **Launcher-tracer detection, memory-hardening enforcement, then the
   fork-guard** — `obfuscator/launchguard.py::emit_snippet` reads
   `/proc/self/status` `TracerPid` as the first executable loader gate and
   fails closed on a nonzero or unverifiable Linux result. Only then does the
   Python-form enforcement (`obfuscator/memguard.py::_nx_mem_harden`:
   dumpable bit cleared, core limit zeroed) run, immediately followed by the
   fork-guard (`obfuscator/memguard.py::emit_fork_guard`), all **before** any
   key derivation, blob decode, or `dlopen`. The fork-guard worker re-reads
   the live tracer state before returning to the key path, closing the small
   attach race after stage-0. The ordering is structural, not cosmetic:
   `PR_SET_DUMPABLE` cannot sever a tracer that was already present at launch,
   the parent's `prctl` must land before the fork so the child inherits
   non-dumpability, and the fork must precede every sensitive operation so
   plaintext only ever exists in the born-protected worker.
   The runtime process architecture this creates — stage-0 (ciphertext
   only) → pivot → worker (the only plaintext-bearing process) — is
   documented in implementation detail in
   [`SECURITY_FEATURES.md`](SECURITY_FEATURES.md) §3.3b, including the
   kernel measurements that force it (a `/proc/<pid>/mem` fd opened during
   interpreter startup keeps reading after `PR_SET_DUMPABLE` lands; the
   access check is at `open()` only). Emission failure fails the build
   (fail-closed since Phase 19). `native/enforcement.c`
   `nx_apply_protections()` re-applies the dump protections inside the
   worker after `dlopen` as a redundant second application — and is the
   primary control on macOS (`PT_DENY_ATTACH`). Pinned by
   `tests/test_memguard.py::test_memguard_enforcement_precedes_blob_operations`
   and `test_fork_guard_is_emitted_after_enforcement`.
2. **Template fill** — `LOADER_HEAD + LOADER_BODY` with every placeholder
   resolved. A missing placeholder raises `KeyError`.
3. **Core-integrity insertion** — SHA-256 of `nixon_core.so` baked into a
   self-check that runs before the core loads.
4. **Anti-debug insertion** — must happen before the rename.
5. **Symbol rename** — fixed runtime vocabulary rewritten to per-build names;
   partial rename raises `NameError` at run time.
6. **String-table pass** — every string literal becomes an encrypted-table
   lookup. Line-oriented; cannot see structure across lines.
7. **Table build** — encrypted string table and key from `STRING_TABLE_KEYS`.
8. **Signing and packing** — self-check anchors filled, script HMAC-signed,
   payload sealed into sections.

The insertion rules are the part that cost rounds:

- Code calling a renamed symbol must be inserted **before** the rename, or it
  names something that no longer exists. Inside a `try/except`, it fails
  silently and the feature looks present.
- Do not write implicit string concatenation across lines; the string pass
  rewrites each literal separately and produces a `SyntaxError`.
- Any value used to encrypt the payload at pack time must be reproducible at
  run time from something the artefact carries.

These are documented because four attempts to change the loader failed for the
same reason: the change was written into a place whose invariants had not been
established.

---


## 5.0 Runtime execution lifecycle of a packed artefact

What actually happens when an operator runs `python3 artefact.py`,
verified against a generated artefact (`--package native`, 3416 lines):
positions below are real emission line numbers from one build; they drift
per build, the order does not.

```mermaid
sequenceDiagram
    participant S0 as stage-0 process
    participant WK as worker process
    participant NB as native blob (.so)
    participant PL as payload

    S0->>S0: 1. memguard: PR_SET_DUMPABLE=0, RLIMIT_CORE=0 (line ~47)
    S0->>S0: 2. fork-guard: cancel watchdog timer, resolve ctypes, fork pivot
    Note over S0: stage-0 now ONLY waits; never sees plaintext
    WK->>WK: 3. (born non-dumpable by inheritance) fork-guard returns True (~151)
    WK->>WK: 4. key reconstruction: shares combine, customer mask, effective key (~894)
    WK->>WK: 5. blob decode: section/artifact-core profiles: zip sections, AEAD verify; G2 native-only: NXS1 stream open (no tag)
    WK->>WK: 6. Linux native blob written to memfd_create inode (no directory entry)
    WK->>NB: 7. dlopen + nx_apply_protections() (~1489) before PyInit
    NB-->>WK: protections bitmask (redundant on Linux, primary on macOS)
    WK->>WK: 8. gates evaluate: vm_check, hostguard, driver blocklist, licence/HWID
    WK->>NB: 9. PyInit + module import machinery (~1333 spec machinery)
    WK->>PL: 10. payload code executes
    WK-->>S0: exit status mirrored exactly (code or signal) through pivot
```

Key facts a reader must not miss:

- **Steps 1–2 are the only things that ever happen in the stage-0 process.**
  Everything from key reconstruction onward executes exclusively in the
  worker, which was born non-dumpable. Stage-0 holds only the ciphertext
  the artefact file itself contains. (Deep reference:
  [`SECURITY_FEATURES.md`](SECURITY_FEATURES.md) §3.3b.)
- **Step 6 is memfd-only on Linux**: the plaintext extension is written to a
  memory-backed `memfd_create` inode and dlopened through `/proc/self/fd/N`.
  It never receives a directory entry, so the measured same-uid `_nx_*.so`
  hardlink attack has no filesystem object to capture. If Linux cannot create
  the memfd, native loading fails closed rather than falling back to a
  plaintext tempfile. Non-Linux hybrid-loader platforms do not have this
  kernel primitive and remain on their existing platform-specific tempfile
  tier; that is a documented platform limit, not a silent Linux fallback.
- **Step 7 precedes step 9 by construction**: the loader dlopens the blob,
  calls `nx_apply_protections()` and only then allows module
  initialisation to run payload code — fail-closed if the export is
  missing (`native/enforcement.c`; a blob without it is not one of ours).
- **Gates are client-side evaluations** — an attacker with control of the
  process can patch them. Their security value is raising cost, not
  absolute prevention; see §5.2 and `THREAT_MODEL.md`.
- **Termination**: the payload's exit code or signal death propagates
  through worker → pivot → stage-0 unchanged (pin:
  `tests/test_memguard.py::test_fork_guard_preserves_exit_semantics`).
  On Linux the PR_SET_PDEATHSIG cascade keeps the artefact one kill unit.
- **Failure handling**: any gate failure or tamper detection routes into
  the kill ladder — silent `_exit(137)` with no output, so an attacker
  cannot distinguish which check fired from the artefact's behaviour.

## 5. Runtime gates

The packed artefact carries a loader with several independent gates. They are
listed with their defaults and off-switches in
[`TRANSFORMS.md`](TRANSFORMS.md) §6 and analysed attacker-by-attacker in
[`../THREAT_MODEL.md`](../THREAT_MODEL.md).

The important architectural point is **where the decision is made**. A gate
that runs in the client is editable by the client's owner. The tool's honest
position is that these gates raise effort and catch opportunistic tampering;
they do not create a trust boundary. The only architectural answer that holds
against a capable adversary is to move the secret and the trust decision to a
server — which is why [`LICENSING.md`](LICENSING.md) describes the token as
"the client half" of that design, not a replacement for it.

Kill primitives (`_nx_kill`) exit the process and are silent unless
`NIXON_LADDER_DEBUG=1`. They are deliberately uncatchable (`os._exit`), which
is why the failure-mode audit records that a false positive can destroy an
operator's build.

---

### 5.1 The licence gate: token-as-key, not token-as-permission

`--licence` is one namespace (`token=FILE salt=STRING env-only
bootstrap-encrypted chain`). The architectural fact that matters: with
`token=`, the token's key material **is the seal mask** — it is not in the
artefact, so a missing token means the payload cannot decrypt at all. This is
a stronger design than a permission check: there is no gate to patch out
because the plaintext is simply unavailable without the token. `salt=`
separates customer builds but ships in the artefact (not a secret);
`bootstrap-encrypted` extends the same binding to the loader string table;
`env-only` reads the token only from `NIXON_LICENCE`; `chain` verifies the
signed ERC-721 owner on-chain (web3 provider pinned in the pipeline).

### 5.2 Access gates: one namespace, client-side by construction

`--access` consolidates the per-customer runtime gates:
`hwid=STR`/`hwid-lock`/`lock-hwid=STR` (hardware binding), `trial=7d`,
`expire=YYYY-MM-DD` (time gates), `bind-mac`, `one-shot`, `kod`
(kill-on-detect), `hostguard` and `driver-check` (hostile-host gates —
driver-check is read-only BYOVD enumeration, never loads anything),
`name-gate`, `rename-internal`, geofence (`allow-countries`/`block-countries`/
`allow-regions`/`block-regions`), alerting (`webhook=URL`, `net-url=URL`) and
`vm-threshold=50`. The per-knob dash spellings were removed 2026-11-12.

### 5.3 Split execution: `@remote` and the dual-TOTP Cloudflare worker

The strongest answer to the client-side-trust problem in §5 is implemented:
`--transforms remote` removes every module-level `@remote` function from the
client artefact entirely — the client carries a stub, the implementation lives
operator-side. `--transforms remote-cloudflare=DIR` writes a deployable
Cloudflare Python Worker project (`obfuscator/cloudflare_remote.py`) that
serves those functions to customers under **two independent authenticator
TOTP codes** with an HMAC envelope, per-customer credentials derived from a
worker-only master secret, verified-code-pair replay limitation, and
TOTP-failure throttling. This moves the secret and the trust decision
server-side for the functions that matter — the only architecturally sound
answer the threat model accepts. The Rust relay (`relay/`) can serve the same
implementations over loopback HTTP (`--serve-remote`); the shared secret is
read from `NIXON_REMOTE_SECRET` and never accepted on the command line.

### 5.4 Packaging modes

`--package` controls artefact form: `native`/`native-only` (Cython compile to
a per-OS blob, with or without the bytecode fallback), `layers=N` recursive
packaging, `zips=N` ZIP wrappers, `stego` (payload hidden inside an image),
`portable` (no native core), and `cloud`/`platform=github` — the build farm
that matrix-builds Cython blobs for win/linux/mac, the only implemented farm.
`--skip-cloud` forces local builds. `all` means every *local* packaging
option (`layers=25 zips=3 stego`); the cloud compile is never part of `all`
because it needs farm credentials and conflicts with `stego`.

## 6. Verification subsystems

The repository has more verification machinery than a normal tool, because the
research programme depends on it.

| Subsystem | What it checks | Where |
|---|---|---|
| Test suite | Contracts and behaviour | `tests/` (1,182 test files at the 2026-12-08 count) |
| End-to-end | Every build produces an artefact that **runs** | `make e2e` |
| Artefact gate | Compile, import, run over a corpus, seeds, variants | `scripts/transfer/artefact_gate.py` |
| Reproduction | The paper's ten tables | `scripts/transfer/reproduce.py` |
| Doc guards | Counts and claims in research docs | `tests/test_research_*` |
| CLI guards | Generated reference matches parsers | `tests/test_readme_matches_cli.py` |
| Security invariants | No exec over input, no driver loading, fail-closed integrity | `tests/test_security_invariants.py` |
| Threat coverage | Every threat row has an evidence status | `THREAT_MODEL.md`, `scripts/stages/stage_threat_coverage.py` |

`make lint` runs `ruff` plus `scripts/lint/check_undefined_globals.py`. The
latter resolves every global read in the live tree at runtime; it caught
`NameError`s that static analysis could not.


### 6.1 The stage plane (81 Python files, 80 functional stage modules)

`scripts/stages/` currently contains **81 Python files**: 80 functional stage
modules plus the package initializer. They are not one flat list of product protections. Architecturally they fall into six planes:

| Plane | Examples | Architectural role |
|---|---|---|
| Core source/native pipeline | `scripts/stages/stage01_obfuscate.py::stage_obfuscate`, `scripts/stages/stage02_config.py::stage_generate_config`, `scripts/stages/stage03_compile.py::stage_ir_compile`, `scripts/stages/stage04_encrypt.py::stage_encrypt_binary`, `scripts/stages/stage05_payload_h.py::stage_generate_payload_h`, `scripts/stages/stage06_package.py::stage_package` | build the artifact through source transformation, IR/native compilation, encryption, payload header, and packaging |
| Advanced/research protection mechanisms | `scripts/stages/stage07_advanced_protection.py::stage_variant_pool`, `scripts/stages/stage08_rop.py::stage_rop_compile`, `scripts/stages/stage11_cfg_mutation.py::stage_cfg_mutation`, `scripts/stages/stage13_ssa_mutation.py::stage_ssa_mutation`, `scripts/stages/stage16_code_genome.py::stage_code_genome`, `scripts/stages/stage17_struct_random.py::stage_struct_randomization` | implement or prototype structural diversity and experimental protection mechanisms |
| Distribution/fragmentation research | `scripts/stages/stage30_micro_fragment.py::stage_micro_fragment`, `scripts/stages/stage32_temporal_keys.py::stage_temporal_keys`, `scripts/stages/stage33_payload_dispersal.py::stage_payload_dispersal`, `scripts/stages/stage_rolling_keys.py::stage_rolling_keys` | explore fragmented, time-bound, or dispersed deployment shapes |
| Platform and execution research | `scripts/stages/stage_fhe_vm.py::stage_fhe_vm`, `scripts/stages/stage_io_research.py::stage_io_research`, `scripts/stages/stage_kernel_assist.py::stage_kernel_assist`, `scripts/stages/stage_zk_state.py::stage_zk_state`, `scripts/stages/stage25_tee.py::stage_tee`, `scripts/stages/stage26_sgx.py::stage_sgx` | measure or prototype execution-model mechanisms; these are not default product guarantees |
| Adversarial and behavioral evidence | `scripts/stages/stage_adversarial_bench.py::stage_adversarial_bench`, `scripts/stages/stage_redteam.py::stage_redteam`, `scripts/stages/stage_attack_replay.py::stage_attack_replay`, `scripts/stages/stage_attack_corpus.py::stage_attack_corpus`, `scripts/stages/stage_leakage.py::stage_leakage`, `scripts/stages/stage_exposure.py::stage_exposure` | execute attacks, replay campaigns, measure leakage/exposure, and preserve adversarial evidence |
| Verification and governance | `scripts/stages/stage_self_check.py::stage_self_check`, `scripts/stages/stage_independent_review.py::stage_independent_review`, `scripts/stages/stage_claim_verifier.py::stage_claim_verification`, `scripts/stages/stage_runtime_truth.py::stage_runtime_truth`, `scripts/stages/stage_retirement.py::stage_retirement`, `scripts/stages/stage_false_confidence.py::stage_false_confidence`, `scripts/stages/stage_reachability.py::stage_reachability`, `scripts/stages/stage_evidence.py::stage_evidence` | validate wiring, claims, evidence shape, execution truth, and feature posture |

The structural naming convention is deliberate: modules are
`stageNN_<what-it-does>.py` or descriptive `stage_<what-it-does>.py`, and the
entry functions are `stage_*`. Vague umbrella names such as phase-numbered
modules are banned by the naming-convention tests. A stage module's existence
does not mean it is wired into a default build; wiring is decided by
`scripts/build.py::main`, the skip logic, and the two report namespaces.

### 6.2 Namespace orchestration

`scripts/build.py::main` constructs the parser exposing two consolidated namespaces:

- `--verify` names are registered in `scripts/build.py::_VERIFY_CATALOG` (64
  lanes) and produce measurement, validation, reports, or release evidence;
- `--research` names are registered in `scripts/build.py::_RESEARCH_CATALOG`
  (57 lanes) and activate experimental mechanisms or research measurements.

Both are interpreted by `scripts/build.py::_run_report_namespace` and merged
into the main configuration by `scripts/build.py::_apply_build_namespaces`.
The namespace implementation is order-sensitive by design: `all` expands at the
position where it appears, `no-<name>` negates entries that expansion actually
produced, and mutating lanes such as `update-baseline` are excluded from `all`.
Unknown names fail rather than being ignored.

A small subset of research lanes is currently default-on because it is
non-destructive, cheap, and consumed by the evidence chain; the authoritative
set is `scripts/build.py::_RESEARCH_DEFAULT_ON`. This posture is operational
and non-final while the security-default consolidation is in progress. The
architectural rule is more important than the current membership: default-on
research must not mutate the shipped artifact or silently turn an experimental
protection claim into a product claim.

`scripts/stages/stage_conflicts.py::stage_check_conflicts` is the conflict and
dependency gate. Explicitly requested lanes must not be silently dropped when
their dependencies are absent; default-on evidence lanes may degrade gracefully
only when the degradation is visible in logs/evidence.

### 6.3 Evidence chain after artifact production

The artifact evidence chain has four layers. They answer different questions
and cannot substitute for one another:

1. **Build and provenance identity.** `obfuscator/build_manifest.py::build_manifest`
   and `obfuscator/build_manifest.py::verify_manifest` define the signed build
   manifest; `obfuscator/attestation.py::sign_artefact` and
   `obfuscator/attestation.py::stamp_artefact` provide artifact provenance
   signatures/stamps. The release pin (`NIXON_RELEASE_PIN` at build and run;
   legacy run-time alias `NIXON_PROVENANCE_PUBKEY`; independent 32-byte
   random secret, only `sha256(pin)` embedded) is an unconditional commitment gate and, since
   F-1 stage 3 (`d606a35c`), also enters payload key derivation through
   `obfuscator/key_emit.py::apply_pin_key_mask`; licence+shard without the
   pin cannot decrypt. This layer answers "what artifact and inputs are we
   talking about?"
2. **Behavioral execution.** `scripts/transfer/artefact_gate.py::check_one`
   compiles/imports/exercises artifacts and records verdict vectors;
   `scripts/transfer/isolated_eval.py::evaluate_cell` executes reference and
   artifact cells in isolated subprocesses;
   `scripts/transfer/candidate_universe.py::enumerate_universe` keeps the input
   universe artifact-defined and bounded. This layer answers "did this exact
   artifact preserve measured behavior?"
3. **Runtime validation truth.** `scripts/runtime_truth/monitor.py::StageTracer`
   records executed-stage events. This layer answers "did validation logic
   actually run?", which static presence cannot answer.
4. **Adversarial resistance.** `scripts/adversarial_bench/generator.py::AdversarialBenchGenerator`
   and `scripts/adversarial_bench/targets.py::RealAdversarialTargetRunner` manage
   benchmark/test execution against real targets; invalid provider, timeout,
   malformed-answer, harness, and tool-limit outcomes are not resistance
   evidence. This layer answers "how did a named attacker lane perform against
   a named artifact?"

The evidence collector and ledger (`scripts/evidence/collector.py::EvidenceCollector`,
`scripts/evidence/ledger.py::ClaimEntry`) persist these outputs so downstream
gates evaluate recorded evidence rather than memory or prose. Release-facing
aggregation is split across `scripts/release_confidence/scorer.py::PerFactorScore`,
`scripts/security_debt/scorer.py::SecurityDebtReport`, and verification-bundle
generation under `scripts/artifacts/bundler.py::ReproducibilityBundle`.

### 6.4 Self-check, independent review, and claim verification

These three lanes are deliberately separate because they defend against
different forms of self-deception:

- **Self-check** (`scripts/self_check/checker.py::SelfChecker`) is an internal
  ten-category consistency audit: source quality, tests, reachability, proof
  certificates, benchmark thresholds, evidence claims, resilience metrics,
  technical debt, assumptions, and reality scores. Report generation is in
  `scripts/self_check/reporter.py::write_reports`.
- **Independent review** (`scripts/independent_review/reviewer.py::IndependentReviewer`)
  re-reads reachability, proofs, benchmark results, evidence, and claims as a
  second reviewer. It is independent in process and evidentiary role, not in
  the cryptographic or third-party-audit sense.
- **Claim verification** (`scripts/claim_verifier/detector.py::ClaimDetector`,
  `scripts/claim_verifier/verifier.py::check_evidence`) scans for unsupported
  security-claim language and searches the tree for evidence-bearing files.
  It is a guard against documentation or source comments asserting protection
  without artifacts.

The architectural rule is that a claim must survive all three lenses: internal
consistency, independent rereading, and evidence cross-reference. Passing one
is not transitive evidence for the others.

### 6.5 Measurement honesty subsystems

Several verification modules exist specifically to prevent weak evidence from
being promoted:

- `scripts/leakage/metrics.py::digraphs_isomorphic` uses exact graph isomorphism
  only inside explicit budgets; heuristic similarity is capped and labelled so
  it cannot pose as proven equivalence.
- `scripts/feature_retirement/analyzer.py::RetirementAnalyzer` permits measured
  deprecation decisions only when evidence is complete; partial or proxy
  evidence caps the outcome at monitoring.
- `scripts/false_confidence/detector.py::FalseConfidenceDetector` detects
  semantic patterns such as always-true validators, empty verifiers, hardcoded
  proofs, skipped tests, and mock-security confessions while masking strings
  and comments position-preservingly.
- `scripts/silent_fallback/detector.py::Classification` marks fallback-path classifications that erase a
  security property without surfacing failure.
- `scripts/reachability/analyzer.py::ReachabilityStatus` records whether controls reach live code;
  this is wiring evidence, not runtime proof.
- `scripts/verification_diversity/diversity.py::VerificationDiversityAnalyzer`
  checks that verification is not resting on a single oracle or duplicated
  measurement.

The resulting model is intentionally conservative: unknown, unmeasured, and
heuristic states must remain visible. They may still be useful engineering
signals, but they are not affirmative security evidence.

---

## 7. Invariants

These are asserted in code or tests and should be treated as architectural
constraints, not suggestions:

1. **Level 0 disables the ladder, not the pipeline.** `resolve(0)` enables none
   of the 17 flags, but the CLI still applies always-on passes; byte-identical
   output no longer exists as a copy path: `--skip obfuscate` was removed with the rest of the weakening surface on 2026-12-09.
2. **A build must produce a running artefact.** `make e2e` executes it.
3. **Untrusted input never selects an executable path.** Emitted loader
   snippets contain no `exec`/`eval` over input-derived names
   (`tests/test_security_invariants.py`).
4. **No driver loading, no IOCTLs.** The BYOVD gate is read-only enumeration.
5. **Failed integrity never downgrades.** Tampered snapshot or stdlib
   fingerprints produce `mismatch`, never a pass.
6. **Missing signal is not safety.** An empty finding never yields `ok`/`True`
   from a real gate.
7. **Build flags must not be able to emit a non-running artefact.** A build
   that succeeds is not evidence the artefact works; run it.
8. **Memory enforcement precedes the fork, the fork precedes blob
   operations.** In every emitted loader the `_nx_mem_harden` call site
   precedes `_nx_fork_guard`, which precedes the first zipfile decode — so
   plaintext materialises only in the worker, a process that was never
   memory-readable at any moment of its existence (`tests/test_memguard.py`;
   kernel mechanics in `SECURITY_FEATURES.md` §3.3a/§3.3b).
9. **Authenticated-container failure is not the generic kill ladder.**
   Tampered ciphertext or tags fail through the loader authentication boundary
   before plaintext release; ordinary runtime-gate failure remains the silent
   uncatchable ladder unless debug output is explicitly enabled.
10. **Static presence is not execution evidence.** Source shape can map where
    a validation site should be, but affirmative validation evidence requires
    an executed trace or subprocess-observed behavior
    (`scripts/runtime_truth/monitor.py::StageTracer`).
11. **Negative evidence must be preserved.** Explicit false verdicts,
    exceptions, timeouts, and process kills are evidence records, not missing
    passes (`scripts/transfer/isolated_eval.py::evaluate_cell`,
    `scripts/transfer/artefact_gate.py::check_one`).
12. **Heuristics must not pose as proof.** Exact isomorphism/proof labels are
    reserved for verified results; bounded or heuristic outcomes remain
    labelled and capped (`scripts/leakage/metrics.py::digraphs_isomorphic`).
13. **Feature retirement requires measured evidence.** Integration proxies and
    unmeasured claims can justify monitoring at most, not deprecation
    (`scripts/feature_retirement/analyzer.py::RetirementAnalyzer`).

---

## 8. Repository layout

```text
obfuscator/            AST transforms, lowering, loader-gate emitters,
                       licensing, anti-REA, runtime snippets
obfuscator/core/       pipeline.py (packed emitter), transforms.py, sources.py
irgen/                 Nixon IR: compiler, optimizer, passes, watermark, VM input
llvmgen/               LLVM IR codegen and OLLVM passes
encrypt/               ChaCha20-Poly1305 AEAD, ELF patcher, stub
vm/                    VM ISA, bytecode compiler, interpreter
runtime/ relay/        Rust runtime and launcher
native/                C/C++ core, SIMD VM, platform stubs
scripts/               build.py + stages/, verify/, benchmark/, evaluation/, transfer/
scripts/transfer/      research benchmark, attacker, gates, reproduction
tests/                 1,182 test files at the 2026-12-08 count
docs/                  current docs, ADRs, audits, research record
archive/               superseded native/relay/Rust material
```

`scripts/io_research/` holds the numpy-optional input/output-equivalence
research stage; on hosts without numpy it logs a skip and the build
continues (`scripts/stages/stage_io_research.py`). `scripts/` also contains
a large number of **research and verification
stages** that are not on the default build path: ROI, reachability, invariant
engine, self-check, claim verification, synthesis planner, and similar. They
are invoked through the `--verify`/`--research` namespaces and should be read
as research instrumentation, not as product guarantees. [`contracts.md`](contracts.md) records which of the overlapping
subsystems is authoritative.

---

## 8.1 Subsystem index — every implementation module mapped

Per-module implementation detail — exact functions, behaviour, failure
modes, and wiring status verified by reading the implementation — lives in
[`MODULE_REFERENCE.md`](MODULE_REFERENCE.md). This index is the map; that
document is the territory.


Each row names the implementation, what it does, and its wiring status.
**Wired** means a build path actually invokes it; **unwired** means the code
and tests exist but no build path calls it — treating unwired code as a
product feature would be a false claim.

### Build orchestration and pipeline

| Module | Role | Wiring |
|---|---|---|
| `scripts/build.py` | Source-emitter orchestration; the 30-option CLI | entry point |
| `obfuscator/core/pipeline.py` | Packed-loader emitter; the 38-option CLI | entry point |
| `scripts/stages/` (81 Python files; 80 functional stage modules) | Per-stage build steps: obfuscate, config, compile, encrypt, payload-h, package, advanced-protection, ROP, adversarial, provenance, cfg-mutation, history-bound, ssa-mutation, per-exec-recompile, self-healing, code-genome, struct-random, hpc | invoked unconditionally by build.py; research lanes via `--research` |
| `obfuscator/core/sources.py`, `transforms.py` | Loader source templates and AST transform implementations | core of both emitters |
| `obfuscator/core/np_safe.py` | numpy-optional import shim — numpy absence must never crash a build | used by research stages |
| `obfuscator/build_manifest.py` | Build manifest emission | wired |
| `obfuscator/lowering.py`, `obfuscator/lowering_shim.py` | Semantic lowering registry/AST pass + reference kernel | wired (unconditional, all families) |
| `obfuscator/kernel_gen.py`, `obfuscator/kernel_fast.py` | Native lowering kernel generator + hand-optimized C fast tier | native path |
| `obfuscator/reorder_pack.py` | Deterministic chunk-reorder + substitution container | wired |
| `obfuscator/version.py` | Single source of truth for project version | — |

### AST obfuscation and counter-analysis

| Module | Role | Wiring |
|---|---|---|
| `obfuscator/opt_levels.py` | The 17-flag transform set, fixed at maximum | wired (unconditional) |
| `obfuscator/internal_rename.py`, `dataflow.py`, `cross_module.py` | Rename, data-flow and cross-module transforms | wired via ladder |
| `obfuscator/function_intent.py` | Rename functions by inferred purpose (unconditional since 2026-12-08; the `--transforms` token was deleted) | wired |
| `obfuscator/llm_resilient.py` + `algo_templates.py` | LLM-focused passes: context collapse, honey functions with real algorithm bodies | wired via stage01/anti-rea |
| `obfuscator/reasoning_traps.py` | Circular dependency chains A→B→C→A trapping automated analyzers | wired via build.py |
| `obfuscator/attention_poison.py`, `decoy_apis.py`, `honeypayload.py`, `replay_poison.py` | Counter-REA deception families | wired (unconditional, maximum intensity) |
| `obfuscator/llm_fingerprint.py` | Embed per-model detectable AST signatures | wired via build.py |
| `obfuscator/timing_traps.py` | Timing-based analysis traps | wired via stage06 |
| `obfuscator/flow_entangle.py` | Whitebox-flow entanglement of crypto lookups with control flow | wired via build.py |
| `obfuscator/speculation_obfuscation.py` | Speculation-resistant coding patterns | wired unconditionally in the current non-final posture |
| `obfuscator/adaptive_rewriter.py`, `adversarial.py`, `nyser.py`, `reorder_pack.py`, `rep_diversify.py`, `residue_random.py`, `macros.py` | Diversification and rewrite machinery | wired via ladder/anti-rea |
| `obfuscator/anti_rea.py` | Counter-REA shields: poison, exhaust and muddle automated LLM/decompiler analysis | on by default at maximum |
| `obfuscator/adversarial.py` | Adversarial dead code and prompt-injection module | wired |
| `obfuscator/dataflow.py` | Data-flow obfuscation: affine encoding, value splitting, MBA | wired |
| `obfuscator/decoy_apis.py` | Semantic decoy APIs | wired |
| `obfuscator/algo_templates.py` | Shared algorithm templates for honey-functions and decoys | library |
| `obfuscator/cfi.py` | Control-flow integrity checkpoints in expected order | wired |
| `obfuscator/vm_dispatch.py` | Function-level virtualization, two dispatcher organizations | wired in the current non-final default posture; explicit minimal level-0 remains the debug/minimal tier |
| `obfuscator/rep_diversify.py` | Representation diversification transforms | research family |
| `obfuscator/residue_random.py` | Randomized fixed-literal residue pass | wired |
| `obfuscator/all_preserve.py` | Module-level `__all__` preservation pass | wired |
| `obfuscator/cross_module.py` | Cross-module imported-name analysis | library |
| `obfuscator/core/transforms.py` | Transform registry and identity-gate sources | wired |
| `obfuscator/core/utils.py` | Shared pipeline utilities (subprocess, signing, farm download gates) | library |

### Runtime integrity and memory protection

| Module | Role | Wiring |
|---|---|---|
| `obfuscator/memguard.py` | Memory-hardening + fork-guard snippets emitted into every packed loader — enforcement leads, the pivot/worker chain confines plaintext to a born-non-dumpable process (invariant 8; deep reference `SECURITY_FEATURES.md` §3.3b) | wired, automatic |
| `native/enforcement.c` | `nx_apply_protections()` — redundant second enforcement after dlopen | compiled into native blobs |
| `obfuscator/memlock.py` | Lock key/plaintext pages against swap (mlock) — the layer below dumpable-hardening | wired via pipeline |
| `obfuscator/frozen_snapshot.py` | Frozen-stdlib snapshot gate | unconditional — no disable path exists |
| `obfuscator/stdlib_verify.py` | Stdlib function verification | unconditional — no disable path exists |
| `obfuscator/hook_detector.py` | Site-packages audit-hook plant detector, timing-kill | plant detector unconditional; timing-kill armed by `NIXON_AUDIT_TIMING` (opt-in strengthening) |
| `obfuscator/kill_ladder.py` | `_nx_kill` uncatchable exits; silent unless `NIXON_LADDER_DEBUG=1` | wired |
| `obfuscator/rollback.py` | Rollback support for artefact update failure | wired |
| `obfuscator/core/artifact_aead.py` | ChaCha20-Poly1305 seal for the artefact core blob; build fails rather than downgrading; loader-side pure-Python verifier authenticates before releasing plaintext | wired for other/non-hybrid packaging profiles; **inactive** in measured G2 `absolute-native-only` (NXS1 stream envelope, no tag/MAC) |
| `obfuscator/chacha20.py` | Pure-Python RFC 8439 ChaCha20 + HMAC-SHA256 AEAD primitive used by string encryption | library |
| `obfuscator/string_crypto.py` | ChaCha20 string encryption with allowlist | wired via `--transforms` |
| `obfuscator/section_split.py` | Section-split sealed streaming: independently-keyed sections, moving decryption (`stream_join`) | wired for sectioned/hybrid profiles; `_wants_sections` excludes `native_only`, so **inactive** in G2 `absolute-native-only` |
| `obfuscator/split_bootstrap.py` | Shamir n=3,k=2 bootstrap-key split with fragmented decoder (GF(251) hex bridge; derive parity with `key_emit.derive_effective_key`) | unconditional — no disable path exists |
| `obfuscator/trial_bind.py` | Trial deadline MAC-binding, clock-rollback detection, symlink-hardened state | wired via `--access trial=` |
| `obfuscator/pack_state.py` | Runtime state-validation snippet for section packs | wired for sectioned profiles; inactive in G2 native-only (no section packs) |
| `obfuscator/honeypayload.py` | Plausible decoy payload sealed alongside the real one | wired, automatic |
| `obfuscator/hostguard.py` | Bind-once host dict + HMAC builtin check + isolated exec | opt-in gate |
| `obfuscator/clock_bias.py` | Clock-interrupt-bias timing side-channel detector | wired |
| `obfuscator/nyser.py` | NYSER1-style code-object serializer | wired into packaging |
| `obfuscator/py_matrix.py` | Python-version matrix for code-object feature gating | build hygiene |
| `obfuscator/native_harden.py` | Native hardening emission + runner verification for Windows/macOS artefacts | wired into native packaging |
| `obfuscator/secure_temp.py`, `core/archive_safety.py` | Secure tempfiles, archive-extraction confinement | wired |

| `obfuscator/core/ast_prologue.py` | Safe insertion of module-level prologue nodes | library |
| `obfuscator/core/c_core_build.py` | nixon_core.so build helper; FHE/ORAM symbols unimplemented — pure-Python fallback is a no-op by design | native path |
| `obfuscator/marker_names.py` | Per-build marker-name vocabulary | wired into rename |
| `obfuscator/wrapper_jit.py` | Per-wrapper JIT compile+eval emit convention | research |
| `obfuscator/__init__.py`, `obfuscator/core/__init__.py` | Package roots; `core/__init__` exposes the pipeline public surface | — |

### CI native-build acquisition and operator infrastructure

| Module | Role | Wiring |
|---|---|---|
| `obfuscator/cibuild/providers.py` | Provider-independent GitHub/GitLab CI interface for native binary workflows | used by cibuild orchestration |
| `obfuscator/cibuild/auth.py`, `bootstrap.py` | Credential discovery and pinned/digest-verified provider CLI bootstrap | operator/CI path |
| `obfuscator/cibuild/orchestrate.py` | Workflow deployment, triggering, monitoring, attestation/provenance verification, artifact retrieval | CI-native path |
| `obfuscator/cibuild/manifest.py`, `cache.py` | Native compatibility manifests and provenance-bearing local binary cache | CI-native path |
| `obfuscator/cibuild/selection.py`, `integrate.py` | Fail-type-specific verified binary selection; merge verified blobs into the native pipeline without silent downgrade | wired when CI-native acquisition is used |
| `obfuscator/farm_attest_gate.py` | Controller-side gate for farm attestation evidence | wired into farm acceptance path |
| `obfuscator/init_wizard.py` | First-run onboarding for provider auth, TOTP, web3 and Docker state | operator tooling, not a protection feature |
| `obfuscator/post_build_attack.py`, `bench_layers.py` | Post-build static/model probe and measurement-driven layer recommendation feedback loop | wired via pipeline/research tooling |

### Licensing, access control and key management

| Module | Role | Wiring |
|---|---|---|
| `obfuscator/licensing.py` | Licence issuance/verification; integrates key rotation, revocation, replay protection | wired |
| `obfuscator/key_lifecycle.py` | Issuer-controlled key rotation and licence revocation, Ed25519-signed | wired via licensing |
| `obfuscator/licence_replay.py` | Token replay protection and key versioning | wired via licensing |
| `obfuscator/hwid.py`, `hwid_lock.py`, `trial_bind.py` | Hardware fingerprinting, HWID lock, trial binding | wired via `--access` |
| `obfuscator/name_gate.py`, `hostguard.py`, `driver_blocklist.py` | Name gate, hostile-host detection, read-only BYOVD driver enumeration | wired via `--access` |
| `obfuscator/ed25519_verify.py` | Pure-Python Ed25519 verification fallback | wired |
| `obfuscator/key_emit.py` | Key emission into artefacts | wired |

| `obfuscator/watermark_gate.py` | Runtime watermark refuse-to-run gate | wired via `--watermark` |
| `obfuscator/vm_score.py` | VM confidence scoring, KOD-gated kill inside `vm_check()` | wired, report-only by default |

### Split execution, remote service and phone approval

| Module | Role | Wiring |
|---|---|---|
| `obfuscator/remote_exec.py` | `@remote` removal from client artefacts; stub generation | wired via `--transforms remote` |
| `encrypt/` (9 files) | Stage-4 post-link ELF encryption: standalone CLI `python -m encrypt` — ChaCha20-Poly1305 bulk/per-block ELF encryption, authenticated NIX container packing, AES-256 seed generation, `stub_aead_template.c` decryption stub; internal first-party review notes only in `CRYPTO_REVIEW.md`; **not independently reviewed**; standalone tool, not imported by the pipeline |
| `obfuscator/cloudflare_remote.py` | Dual-TOTP Cloudflare Worker generator: per-customer HMAC credentials from a worker-only master secret, verified-pair replay limitation, TOTP-failure throttling, revocation, quotas, WebAuthn/passkey enrollment, phone approval | wired via `--transforms remote-cloudflare=` |
| `obfuscator/totp.py` | RFC 6238 TOTP (base32, SHA-1, 30 s, 6 digits) | wired via cloudflare_remote |
| `obfuscator/webpush.py` | Payload-less VAPID web-push "tickle" sender for phone approval prompts | wired via cloudflare_remote |
| `relay/` (Rust) | Loopback remote server alternative (`--serve-remote`); secret only from `NIXON_REMOTE_SECRET` | optional deployment |

### Attestation, provenance and supply chain

| Module | Role | Wiring |
|---|---|---|
| `obfuscator/provenance.py` | Provenance removal + artefact signing chain | wired |
| `obfuscator/attestation.py` | Attestation machinery: legacy embedded-key signature check, unconditional release-pin commitment gate (`sha256(pin)`), and pin-required policy | wired |
| `obfuscator/key_emit.py` | Payload key derivation: effective-key/build-id masks, operator shard mask, and F-1 stage-3 pin mask `apply_pin_key_mask` (`sha256("nx-release-pin:" + pin)`) | wired via pipeline and emitted loader |
| `obfuscator/runner_attest.py` | Farm-runner integrity: verify what the runner claims it built | wired via pipeline |
| `obfuscator/dep_guard.py` | Dependency pinning verified at build time against `requirements.lock` hashes | wired via pipeline |
| `obfuscator/authenticode.py`, `authenticode_verify.py` | Windows Authenticode signing/verification helpers | platform-specific |
| `obfuscator/remote_attest.py` | Challenge-response artefact attestation — **explicitly not hardware attestation** (no TPM/enclave) | **unwired** — implemented and tested, no build path calls it |
| `obfuscator/secure_update.py` | Secure update with anti-downgrade monotonic sequence and publisher-signed `minimum_sequence` | **unwired** — implemented and tested, no build path calls it |

### Research and validation instrumentation

| Module | Role | Wiring |
|---|---|---|
| `obfuscator/bench_layers.py` | Layer-cost benchmark harness | research tooling |
| `obfuscator/post_build_attack.py` | Post-build mini-attack: score a fresh artefact, feed results back to layer selection | wired via pipeline |
| `obfuscator/classification.py` | Function classification (crown-jewel / JIT / standard) | wired |
| `obfuscator/compress_contest.py` | Best-of-N compression contest for fallback blobs | wired in `obfuscator/core/pipeline.py::build_project` |
| `obfuscator/all_preserve.py` | `__all__` export preservation analysis | wired in `obfuscator/core/sources.py::apply_ast_mutation` |
| `obfuscator/py_matrix.py` | CPython version-matrix registry | registry-only — not imported by the pipeline; the loader version gate lives in the LOADER_HEAD template |
| `scripts/io_research/` | IO-equivalence research; numpy-optional, skips gracefully without it | research stage |

`wrapper_jit` is convention-only and deliberately unwired (RESERVED-UNWIRED
in its own docstring). `kernel_fast.py`/`kernel_gen.py` implement the native
lowering kernel for `--package pytoc`. `string_crypto.py`, `chacha20.py`,
`section_split.py`, `split_bootstrap.py`, `pack_state.py`,
`core/artifact_aead.py` implement the packing cryptography documented in §4.

## 9. What is load-bearing

| Component | Status | Evidence |
|---|---|---|
| AST ladder | Implemented, tested | `tests/test_pipeline_wiring.py`, `test_opt_enforcement.py` |
| Semantic lowering | Implemented; shim required | `tests/test_lowering_parity_141.py`, `test_opcount_truth.py` |
| IR + LLVM codegen | Implemented; toolchain required | `llc` validation, `tests/` |
| Packed loader | Implemented; the licensing/gates path | `tests/test_licence_binding.py`, `test_split_bootstrap.py` |
| Counter-REA / deception | Implemented, on by default | `tests/test_anti_rea.py` and related |
| Runtime gates | Implemented; client-side by construction | `THREAT_MODEL.md` status per row |
| Native backends (`--package pytoc`, `--package pyinstaller`) | Best-effort; never fail the build | `tests/test_pytoc.py`, `test_pyinstaller_spec.py` |
| FHE/ORAM/ZK/GPU/TEE/SGX | Research-only; not on default path | Flags exist; not evaluated. ORAM specifically is a position-shuffled array, NOT oblivious RAM: accesses still reveal which logical block is served (LA-060). It provides physical-layout randomization only — never rely on it for access-pattern confidentiality |
| Synthesis planner | Research scaffold; gains are hand-assigned | `scripts/synthesis/costs.py` |

---

## 10. Extension points

To add a transformation:

1. Implement it under `obfuscator/` (AST) or `irgen/` (IR).
2. Add the flag to the appropriate parser (`scripts/build.py` or
   `obfuscator/core/pipeline.py`).
3. Add it to the ladder in `obfuscator/opt_levels.py` **only if** it is safe at
   the level you are adding it to; level 0 must stay empty.
4. Add a contract test and, if it emits an artefact, an execution test.
5. Regenerate [`CLI.md`](CLI.md): `python3 scripts/gen_cli_reference.py --write`.
6. Classify it in [`TRANSFORMS.md`](TRANSFORMS.md) — what attacker-visible
   representation does it change? If the answer is "none", it is not an
   obfuscation.
7. If it can change the artefact's output, add it to the `e2e` matrix.

The classification step is not bureaucracy. The transformation taxonomy
(`research/transform-taxonomy.md`) records a pass named `vm` that every
heterogeneous configuration believed enabled virtualisation; no consumer read
the option. Configuration diversity without structural diversity is the exact
failure mode the research programme was built to detect.
