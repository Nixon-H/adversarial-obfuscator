# Protection Techniques and Transformations

**Status:** current catalogue. It describes what each layer changes, how to
switch it on, and what is actually known about its effect. It does not repeat
the vendor's claims or treat a flag's existence as evidence that it works.

Related: [`ARCHITECTURE.md`](ARCHITECTURE.md) for where each stage runs,
[`RESULTS.md`](RESULTS.md) for measured effects, and
[`research/transform-taxonomy.md`](research/transform-taxonomy.md) for the
original taxonomy and the `vm` pass finding.

---

## 1. Why a taxonomy

A count of transformations is not a measure of protection. Renaming five
hundred identifiers is not equivalent to changing control-flow topology: the
first changes spellings, the second changes a representation an attacker must
reconstruct.

Every transform here is classified by the **attacker-visible representation**
it changes:

| Class | Changes | Typical attacker work it costs |
|---|---|---|
| **LEX** | Identifier spellings, annotations, docstrings, formatting | Name recovery; grep; string search |
| **EXPR** | Local expression shape | Algebraic simplification; pattern matching |
| **CFG** | Control-flow topology | CFG recovery; decompilation |
| **DATA** | Literal and value representation | Constant recovery; data-flow analysis |
| **REP** | Code representation or packaging | Tool-based recovery; re-hosting |
| **EXEC** | Execution model | Devirtualisation; emulation |
| **INT** | Integrity only | Tamper detection, not reverse engineering |
| **NOOP** | Nothing | Nothing |

A transform that cannot name the representation it changes is not an
obfuscation. The programme found one such pass: configurations containing
`"vm"` believed they enabled virtualisation, but no transformer, phase, or
pipeline branch read the option. That is recorded in
[`research/transform-taxonomy.md`](research/transform-taxonomy.md).

---

## 2. The AST ladder (`--opt-level 0..5`)

One dial, 17 canonical flags (`obfuscator/opt_levels.py`). Default **4**,
which enables 14.

| Flag | Class | What changes | Notes |
|---|---|---|---|
| `cfg_flatten` | CFG | State-dispatch loop replaces structured control flow | Requires block-order correctness; a shuffled chain once executed blocks out of order |
| `opaque_predicates` | CFG | Branches whose condition is always true/false | Two of twelve builders once emitted unsatisfiable predicates; functions returned `None` |
| `bogus_exceptions` | CFG | Fake exception paths | — |
| `mba_subs` | EXPR | Arithmetic rewritten to mixed boolean-arithmetic forms | Linear MBA is simplifiable by public tools; treat as a speed bump, not a wall |
| `fragment_strings` | DATA | String literals encoded/encrypted behind lookups | — |
| `unicode_ids` | LEX | Identifier glyphs | — |
| `junk` | LEX | Dead statements and noise | — |
| `decoys` | LEX | Decoy content | The only transform whose RNG was not pinned, which caused level-3 builds to differ between runs |
| `minify` | LEX | Formatting and whitespace | — |
| `const_unfold` | EXPR | Constants expanded into expressions | — |
| `call_indirection` | CFG | Calls routed through tables | A shared table name once let one assignment silently replace another |
| `reflection` | REP | Reflective call paths | — |
| `dataflow` | DATA | Value splitting / affine encoding | **Unwired in the ladder path** — see the truth table below |
| `watermark` | INT | IR watermark + refuse-to-run gate | Needs IR; conflicts with `--skip irgen`; native pipeline only |
| `variant_pool` | REP | Cloned crown-jewel functions | **Ineffective as implemented** — see the truth table below |
| `fragmentation` | REP | Semantic fragmentation | Native pipeline, config-gated, not ladder-driven |
| `provenance` | LEX | Provenance removal | **Diagnostic sidecar only** — see the truth table below |

### 2.0.1 Wiring truth for the five non-AST flags (verified 2026-12-01)

