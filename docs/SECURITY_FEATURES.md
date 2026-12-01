# Security Features, Objectives, and Wiring

**Status:** current audit, 2026-11-10. It classifies what the CLI options are
*for*, whether they reach the build, and what evidence exists. It deliberately
separates **IP protection** from **licensing**, **provenance**, **anti-analysis**,
and **runtime integrity**, because those are different objectives and a flag in
one category does not buy the others.

Companion documents:

- [`AUDIT-HISTORY.md`](`AUDIT-HISTORY.md`) — every flag, its parser, default, and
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
[`AUDIT-HISTORY.md`](`AUDIT-HISTORY.md`).

| Finding | Evidence |
|---|---|
| **324 unique flags** across the two parsers (270 build, 79 loader, 25 shared names) | [`AUDIT-HISTORY.md`](`AUDIT-HISTORY.md`) |
| Every option except `--version`/`--help` has at least one static consumer | consumer trace; see table |
| **6 flags are metadata-only**: their phase writes a config file that no runtime component reads | `class_dispatch_config.json`, `ssa_mutation_variants.json`, `state_isa_config.json`, `per_exec_recompile_config.json`, `self_healing_config.json`; the Rust modules were archived |
| **2 flags are inert**: `--research temporal-keys` (metadata nothing reads, ~24 s) and `--research crypto-binding` (build-time validation only) | phase logs; CLI notes |
| **Loader-only gates do not exist on `build.py`**: `--access` is a hard refusal there (`SystemExit` with a pointer to the loader CLI), and the retired per-knob spellings (`--trial`, `--hwid`, `--kod`, ...) are unrecognized arguments on both parsers — the live spellings are `--access`/`--licence` sub-options on the loader | parser help and consumer trace |
| **`--watermark` means two different things** | build.py: IR watermark; loader: loader HMAC watermark gate |
| **Loader output is next to the payload**, not in `./dist` | `/tmp/hello.py` → `/tmp/dist/hello_protected.py` (verified) |
| **`--opt-level 0` is not a byte-identical copy** | 2,635-byte payload → 6,282 bytes; rename/checksums/string sealing still run |
| **`--skip obfuscate` is the true copy path** | 2,635 → 2,635 bytes, `diff` clean |
| **`--fast` and `--strict-detections` share one dest** (loader) | last flag on the command line wins; order-dependent |
| **`--access hwid-lock` without `--access hwid=...` is a hard refusal** | `pipeline.py` exits: `refusing to ship an unlocked artefact` |
| **`--licence token=FILE` overrides `--licence salt=STRING`** | the token's `key_material` becomes the customer salt |
| **`--section-count` has no effect with `--package native-only`** (loader) | section split needs a fallback payload; code skips it |

---

## 3. Protection-relevant flags

This is the short list a protection decision should actually consider.
Everything else is verification, reporting, research, or operational.

### 3.1 Static and semantic obfuscation

`--opt-level 0..5` · `--lowering` · `--exclude advanced-protection` (the
advanced-protection passes are ON by default; there are no
`--advanced protection`/`--advanced-protection` flags) · `--transforms data` ·
`--transforms data-level=N` · `--transforms speculation` ·
`--transforms struct` · `--transforms struct-level=N` ·
`--research ssa-variants=N` · `--research cfg-mutation-variants=N` ·
`--research class-dispatch-count=N` · `--transforms function-intent` ·
`--research poly-engine` ·
`--no-cfg-flatten` · `--no-opaque-predicates` · `--no-bogus-exceptions` ·
`--no-mba-subs` · `--no-fragment-strings` · `--no-unicode-ids` ·
`--seed` · `--transforms seed=N` · `--build-id`

**Wiring.** The ladder and lowering are live and run. `--research ssa-mutation`,
`--research cfg-mutation`, `--research class-dispatch`, `--research state-isa`,
`--research per-exec-recompile`, `--research self-healing` are metadata-only:
the phase writes a JSON file and no runtime component reads it.
`--transforms function-intent` and `--research poly-engine` are experimental.

**Evidence.** Build and run verified on the representative payload. Semantic
lowering parity is tested (`tests/test_lowering_parity_141.py`); shim overhead
is measured at 1.46×–3.84×. **No measurement of reverse-engineering resistance
exists for any of these.**

