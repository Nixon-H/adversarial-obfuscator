# Limitations, Open Questions, and Future Work

**Status:** current. This document is deliberately adversarial to the project's
own claims. If a statement here conflicts with a more optimistic document, this
one is the conservative reading and should be preferred until new evidence
arrives.

Related: [`RESULTS.md`](RESULTS.md), [`BENCHMARK.md`](BENCHMARK.md),
[`research/evidence-archive.md#research-readiness-audit-2026-10-29`](research/evidence-archive.md#research-readiness-audit-2026-10-29).

---

## 1. Security limitations

### 1.1 Not unbreakable, and not close

No construction here resists a root-privileged analyst who can observe the
plaintext the CPU must execute. Every client-side control — trial expiry, HWID
binding, watermarks, integrity checks, anti-debug — is a speed bump that raises
effort and catches opportunistic tampering. It does not create a trust boundary.

The only architectural answer that holds against a capable adversary is to move
the secret and the trust decision to a server. The repository's licensing design
is explicitly "the client half" of that; it is not a replacement.

### 1.1a Built-in nx-crypto-v2 native profile is locally tested, not independently reviewed

`nx-crypto-v2` (docs/CRYPTO_ARCHITECTURE_V2.md) is the default for new native
builds with no new flag: HKDF-SHA256 + ChaCha20-Poly1305 NXAE2 envelopes,
random nonces and context AAD; native-only has no fallback and native package
keeps its existing section/fallback layer. It does not alter historical G2
NXS1 artifacts/evidence. Limits: no independent cryptographic
review; no AI-attacker benchmark for v2; pure-Python runtime is not
constant-time and is ~23x slower than NXS1 open in measured samples; pre-wipe
memory capture still found raw root/purpose key bytes in worker memory;
CPython immutable copies cannot be reliably wiped; v2 builds are intentionally
not bit-reproducible due to random nonces (fixed test vectors are provided);
the client-side key ceiling and replay/rollback separation remain. See
`docs/CRYPTO_THREAT_MODEL_V2.md` and `docs/CRYPTO_V2_MEMORY_FORENSICS.md`.

### 1.2 The client is the attacker's machine

Any key that the client must use is a key the client's owner can eventually
find. Memory scrubbing, lazy decryption, and section splitting raise the cost of
a memory dump; they do not prevent one. The threat model accepts this.

The 2026-11-26/27 OpenCode Go DeepSeek diagnostic matrix confirmed the same
boundary against the current artifacts: a customer-machine attacker with
legitimate runtime secrets extracted native payload material in one
`maximum-local / legitimate-runtime-secrets` attempt, while no full non-source
external-attacker semantic break was validated. AM-001 remains an architectural
boundary for everything executed client-side, not a defect that more client-side
obfuscation can fix. The implemented remediation is opt-in server-side split
execution for functions explicitly marked `@remote`; those implementations are
removed before native compilation and packing. A Cloudflare Python Worker target
is available for low-cost serverless deployment. Its implemented server-side
controls include customer-bound derived credentials, dual independent TOTP,
request-bound phone approval, strongly consistent replay/usage accounting,
static and dynamic revocation, fixed-window
rate limits, daily quotas, TOTP-failure throttling, verified-code-pair replay limitation, and metadata-only audit events. Those controls
limit oracle abuse and customer credential blast radius, but they do not create
host attestation. For customers with an enrolled approval device, typed-code
capture and request-independent piggybacking are fixed because no copyable
secret transits the customer machine and each approval signature binds exactly
one displayed request. What remains is weaker but nonzero: malware can spam
visible approval requests, a user can be deceived into approving a malicious
operation, approval proves enrolled-phone-key possession rather than host
integrity, and unmarked plaintext logic remains extractable. Cloudflare also
remains trusted infrastructure. See
`../re-bench/ABSOLUTE_MAXIMUM_REPORTS_ARCHIVE.md` (sections
`ABSOLUTE_MAXIMUM_AM001_ARCHITECTURAL_DECISION_20261127`,
`ABSOLUTE_MAXIMUM_AM001_REMOTE_SPLIT_VALIDATION_20261127`,
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_TOTP_VALIDATION_20261127`,
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_HARDENING_VALIDATION_20261127`,
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_APPROVAL_VALIDATION_20261127`).

### 1.3 Build-host trust

The build host is trusted. An attacker who can set the operator's build
arguments can make the artefact contain an arbitrary file. This is inside the
threat model and is not defended against.

### 1.4 Root and local admin

Out of scope by construction. No detector can run above its attacker.

### 1.5 Inert and build-time-only controls

`--research temporal-keys` is inert: it produces metadata nothing reads.
`--research crypto-binding`
is build-time validation only: nothing decrypts at run time. Seeding is
`--seed N`/`NX_BUILD_SEED` (the `--transforms seed=N` spelling no longer
exists), which does make builds byte-reproducible end to end. These are
documented in [`TRANSFORMS.md`](TRANSFORMS.md) §8 so a reader does not trust
them by name.

### 1.6 Only bounded attack measurements exist

The repository carries two bounded adversarial records: the November
maximum-loader probe (deterministic string/identifier probes, one no-tool LLM
pass, one full-tool Kern Qwen run) in
[`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §7 and the layer benchmark, and
the December **Campaign G2** adversarial benchmark (102 primary lane
executions across 82 scenarios, plus a separate five-lane stage-3 wave; model
lane `opencode-go/deepseek-v4.1-flash`, tool-budgeted). G2 found one confirmed
construction weakness (F-1 provenance pin), remediated in three stages and
rebenchmarked to dead. Validity accounting is strict: all 102 primary records
are schema-valid, 99 harness-valid, 76 baseline records lack the live chain
endpoint, and 3 are timeout-marked; under the primary dynamic-required endpoint
policy 65 lanes are scorable (37 excluded: 34 endpoint-required-missing + 3
timeout), with 45 scorable source-free attack lanes at zero exact-secret
recoveries and zero hidden-vector passes. Endpoint-policy sensitivity is also
reported: dynamic-allowed A = 48/33, dynamic-required B = 65/45, observed
execution attempt C = 77/58 (scorable/source-free), all with zero source-free
exact recoveries or hidden-vector passes. Every exact recovery or passing
reconstruction in the primary aggregate is from a source-granted or control
lane; the baseline F-1 L6 lane is
timeout-marked and endpoint-invalid and is adjudicated from its event record
plus operator-side reproduction. Configured build seed reuse (13 local records,
value withheld) and the `build-observer-supplychain` grant are disclosed as
benchmark limitations; no obfuscator-source-plus-seed lane was measured.
Neither record is a frontier study or a universal resistance proof: they are
single-model, budget-bounded, operator-reproduced (not independent), and the
G2 reopening covers decisive lanes rather than a full 82-scenario rerun. The
measured `absolute-native-only` profile uses the custom NXS1 keyed stream
envelope (SHA-256 counter-mode XOR with a digest-derived nonce), which has no
authentication tag/MAC and is malleable; it is a packing/confidentiality
transform, not an AEAD, and the artifact-core ChaCha20-Poly1305 path is
inactive in this profile. Independent cryptographic review of NXS1, the key
derivation, and the inactive AEAD has not been performed. Scenario endpoint
classifications were single-operator and not blinded/frozen before outcomes;
a matched unprotected-artifact control was not run; and 2 of 12 historical
build-seed audit records lack recorded artifact hashes (marked
recomputation-only). The honest boundary remains — a legitimate holder of all
runtime secrets can reverse engineer a locally executed payload (key holder
plus executable code); obfuscation/gates do not prevent that. See
[`BENCHMARK-HISTORY.md`](BENCHMARK-HISTORY.md) §8 and
[`PROJECT_CHANGE_LOG.md`](PROJECT_CHANGE_LOG.md). Extrapolating any of this to
"the product resists LLM-assisted reversing" is unsupported.

---


### 1.3 Round-5 measured findings (2026-12-02)

Adversarial revalidation on a fresh maximum artifact measured these concrete
weaknesses, all inside the client-side-softness doctrine of §1.1–1.2:

- **HWID node-lock is bypassable by the licensed customer**: the artifact embeds
  the licensed fingerprint in cleartext (`_NX_TRIAL_HWID_HINT`), and every
  dynamic fingerprint input (hostname, machine-id, first-sorted MAC, platform)
  is spoofable *unprivileged* via `unshare`+bind-mount namespaces. End-to-end
  unlock on spoofed inputs was demonstrated. The lock still stops naive
  redistribution to casual foreign hosts; it does not stop a customer who reads
  their own artifact.
- **Unsigned artifacts are statically re-stampable**: the self-check HMAC key
  ships in the artifact, so the merkle+HMAC layer is recomputable after
  arbitrary edits, and blanked provenance slots self-disable the signature
  check ("unsigned must run"). Provenance signing (`NIXON_ARTEFACT_SIGN_KEY`)
  is the designed boundary against this — builds that omit it have no effective
  tamper-evidence. Kill-switch and licence excision were demonstrated on
  unsigned copies.
- **HWID-hint analysis refinement (post-round-5 audit)**: `_NX_TRIAL_HWID_HINT`
  is a dead write — no runtime consumer exists; the trial gate receives the
  same fingerprint as an inline literal at the `_nx_trial_gate(<hwid>)` call
  site, so removing the hint would not reduce exposure. The leak is inherent
  to offline comparison gates: the expected value must ship in the artifact.
  The trial key itself is also embedded, so trial-token forging is possible
  by design posture — the gate is a documented speed bump, not a boundary.
  The real host binding is the hwid-LOCK (payload sealed under a
  fingerprint-derived key), whose ceiling is the input-spoofing demonstration
  above. A genuine incremental hardening exists — compare a HASH of the
  fingerprint rather than the literal, so the artifact no longer reveals the
  target value — recorded here as an evaluated option, not implemented in
  this programme. <!-- hint-analysis refinement -->
- **The operator shard remains the sole real anchor**: in the same campaign,
  all embedded key material (including all three Shamir shares) was recovered
  statically and 530 candidate derivation inputs were tried — zero payload
  recovery. Every client-side control except the shard funnel was bypassed;
  nothing past the shard boundary was.
- **Carrier parity gap**: `func_transform` and `reflection` transforms apply
  only to the bytecode fallback carrier; they are disabled in native-compiled
  builds because their dynamic constructs do not compile faithfully under
  Cython. Native-mode artifacts are therefore missing two transform families
  (documented in `docs/NATIVE_PARITY.md` §3).

## 2. Research limitations

These are the paper's own limits (§7) plus the readiness audit's findings.

### 2.1 Corpus

Seventeen internal tasks by one author, plus five external sources gated for
execution. The external sources validate that artefacts run; they do not
provide independent specifications. Six tasks were specified blind, covering
six of twenty-three tasks, and only two of those are load-bearing.

Twelve-plus projects specified independently would be a corpus. Six tasks are a
check.

The tasks are also small: mostly 37–51 lines, 3–4 functions, 4–8 total vectors.
That is a pilot corpus. It cannot support a claim about Python packages at
scale.

### 2.2 Single author

All 38 properties and most specifications are the paper's author's. The blind
specification mitigates this; it does not remove it. Four reviews of the paper
happened, all by the same author — that is not external review.

### 2.3 Probes are not effort

Probe count is a resolution unit. No human has been timed. The study does not
claim a probe-to-minutes mapping. A result in probes says nothing about how long
an analyst would take.

### 2.4 Identification is not comprehension

Nothing here measures whether an analyst could explain, repair, or reuse a
recovered function. Identification is the narrowest interesting outcome.

### 2.5 Three families

Two families were shown equally hard. Unequal families differ for reasons of
strength rather than variation — a confound intrinsic to any comparison that
crosses strengths. The design cannot separate "this family is stronger" from
"this family is more diverse."

### 2.6 The instrument cannot answer the original question as posed

A specification-derived property set is semantic, so it is blind to a
semantics-preserving transform — but it is sensitive to structure, because
families insert different numbers of callables. The benchmark conflated the two.
That is the paper's actual finding, and it is also a limitation: the instrument
cannot measure a pure diversity effect.

### 2.7 The H0–H5 pilot is not evidence

The pilot's arm selection did not rotate pass sets, its arms were confounded by
transform defaults, and its static attack used clean-source knowledge and known
vectors. It is preserved as a record, not cited as a result.

### 2.8 The diversity metrics are not validated

The programme's source-shape metrics (AST feature counts, source n-grams,
"IR similarity") are descriptive proxies. They were not validated against CFG,
bytecode, or attack outcomes. The readiness audit flags the names as
misleading: `S_cfg` measured candidate recovery, not CFG recovery;
`compute_bytecode_similarity` read source bytes, not bytecode.

### 2.9 The synthesis planner is not calibrated

`scripts/synthesis/costs.py` assigns hand-written security gains and overheads.
They are not fitted to measured attack outcomes. The planner cannot support a
claim of empirically optimal protection selection.

### 2.10 The const-split result is narrow

Three builds per arm per program; the endpoint is literal search in CPython
`co_consts`, not algebraic or value recovery. "No transfer resistance" is
scoped to that instrument.

### 2.11 The build spread is not reproducible from the repository

The paper reports eight build sizes and a 17.9% spread, but gives no seed set or
command. The arithmetic is right; the measurement is a reported observation, not
a reproduced table. This was flagged in the final review and remains open.

### 2.12 Novelty is bounded, not established

The screen is eight queries over two sessions, fifteen sources. It supports a
bounded statement. It does not support "first", "to our knowledge", or priority.
OFCI is close on the outcome; CoDiver is close on the framing.

---

## 3. Implementation limitations

| Limitation | Consequence | Status |
|---|---|---|
| **Open defect: cross-module exports** | A module with public functions and no `__all__` can be obfuscated into something its own package cannot import, silently | A caller-side scan (`obfuscator/cross_module.py`) fixes it for callers that supply it; the default path does not |
| **`urllib3` and `requests` un-gated** | The two largest external sources cannot be gated until the export question is settled | Blocked by design, not packaging |
| **Packed-loader builds are byte-reproducible only under an opt-in seed** | Resolved 2026-12-10: under `NX_BUILD_SEED` the packed loader is byte-identical end to end (pinned in `tests/test_section_split_cli.py`); unseeded builds keep full per-build variation by design. The reproducibility seed is keying material and must never be published or reused across customers | [`SEED_ARCHITECTURE.md`](SEED_ARCHITECTURE.md) 2026-12-10 amendment; [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) §6.2 |
| **Trial/HWID gates did not reach the standard packed-loader artefact** | **Closed at the validation head:** the enforcement matrix proves the expired-trial twin refuses (exit 137, no output) and the wrong-geofence twin likewise in the standard packed-loader artefact; HWID-lock integration tests pass on the real artefact path (`tests/test_hwid_lock_integration.py`). Historic `--trial`/`--hwid` spellings were retired; the live input is `--access`. | Closure artifact §3.1; `docs/README.md` gap 8 |
| **Six research names are metadata-only** | `--research cfg-mutation`, `--research class-dispatch`, `--research ssa-mutation`, `--research state-isa`, `--research per-exec-recompile`, `--research self-healing` (and the advanced-protection variant pool) write JSON that no runtime component reads | Rust modules archived; consumer trace in [`SECURITY_FEATURES.md`](SECURITY_FEATURES.md) |
| **Artefact size is not stable** | Same config, 25 layers: 1.46–8.25 MB across runs; size cannot rank configurations | [`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §2.2 |
| **Maximum flags can time out** | The maximum-flags build with 100 layers did not finish in 600 s | [`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §6 |
| **Lowered artefacts need the shim** | lowering output requires `obfuscator/lowering_shim.py` on `PYTHONPATH` | Documented; the default build does not |
| **`--package pytoc` / `--package pyinstaller` are best-effort** | They never fail the build; a missing toolchain silently produces a pure-Python artefact | Documented |
| **Native backends need toolchains** | `cargo`, `gcc`, `llc`; a full build is minutes, not seconds | Documented |
| **Platform coverage** | Linux x86_64 is primary; ARM64, Windows, and macOS are partial | [`PLATFORMS.md`](PLATFORMS.md) |
| **Python 3.10–3.14** | Older and newer versions unsupported | `obfuscator/nyser.py`, `py_matrix.py` |
| **Kill primitives can destroy work** | A false positive can delete the operator's artefact | Mitigated by default posture; opt-in strict mode restores destructive behaviour |
| **Temporal-redundancy self-destruct never ran** | `execute_redundant` has no call sites; the "hardware fault" response is dead code in both modes | Recorded in `research/evidence-archive.md#transform-defects-2026-11`; either wire it soundly or delete it |
| **Many flags are accepted but not isolated** | historical pre-excision framing: the 273-flag surface no longer exists; the live catalogue is 17 entries with exactly 7 non-excluded isolatable flags, all green on ubuntu ladder lanes at the validation head | Resolved by the 2026-12 excision; ladder lanes carry the isolation evidence |

---

## 4. Documentation limitations

| Gap | Why it is open |
|---|---|
| Per-round research documents are snapshots | Counts in `HANDOFF.md` and old round reports reflect their round, not `master` |
| Sealed reports are outside the repository | They exist in the author's workspace; not committed |
| Campaign G2 raw evidence and full report are outside the repository | Live under `/home/nixon/absmax-bench-g2/`; the repository records the summary, verdicts, feature status and closure in `PROJECT_CHANGE_LOG.md`, `BENCHMARK-HISTORY.md` and `CHANGELOG.md` |
| The paper's build-spread measurement lacks a command | See §2.11 |
| No independent reproduction of the full suite on another machine | The suite is large and host-specific in places; CI covers 3.10–3.14 on Linux |

---

## 5. Open questions

Ordered by what would most change the conclusions:

1. **Does an adaptive attacker recover what a frozen one misses?**
   The next experiment: frozen transfer, adaptive recovery under a fixed budget,
   and cold start, with a pre-registered equivalence bound. This is the
   question the current paper cannot answer.

2. **Do the results hold on a project-held-out corpus?**
   Real packages, split at project level so functions from one project cannot
   leak between calibration and evaluation. The current corpus is too small and
   too self-referential.

3. **Does the instrument track human effort?**
   A timed analyst study with a protocol, not a script. Needed before any claim
   about analyst cost.

4. **Can independent authors write specifications that reproduce the result?**
   Twelve-plus projects, specified blind, by people who have not read the
   paper. This is the only way to remove the single-author limitation.

5. **Do source/bytecode/CFG distances predict attack outcomes?**
   Requires validated metrics, not source-shape proxies, and positive/negative
   controls.

6. **Does the full protection stack behave like the research path?**
   The benchmark studies a source-level research generator, not the packed
   loader with counter-REA, section splitting, and native backends.

7. **Which controls survive a frontier automated analyst?**
   Only the bounded probe in [`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §7
   exists. The honest position is that the counter-REA and deception layers are
   implemented hypotheses, not evaluated defences.

---

## 6. What would falsify the current conclusions

Stated so the claims are testable:

| Current claim | What would falsify it |
|---|---|
| The family effect is the callable-count gap | A matched-count experiment on a new corpus showing a non-zero difference |
| Module size raises probe cost | A task where adding a candidate does not add a probe, replicated across tasks |
| The property set has no semantic channel | A semantics-preserving transform that changes probe count at matched callable count |
| The H0–H5 pilot is invalid as evidence | A corrected run with explicit arm indices and an oracle-free attacker reproducing T=1.00 |
| Const-split has no transfer resistance | A cross-arm delta below its matched same-arm control on a new corpus |

A negative result that survives these tests is still a result. The programme's
standing rule is that a claim gets a check, and the check must be able to fail.

---

## 7. What not to do next

- **Do not add another obfuscation layer** before the adaptive experiment is
  run. More layers do not answer the question.
- **Do not claim the entropy/reproducibility work is a security contribution.**
  Deterministic seeds are engineering infrastructure; other obfuscators do it.
- **Do not reinterpret a frozen-template failure as attack resistance.** The
  readiness audit is explicit about this.
- **Do not quote a green suite from an earlier round as current.** Read the live
  count.
- **Do not add test skips to make the suite green.** Fix the claim or withdraw
  it.


## Anti-dump residual limitations (2026-12-01)

- The anti-dump guarantee covers unprivileged parent-process
  `/proc/<pid>/mem` inspection on Linux. It does not cover root /
  CAP_SYS_PTRACE, debugger-controlled execution, or erasure of plaintext in
  CPython (no erasure guarantee exists).
- On macOS the kill-unit cascade does not arm (no prctl): descendants can be
  orphaned if the artefact pid is killed — an availability-semantics
  limitation only; plaintext remains protected because the confidentiality
  channel does not exist on that platform.
- On Windows only in-process enforcement applies.
- Stage-0 remains momentarily dumpable during interpreter startup by
  construction — it never holds plaintext, only the ciphertext the artefact
  file itself contains.
Reference: `docs/SECURITY_FEATURES.md` §3.3a/§3.3b.

## Windows platform bring-up chain (2026-12-02, resolved)

The cross-platform execution matrix surfaced a cascade of Windows defects,
each masked by the one before it — compile success had hidden the fact that
no protected artifact had ever executed on Windows:

1. **startup encoding** (above) — pipeline died before any output.
2. **decode-side sibling** — subprocess `text=True` locale-default decoding
   crashed reader threads on UTF-8 child output; 22 product-side sites
   hardened with explicit `encoding="utf-8", errors="replace"`.
3. **loader blob detection** — fixed-length slice equality against magic
   constants could never match PE's two-byte `MZ`; every Windows native blob
   was rejected before import, fail-closed exit 78. Fixed with prefix
   matching; verified by end-to-end runner execution.
4. **enforcement parity** — `nx_apply_protections` is a documented no-op on
   Windows (no dumpable/core-dump equivalent exists); in-process enforcement
   only, per the table above. Not a regression — a platform truth.

Historical note: pre-fix Windows artifacts were not "weakly protected" —
they were fail-closed non-functional, the safe direction. No operator ever
received a silently-degraded Windows artifact; they received nothing.

## Windows console encoding defect (fixed 2026-12-02)

Pre-existing platform defect surfaced by the cross-platform execution
matrix: on a cp1252 Windows console the startup banner's box-drawing
characters raised UnicodeEncodeError inside print(), killing every
invocation — even `version` — with rc=1 and empty output. The portable CI
never hit it because build_on_platform.py force-sets PYTHONIOENCODING=utf-8,
masking what a real operator's console would do. Fixed by reconfiguring
stdout/stderr to UTF-8 with errors=replace at the top of main() before any
output; no encoding can now terminate the process. Evidence: exec-test
windows-x86_64 job logs, run 46911976097.