Twelve of the seventeen ladder flags map through `OPT_LEVEL_TO_AST`
(`obfuscator/core/pipeline.py:99`) into real conditional guards inside
`apply_ast_mutation` (`obfuscator/core/sources.py` — e.g. `cfg_flatten` at
the L625 guard, `obf_calls` L644, `bogus_exceptions` L647, `unfold_constants`
L653, `decoy_apis` L873, `enhanced_junk` L910). The remaining five resolve
into `options` but **nothing in the AST path reads them** — the same-named
implementations live in the native stage pipeline and are driven by
`shadow_config`'s `advanced_protection` config, not by the ladder:

| Flag | AST/loader path | Native stage path (`scripts/build.py`) | Verdict |
|---|---|---|---|
| `dataflow` | no consumer — flag is dead there | runs on a BUILD_DIR scratch copy as a **diagnostic sidecar**; the output is never fed into the artifact, and the code comments state feeding it downstream would break artifacts (undefined `_affine_enc`); broad `except Exception` silently skips failures; hardcoded `AffineStateEncoder(b"build_seed")` | broken/ineffective as protection |
| `provenance` | no consumer — the loader's provenance *verifier* is a separate mechanism | same sidecar pattern: scratch copy, never fed back | sidecar only |
| `variant_pool` | no consumer | writes variant `.bin` files + metadata into `build/`; **nothing at runtime loads them**; generation targets a function literally named `"target"` with fixed `seed=b"build"` | implemented but not integrated |
| `watermark` | no consumer | `stage_watermark_embedding` embeds into the IR module, which does feed native compilation; skipped under `--skip irgen` | implemented, conditionally invoked (native-only) |
| `fragmentation` | no consumer | IR-level stage, config-gated | implemented, conditionally invoked (native-only) |

The ladder therefore enables **12 real source-level transforms**; the other
five flags are either dead in the path the ladder controls or drive
config-gated native stages with the caveats above.

Level 0 enables none of the 17. It is **not** a byte-identical copy through
the CLI: always-on passes (symbol rename, integrity checksums, string sealing,
adversarial injection) still run. `--skip obfuscate` is the byte-identical
path (verified: 2,635 bytes in, 2,635 bytes out, `diff` clean).

**2026-12-08 posture redesign:** the six base transforms (CFG flattening,
opaque predicates, bogus exceptions, MBA substitution, string fragmentation,
Unicode identifiers) are unconditional in every build — the `--no-*` opt-out
flags are deleted, because they existed purely to weaken security posture and
protection is not optional. The `--opt-level` ladder survives as the
documented explicit-tier mechanism: the default level is 5 (the maximum, and
what the benchmark maximum-posture lanes build at), and an operator who
deliberately passes a lower tier makes an informed explicit choice — the same
category as `--skip obfuscate`, not a silent weakening.

### 2.1 Beyond the ladder

| Flag | Class | What it does | Status |
|---|---|---|---|
| `--research ssa-mutation` | IR | SSA-level mutation variants | Sidecar only — see note |
| `--research cfg-mutation` | CFG | CFG mutation variants | Sidecar only — see note |
| `--research class-dispatch` | CFG | Class-based dispatch rewriting | Sidecar only — see note |
| structure randomisation | DATA | **Research sidecar since 2026-12-08** (`--research struct-random`): it writes `struct_randomization_config.json` into `build/` and nothing — no pipeline stage, no runtime loader — reads it back, so it was never a protection pass in practice | Sidecar only |
| speculation-resistant rewriting | EXPR | Speculative-execution-shaped rewriting | **Unconditional in every build since 2026-12-08** (both pipelines); no token exists any more |
| data-layout obfuscation | DATA | Storage virtualisation / inlining at intensity level 3 | **Unconditional in every build since 2026-12-08** (both pipelines); no token exists any more |
| function-intent renaming | DATA | Renames functions by what they do | **Unconditional in every build since 2026-12-08** (both pipelines) |
| `--research micro-fragment` | REP | Micro-fragmentation | Sidecar only — see note |
| `--research fragment` | REP | Semantic fragmentation | Sidecar only — see note |
| `--research per-exec-recompile` | REP | Recompile per execution | Sidecar only — see note |
| `--research self-healing` | INT | Rebuild on tamper | Sidecar only — see note |