### 3.2 Anti-analysis, counter-REA, and deception

`--anti-rea` (loader) · `--anti-rea-level` · `--no-anti-rea` ·
`--exclude-rea` / `--exclude-rea-compliance` / `--exclude-rea-cognitive` /
`--exclude-rea-bio` (loader) · `--exclude rea` / `--exclude rea.FAMILY`
(`build.py`; families `poison`, `honey`, `decoy`, `attention`, `traps`,
`storyline`, `llm-resilient`, `red-team`, `self-critique`, `manipulation`,
`prompt`, `false-confidence`, `multi-agent`, `adversarial`) ·
`--research adaptive-adversarial`

The individual deception knobs (API poison, decoy APIs, honey functions,
reasoning traps, prompt resistance, attention poison, multi-agent deception,
…) have **no per-feature flags** — the retired per-knob spellings were
removed in the CLI consolidation; the layers are default-on and steered only
through the level and the exclusion families above.

**Wiring.** The shields are on by default at level `maximum` in **both**
pipelines; `--anti-rea-level` only lowers the intensity. A bare `--anti-rea`
exists only on the loader and is a no-op (the default is already on);
The native pipeline disables them with `--anti-rea-level off`; the loader pipeline keeps the `--no-anti-rea` disable switch.

**Evidence.** Builds and runs. The effect on an analyst is **not measured**. The
BLA paper's numbers do not transfer automatically; no study here reproduces
them.

### 3.3 Runtime integrity and anti-tamper

`--strict-detections` (loader) · `--fast` (loader) ·
`--exclude integrity.snapshot` / `--exclude integrity.stdlib-audit` /
`--exclude integrity.audit-hook` (loader opt-outs) · `--research attestation` ·
`--research challenge-response` ·
`--research rolling-keys` · `--research history-bound-decryption` ·
`--research state-isa` ·
`--verify invariant-engine` · `--access one-shot` (loader) · `--access kod` ·
`--access hostguard` · `--access driver-check` · `--research temporal-keys` ·
`--research crypto-binding` ·
`--section-split` / `--no-section-split` (loader) · `--section-count` (loader)

**Wiring.** Frozen-stdlib snapshot, stdlib audit, audit-hook detector and
traceback suppression are on by default in the loader. `--fast` flips
detections to warn-only and lowers noise; it is a reduced posture.
`--access kod` arms kill-on-detect. `--access driver-check` is read-only
enumeration. `--research temporal-keys` is inert; `--research crypto-binding`
is build-time only.
`--section-split` is on by default in the loader but needs a fallback payload;
it is skipped under `--package native-only`.

**Evidence.** Unit and adversarial tests exist; hosted artifact probes cover
strip/tamper cases. No independent evaluation of bypass resistance.

### 3.3a Memory-exposure boundary (anti-dump): the precise threat model

The anti-dump control (`obfuscator/memguard.py`, loader-emitted, no CLI flag)
protects the payload's runtime plaintext against **an unprivileged
parent-process attacker reading `/proc/<pid>/mem`** -- the exact channel the
PyDeObsBench memory probe uses. It does this in two layers, both measured:

1. `PR_SET_DUMPABLE=0` + `RLIMIT_CORE=0` applied first in the loader (before
   any key derivation, blob decode, or dlopen), closing `/proc` memory access
   and core dumps for everything that happens afterwards.