The `--research` rows are sidecar phases: each writes a JSON config into
`build/`, and no pipeline stage or runtime loader reads it back (verified in
`scripts/build.py`; the native runtime modules behind several of them were
archived — see `tests/test_no_dead_code.py`). They document what a build
would do; they do not change the artefact.

The three protection passes that used to be `--transforms` opt-ins (data,
speculation, function-intent) moved onto the default path on 2026-12-08:
verification builds at maximum posture — the same composition the benchmark
lanes ship — execute correctly, and the measured per-op lowering overhead
(1.46x-3.84x) plus the build-time inflation cost are the accepted tradeoff,
not a reason to ship less protection. The loader pipeline's `--transforms`
survives only for the operational tokens (`remote*`, `string-key-env`);
the native pipeline's `--transforms` flag is deleted entirely.


### 2.2 Server-side split execution (`--transforms remote`)

| Flag | Class | What it does | Status |
|---|---|---|---|
| `--transforms remote remote-bundle=PATH` | EXEC/REP | Removes every module-level `@remote` function from the client before native compilation, AST mutation, farm upload, or loader embedding; writes the implementation to an owner-only operator bundle | Implemented and validated; opt-in and function-scoped |
| `--transforms remote remote-bundle=PATH remote-cloudflare=DIR` | EXEC/REP | Additionally writes a deployable Cloudflare Python Worker project containing the operator-side implementations, customer-bound credentials, dual-TOTP verification, request-bound phone approval, replay rejection, revocation, rate limits, quotas, and metadata-only audit events | Implemented and locally validated through `pywrangler dev`; deployment remains operator-controlled |
| `remote-cloudflare-name=NAME` | EXEC/REP | Selects the generated Cloudflare Worker name; defaults to `nixon-remote-service` | Implemented |

This is not obfuscation. It is an architecture change: the client contains a
self-contained authenticated call stub, while the confidential implementation
runs only on the operator service. Network endpoints must be HTTPS, except
loopback HTTP for the reference relay or local Cloudflare development server.
The client reads `NIXON_REMOTE_URL` and `NIXON_REMOTE_SECRET`; customer-bound
Cloudflare deployments also use `NIXON_REMOTE_CUSTOMER_ID` or the reserved
per-call key `_nx_customer`. Requests are HMAC-signed over typed canonical
arguments, keyword arguments, nonce, and timestamp, with stale timestamps and
nonce replay rejected. The customer identity is transport/accounting metadata,
not application kwargs.

The Cloudflare worker target is serverless but still server-side: Cloudflare
and everyone with access to the operator's Cloudflare account are inside the
trust boundary. Dual TOTP is enforced by this generated Worker, not by the
self-hosted Rust reference relay; an operator who chooses the relay must add
equivalent authentication in front of it if that property is required.

The recommended Cloudflare configuration is customer-bound mode. The Worker
stores only `NIXON_REMOTE_MASTER_SECRET`; the provisioning utility derives an
independent HMAC secret and two independent TOTP seeds for each customer ID.
The customer receives only that customer's derived HMAC secret and enrolment
material. Cross-customer credential substitution therefore fails signature
verification, and compromise of one customer's derived material does not expose
the master secret or another customer's credentials. Treat the customer ID as
a unique customer/deployment/credential issuance identifier: per-customer
rotation is provision a new identifier, migrate the customer, and revoke the
old identifier. The legacy shared-secret mode still exists only behind explicit
`NIXON_REMOTE_ALLOW_SHARED=1` for compatibility with the first generated worker
design; new deployments should not use it.

The generated Worker also implements the production abuse controls that can be
implemented completely in this architecture:

- static customer revocation through `NIXON_REMOTE_DISABLED_CUSTOMERS`
- fixed-window accepted-request rate limiting through
  `NIXON_REMOTE_RATE_LIMIT_PER_MINUTE` (default 60)
- fixed-window daily accepted-request quotas through
  `NIXON_REMOTE_QUOTA_PER_DAY` (default 10,000)
- fixed-window throttling of HMAC-valid TOTP failures through
  `NIXON_REMOTE_AUTH_FAILURE_LIMIT_PER_MINUTE` (default 10)
- replay limitation for successfully verified TOTP code pairs through
  `NIXON_REMOTE_TOTP_PAIR_MAX_USES` (default 1)
- metadata-only audit events for success, rejection, revocation, rate limiting,
  quota exhaustion, authentication-failure throttling, and implementation errors
- generic client-visible implementation errors, so exception messages cannot
  leak confidential constants or argument values

Nonce replay and usage accounting share a SQLite-backed Durable Object. Workers
KV alone would be eventually consistent and is not used for those security
invariants. Audit events deliberately omit arguments, keyword arguments,
nonces, TOTP codes, HMAC secrets, TOTP seeds, and results.

### Request-bound phone approval

Typed TOTP is structurally copyable and not bound to the exact request, so
the Worker also implements the stronger approval architecture. Each customer
device enrols through a single-use token using a Worker-served page: the
phone browser performs a standard WebAuthn ceremony and creates a
passkey with biometric/PIN user verification — user verification, RP
binding, and challenge binding are enforced server-side at every approval.
Hardware residency cannot be server-verified (consumer passkeys withhold
attestation by design); on modern phones the private key lives in the
Secure Enclave / StrongBox and is non-exportable even to the phone's own
OS. Only the public credential reaches the server. Once a customer has an enrolled key, remote calls no longer
execute on submission. The authenticated request is parked in the Durable
Object, the phone page displays the function, customer, time, and argument
preview, and the user approves or denies it. Every approval is a passkey
assertion whose challenge is the exact stored request hash, with
user-verification flags enforced server-side; execution, nonce consumption,
and quota accounting happen only after that assertion verifies. The client
artifact polls automatically, so no codes are typed at all. Because passkeys
never sign silently, the page does not auto-poll: the user taps to check and
authenticates each decision.

This fixes the two structural TOTP weaknesses for enrolled customers: there is
no typed secret for malware to capture, and a signature for one request is
useless for any other, so invisible piggybacking requires the user to approve
each displayed operation. Browser compromise is contained as well: the key
cannot be extracted from secure hardware, so even phone malware can at most
abuse it while the user is actively authenticating. Consumer passkeys
deliberately lack meaningful attestation, so the server cannot prove which
authenticator model enrolled, and synced passkeys inherit the security of the
syncing account. The policy is `NIXON_REMOTE_APPROVAL_MODE` =
`enrolled` (default), `required`, or `off`; pending lifetime and backlog are
bounded by `NIXON_REMOTE_APPROVAL_EXPIRY_SECONDS` (default 120) and
`NIXON_REMOTE_MAX_PENDING` (default 8). Customers without an enrolled key keep
the dual-TOTP path, and `NIXON_REMOTE_TOTP_WITH_APPROVAL=1` layers both for
defense-in-depth. Operators can list and revoke device keys and disable or
enable customers dynamically through the admin endpoint authenticated by the
master-derived admin secret (`python3 -m obfuscator.cloudflare_remote
admin-secret`).

Approval does not attest the host and cannot stop a legitimate user from
approving a malicious operation; it makes every execution individually visible
and exactly bound, which is the maximum authentication-layer control available
without hardware attestation.

TOTP/customer inputs are application authentication inputs, not
remote-function arguments. Protected applications may pass the reserved
per-call keys `_nx_customer`, `_nx_totp`, and `_nx_totp_secondary`; the
transport strips them before signing and dispatch. Non-interactive tests may
use `NIXON_REMOTE_TOTP` and `NIXON_REMOTE_TOTP_SECONDARY`, and interactive
launchers may opt in to prompts with `NIXON_REMOTE_TOTP_PROMPT=1`. Statically
storing current codes is not a valid production design because the codes
expire.