2. The **fork-guard** (added 2026-12-01, pivot shape after measured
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
- No guarantee of **plaintext erasure**: CPython gives no erasure guarantee,
  so plaintext lifetime minimisation is best-effort (mlock/wipe where the
  loader controls the buffer), not a promise.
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

### 3.4 Cryptographic protection and key handling

`--sign-key-env` · `--licence salt=STRING` (loader) · `--licence token=FILE` ·
`--licence env-only` · `--licence bootstrap-encrypted` · `--licence chain` ·
`--section-split` (loader) ·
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

**Enforced as of 2026-11-12 (previously accepted-but-ignored):**
`--access expire=YYYY-MM-DD`
now arms a real deadline gate — the boot sequence compares the wall clock to
the embedded date and follows the sibling-gate pattern (hash-chain divergence
in signal mode, exit under `--strict-detections`); before this the date sat in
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
`--package stego` / `--package portable` (packed loader — same flag name,
different sub-options) · payload-in-C-header stage (`build.py`; on by
default, off via `--skip generate-payload-h`) · `--research simd-vm`

**Wiring.** `--package pytoc` and `--package pyinstaller` are best-effort and
never fail the build. `--package native-only` requires the cloud farm and
disables the fallback and section split. Recursive layers are the dominant
build-time cost (interactive default 100; `--package all` uses 25, which makes
a hardened build practical).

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
`--verify claim-audit` · `--verify self-audit` · `--verify independent-audit` ·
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
`--research synthesis` · `--research diversity=N` ·
`--research adversarial-bench` · `--research adversarial-loop` ·
`--research adaptive-classifier-loop` · `--verify classify` ·
`--research io-research`

**Wiring.** Names exist and some phases run, but they are not on the default
path and have no security evaluation. `--research code-genome` is real but
expensive (1,500 evaluations at defaults; did not finish in 300 s on a
three-line file).

---

## 4. Cross-pipeline audit

A handful of flag names exist on both parsers. Shared name does **not** mean
shared behaviour — and most loader gates have no `build.py` spelling at all.

| Flag | `build.py` | Packed loader | Difference that matters |
|---|---|---|---|
| `--no-cfg-flatten`, `--no-opaque-predicates`, `--no-bogus-exceptions`, `--no-mba-subs`, `--no-fragment-strings`, `--no-unicode-ids` | the six AST transforms default **on**; these are the only spellings — there are no bare positive flags | not exposed individually; resolved from `--opt-level` (full set if absent) | Different granularity |
| `--opt-level` | default **4** | default **None** = full set (O5-equivalent) | `--opt-level 5` is redundant on the loader; meaningful on `build.py` |
| `--watermark` | IR watermark; needs IR | HMAC-tagged loader watermark gate | Different mechanism, different failure mode |
| `--access ...` | **refused**: hard `SystemExit` with a pointer to the loader CLI | the live gate namespace: `hwid=STR hwid-lock lock-hwid=STR trial=SPEC expire=DATE bind-mac one-shot kod hostguard driver-check name-gate rename-internal allow/block-countries=… allow/block-regions=… webhook=URL net-url=URL vm-threshold=N` | Loader only; the retired per-knob spellings (`--trial`, `--hwid`, `--kod`, ...) are unrecognized arguments on **both** parsers |
| `--licence token=FILE` | **not accepted** (unrecognized) | key bound to token; `salt=STRING` is the per-customer mask | Packed loader only — `build.py` has no payload key |
| `--exclude ...` | `rea` / `rea.FAMILY` (14 families), `advanced-protection`, `transforms.X` | `rea` / `rea.compliance` / `rea.cognitive` / `rea.bio`, `integrity.snapshot` / `integrity.stdlib-audit` / `integrity.audit-hook` | Same flag name, different family vocabularies |
| `--package ...` | `pytoc` `pyinstaller` `cross=` `rust-exe=` `python-dll=` `pytoc-out=` | `native` `native-only` `compile` `cloud` `layers=N` `zips=N` `stego` `portable` | Same flag name, disjoint sub-options |
| `--transforms ...` | `data` `data-level=N` `function-intent` `speculation` `struct` `struct-level=N` `seed=N` | `data` `data-level=N` `function-intent` `speculation` `remote` `remote-bundle=` `remote-cloudflare=` `string-key-env=` — **no** `struct`/`seed` | Same flag name, overlapping but different sub-options |
| `--no-split-bootstrap` | does not exist (unrecognized) | opt-OUT of the default-on Shamir split bootstrap | Loader only; there is no positive `--split-bootstrap` anywhere — split bootstrap ships by default |
| `--lowering` | source lowering; shim required | loader lowering | Both; deployment requirement |
| `--output` / positional | `-o` is a staging path; final `build/<name>_obfuscated.py` | output next to source: `<dirname(source)>/dist/` | Different conventions |
| `--payload` | payload flag | `build` subcommand takes a positional `source` | Parser-level name collision |

The full per-flag table is [`AUDIT-HISTORY.md`](`AUDIT-HISTORY.md`) (a historical,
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
| Counter-REA / deception | Yes | Loader | Build/run | No analyst study | No | **Implemented hypothesis** |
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
  `--verify protection-roi`, `--verify claim-audit`). They produce evidence, not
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