The transform is deliberately conservative. Nested or async remote functions,
duplicate names, indirect marker usage, combined decorators, and reads of
unbundled module globals fail the build closed. Marked functions must be
self-contained or import dependencies inside the function body. A payload
that imports and uses `@remote` without enabling the transform is refused
rather than silently shipping the implementation.

Residual boundary: unmarked client-side logic remains extractable on a
customer-controlled machine. Because the customer-held derived HMAC secret is
present in the client environment, it authenticates that customer but is not a
secrecy boundary; a customer-machine attacker can invoke the service as an
oracle while valid configuration exists. Customer isolation, quotas, rate
limits, revocation, and phone approval limit blast radius but cannot make the
endpoint trustworthy. For enrolled customers, request-bound approval removes
typed-code capture and request-independent reuse; what remains is that malware
can spam approval requests (visible and rate-limited), a user can be deceived
into approving a malicious operation, approval proves phone-key possession
rather than host integrity, and intercepted unused enrolment tokens could enrol
an attacker's device until operator audit and key revocation close the window.
Cloudflare remains trusted infrastructure. Cloudflare free-tier CPU/request
limits make the target appropriate for lightweight functions rather than heavy
computation or high-frequency loops. Validation evidence is in
`../re-bench/ABSOLUTE_MAXIMUM_AM001_REMOTE_SPLIT_VALIDATION_20261127.md`,
`../re-bench/ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_TOTP_VALIDATION_20261127.md`,
`../re-bench/ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_HARDENING_VALIDATION_20261127.md`,
and `../re-bench/ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_APPROVAL_VALIDATION_20261127.md`.

### Migration guidance: what to move behind `@remote`

The only complete fix for extractable client-side plaintext is execution
removal. Mark a function `@remote` when it contains a genuinely confidential
constant, pricing/scoring rule, license decision, or proprietary algorithm
whose disclosure would matter. Keep it client-side when it is non-sensitive,
when it must run offline, or when it sits in a tight high-frequency loop where
network latency and free-tier quotas dominate. Marked functions must be
self-contained and return small JSON-compatible values; batching several
decisions into one remote call is usually the right granularity. Functions
that are merely inconvenient to reverse, rather than truly secret, are often
better left client-side under the other transforms, because every remote call
costs latency, quota, and an approval tap when phone approval is enabled.

---

## 3. Semantic lowering (`--lowering`)

Rewrites covered call sites to `_nxk_*` kernel calls across **20 families /
140 verified operations**. Families default ON: io, scalar, string, container,
service, protocol, function, import, fusion, list, dict, set, tuple, bytes,
range. Opt-in: arithmetic, truth, slice, format, augassign.

What it changes: the call graph and the builtin surface an analyst sees. The
artefact no longer calls `len`, `str.join`, and similar names directly; it
calls per-build-renamed kernel symbols.

What it costs: the Python shim adds **1.46×–3.84×** per family
(`obfuscator/lowering_DESIGN.md`). The vendor's 0.19×–1.56× figures describe a
native kernel and are **not reproduced** here. Lowered artefacts require
`obfuscator/lowering_shim.py` on `PYTHONPATH`.

---

## 4. Counter-REA shields and deception

Ported from [BLA](https://github.com/qybaihe/bla) and extended. On by default
at level `maximum` in **both** pipelines. Both expose `--anti-rea-level`
(pass it only to LOWER the intensity); in the native pipeline `off` is one of
its choices and is the only whole-shield disable path, while the loader's level
vocabulary starts at `stealth` — its whole-shield disable is `--exclude rea`.
There is no bare `--anti-rea` toggle on either parser. Fine-grained
opt-outs are namespaced: `--exclude rea` or `--exclude rea.FAMILY` on
`scripts/build.py` (families: `poison`, `honey`, `decoy`, `attention`,
`traps`, `storyline`, `llm-resilient`, `red-team`, `self-critique`,
`manipulation`, `prompt`, `false-confidence`, `multi-agent`, `adversarial`),
and `--exclude rea.compliance`/`rea.cognitive`/`rea.bio` (or the
`(removed)*` shortcuts) on the packed loader.

| Control | What it tries to do | Honest limit |
|---|---|---|
| Architecture-mirage chaff | Make the artefact look like a different architecture | An analyst who runs it sees the truth |
| Canary credentials / URL parser differentials | Detect exfiltration or analysis environments | Client-side; editable |
| Evidence-contract poison | Corrupt the evidence an automated analyst collects | Targets a specific workflow |
| Decoy call graph | Weave plausible but false call edges into real functions | Distorts a call-graph recovery, not the program |
| BPE token amplifier | Increase token cost for LLM-assisted analysis | Model-dependent; not measured here |
| Shadow business logic | Present plausible alternate behaviour | Requires the analyst to trust the decoy |
| Aliasing illusion | Make distinct objects appear aliased | Local reasoning only |
| Crash-trace decoys / diagnostic rabbit holes | Waste analyst time on false leads | Wastes an automated analyst's time too |
| Classifier-directed bait (`--anti-rea-level`) | Intensity dial for the above | On by default; every combination is built and run in CI |

The deception layers (API/import/call-graph/path/protocol poison, decoy APIs,
honey functions, reasoning traps, prompt resistance, attention poison,
LLM-resilient output, multi-agent deception, manipulation detector,
false-confidence audit, self-critique, red team) have **no per-feature
flags**: the retired per-knob spellings were removed in the CLI
consolidation. They are default-on layers steered only through
`--anti-rea-level` and the `--exclude rea.FAMILY` namespaces described
above.

These are **not measured against an adversary** in this repository. They are
implemented and tested for "does the build still run"; their effect on an
analyst is a hypothesis. The counter-REA literature (BLA) reports effects in
its own setting; those numbers do not transfer automatically. The maximum
practical build uses `--anti-rea-level maximum`; that is a size/build-time
increase whose security effect is unmeasured — see
[`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md).

---

## 5. Runtime integrity and anti-tamper

| Gate | Default | Off switch | What it checks |
|---|---|---|---|
| Frozen-stdlib snapshot | **on** | `NIXON_SNAPSHOT_OFF`, `--exclude integrity.snapshot` (loader) | Stdlib files match a build-time snapshot |
| Stdlib function audit | **on** | `NIXON_STDLIB_AUDIT_OFF`, `--exclude integrity.stdlib-audit` (loader) | Called stdlib functions match fingerprints |
| Audit-hook plant detector | **on** | `--exclude integrity.audit-hook` (loader) | Detects an injected audit hook |
| Loader traceback suppression | **on** | — | Hides paths and internals from tracebacks |
| BYOVD driver check | off (`--access driver-check`, loader) | read-only | Enumerates loaded-driver names and compares against a public blocklist |

Structural anti-tamper, all opt-in unless stated:

| Flag | Mechanism | Status |
|---|---|---|
| Shamir split bootstrap (loader, no flag — unconditional) | Shamir (n=3, k=2) split key + fragmented decoder — obfuscation-grade fragmentation only: all shares ship in the one artifact, so this is extraction-cost raising, NOT cryptographic threshold secrecy (see `obfuscator/split_bootstrap.py` module docstring, LA-172) | Implemented, tested; **unconditional** — no disable path exists. Fail-closed since 2026-12-01: emission failure fails the build; runtime activation failure kills with exit 137 (no silent single-key fallback) |
| `--research rolling-keys` | Key evolution across sections | Experimental |
| `--research temporal-keys` | Time-window key evolution | **Inert** — produces metadata nothing reads; ~19 s of hashing |
| `--research history-bound-decryption` | Bind decryption to execution history | Experimental |
| `--research state-isa` | Per-build instruction encoding | Experimental |
| `--research attestation` | Remote attestation | Experimental |
| `--research challenge-response` | Challenge-response gate | Experimental |
| `--research crypto-binding` | Fragment binding chain | **Build-time validation only**; nothing decrypts at run time |
| Section splitting (loader; default for sectioned profiles, `--section-count` default 4) | Payload shipped as N sealed sections where sectioning is active; skipped under `--package native-only` (`_wants_sections` excludes native_only) | Implemented, tested; no separate CLI disable spelling, but **inactive in `absolute-native-only`** (the Campaign G2 profile); see `paper/main.tex` Table 2 |

The inert and build-time-only flags are documented because a reader who finds
them in `--help` would otherwise assume they protect something. Their rows in
[`CLI.md`](CLI.md) carry the warning.

---

## 6. Licensing, binding, and provenance

| Flag | Effect | Status |
|---|---|---|
| `--access hwid=STR hwid-lock` (loader) | Bind to a machine, or to a static `HWID:<hex>` | Implemented; loader only |
| `--access trial=SPEC` (loader; specs like `90s`, `1m`, `1h`, `1d`, `1w`, `1mo`) | Expiry enforcement | Implemented; loader only |
| `--watermark` + `--verify verify-watermark` | Semantic watermark in IR + refuse-to-run gate | Implemented; needs IR |
| `--verify verify-watermark-survivability` | Probe whether the mark survives transforms | Research instrument |
| `--access name-gate` / `--access rename-internal` (loader) | Per-build token map / rename proven-internal names | Opt-in |
| `--licence token=FILE` (loader) | Signed Ed25519 token; payload key masked with it | Implemented; packed emitter only |
| `--licence env-only` (loader) | Require the token path from `NIXON_LICENCE`; no local-file search | Implemented; with `--licence token=FILE` |
| `--licence bootstrap-encrypted` (loader) | Encrypt the loader string table with a token-derived key | Implemented; with `--licence token=FILE` |
| `--licence salt=STRING` (loader) | Domain-separated per-customer mask | Implemented |
| `--sign-key-env VAR` | Signing key from the environment | Implemented |
| `--verify embed-proof` / `--research zk-state` / `--research remote-unlock` | Proof / ZK / remote unlock | Research-only |
| `--research dist-watermark` | Distributed watermark | Research-only |
| provenance replacement | Replaces provenance metadata rather than stripping it | No direct flag — rides the default-on counter-REA `poison` family (`--exclude rea.poison` turns it off) |

The licence token is the strongest client-side binding currently implemented:
an artefact built with `--licence token=FILE` derives its payload key from the
token's key material, so an artefact without its token decrypts to garbage.
`--licence env-only` closes the easy bypass where the token is shipped beside
the artefact: the loader reads only `NIXON_LICENCE`, not `licence.json` /
`licence.licence`. It is still a client-side check; [`LICENSING.md`](LICENSING.md)
states the three things it does not do.

---

## 7. Packaging and native backends

| Flag | What it produces | Status |
|---|---|---|
| `--package pytoc` | Cython-compiled payload | Best-effort; never fails the build |
| `--package pyinstaller` | PyInstaller spec | Best-effort |
| `--research simd-vm` | C SIMD VM (SSE on x86, scalar fallback) | Implemented; opt-in |
| `--research fhe-vm` | FHE VM | Research-only |
| `--research oram` | ORAM storage backend | Research-only |
| `--research rop` | ROP-oriented compilation | Research-only |
| `--research sgx` / `--research tee` | SGX / TEE partitioning | Research-only |
| `--package cross=win,linux,macos,linux-arm` | Cross-compilation | Best-effort; needs toolchains |
| `--research payload-dispersal` | Dispersed payload | Experimental |
| payload-in-C-header stage | Embed payload in a C header | Implemented; **on by default** — `--skip generate-payload-h` turns it off |
| `--package rust-exe=PATH` / `--package python-dll=PATH` | Embed a Rust launcher / Python DLL | Implemented; build-host inputs |

---

## 8. Flags that do not do what their names suggest

Recorded here and in [`CLI.md`](CLI.md), because the alternative is a reader
discovering it in the implementation:

| Flag | Reality |
|---|---|
| `--research temporal-keys` | **Inert.** Hashes metadata that nothing reads; its verifier proves nothing. ~24 s per build. |
| `--research crypto-binding` | **Build-time validation only.** The chain secret is not written to the artefact; nothing decrypts at run time. |
| `--transforms seed=N` / `SEED` env | Seeds structure randomisation, speculation, and CPU-port phases. It does **not** make builds byte-reproducible; thousands of values are drawn from `secrets`. |
| `--seed` | Seeds the source emitter only: with the same payload, tool version and flags the emitter output is byte-identical, but it does **not** make the packed loader reproducible, and it is not key material. |
| `--build-id` | Seeds the `--package pytoc` lowering kernel only; recorded in the manifest. Not a whole-build seed. |
| `--access lock-hwid=STR` (loader) | Registers a licence for the SHA-256 of the given HWID in the Cloudflare path and seeds the watermark. It is **not** a build-determinism seed. |
| `--pin-structure` | Pins structure, not key material; two builds differed (1,882,254 / 1,882,385 bytes). |
| `--research cfg-mutation`, `--research class-dispatch`, `--research ssa-mutation`, `--research state-isa`, `--research per-exec-recompile`, `--research self-healing` | **Metadata-only.** The phase writes a JSON config; the runtime modules were archived and no component reads it. |
| `--watermark` + `--skip irgen` (build.py) | Logs a conflict and writes an IR watermark, but the watermark string is **not** in the emitted AST artefact (`grep` count 0). |
| `--opt-level 0` | Disables the 17 ladder transforms, **not** the always-on passes. Not a copy; use `--skip obfuscate`. |
| `--access hwid-lock` without `--access hwid=...` (loader) | **Hard refusal**: the build exits with `--access hwid-lock requires --access hwid=...; refusing to ship an unlocked artefact` — it is not silently disabled. |
| `--licence token=FILE` + `--licence salt=STRING` (loader) | The token's `key_material` overrides the salt. |
| `"vm"` pass name (research generator) | **No consumer.** The legacy generator's `vm` pass set entry enabled nothing. |
| `--research code-genome` | Real but expensive: defaults to 50 generations × 30 population = 1,500 fitness evaluations; did not finish in 300 s on a three-line file. With `--research code-genome genome-generations=2 genome-population=4` it takes 2 s. |
| `--access driver-check` (loader) | Read-only enumeration of the **host's** drivers, not protection of the artefact. |

---

## 9. What is actually known about effect

| Claim | Evidence | Status |
|---|---|---|
| Lowering adds 1.46×–3.84× overhead per family | `obfuscator/lowering_DESIGN.md`; `scripts/benchmark/lowering_perf.py` | **Measured** |
| A three-line payload at O4 becomes ~15 KB | README quick start, 2026-11-10 | **Measured** |
| A maximum-security build takes ~405 s on a three-line payload | README, 2026-11-10 | **Measured** |
| Level 3 builds differed between runs until `decoys` was seeded | `research/evidence-archive.md#transform-defects-2026-11` | **Measured** |
| Opaque predicates silently returned `None` about one build in twelve | `research/paper-draft.md` §6.2 | **Measured, fixed** |
| Transform-family diversity raises identification cost | Research programme | **Negative result**: the effect was callable count |
| Symbol stripping / MBA / packing stop a capable analyst | Not measured here | **Not claimed** |

The last row matters. The repository has no measurement of these layers
against a frontier automated analyst. The research programme measures
identification cost for a specification-derived attacker on small programs;
that is a different question, and it does not license extrapolation to the full
protection stack.
