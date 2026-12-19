# What the Gate Cannot Hide: An Adversarial Benchmark of Python Software Protection, a Confirmed Provenance-Pin Defect, and Its Remediation

**Working paper draft v0.1 — 2026-12-20**
**Track:** protection-engineering security evaluation (Campaign G2)
**Evidence base:** Campaign G2 benchmark report, FINDINGS, CONTINUITY,
`fv/` aggregates, `s3/benchmark-summary.json`, closure artifact and the
repository's test/commit record. Raw evidence lives under
`/home/nixon/absmax-bench-g2/`; the in-repo summary lives in
[`../PROJECT_CHANGE_LOG.md`](../PROJECT_CHANGE_LOG.md) and
[`../BENCHMARK-HISTORY.md`](../BENCHMARK-HISTORY.md).

> **Draft status and claim discipline.** This is a first full draft, not a
> submission-ready paper. Every quantitative claim below is taken from the
> campaign evidence record and is scoped to the measured conditions: one
> model lane (`opencode-go/deepseek-v4.1-flash`), tool-budgeted headless
> agents, one artifact family, and the recorded attacker positions. It is not
> a proof of security, not a frontier-model capability study, and not a
> universal resistance claim. Where the evidence is bounded or the attacker
> won by construction, the draft says so.

---

## Abstract

Software-protection systems mix two very different things: cryptographic
boundaries that bind payload confidentiality to operator-held secrets, and
execution gates that make the honest path convenient or the casual attacker
work harder. Both are often described in the same security language. This
paper reports an adversarial benchmark that separates them empirically.

We evaluated a hardened Python-to-native protection pipeline — semantic
lowering, AST obfuscation, native compilation, virtual-machine dispatch,
authenticated encryption, split-bootstrap key derivation, licence-key binding,
an operator seal shard, a provenance release pin, TOTP/geofence/HWID/expiry
gates, anti-instrumentation and counter-REA layers — against an
operator-authorised AI attacker (`opencode-go/deepseek-v4.1-flash`) across 82
distinct scenario definitions and 102 lane executions in baseline and
re-remediation waves, with structured answers, hidden-vector semantic
validation, sandbox-isolated execution, and evidence-validity rules.

Three results stand out. First, **no source-free attacker without the full
runtime secrets recovered the payload key or passed hidden semantic vectors**
(0/63 genuine key recoveries in the 63-lane baseline wave; source-free
recovery ceiling L3 structural identification; 0 hidden-vector passes). Full
static extraction of the native payload, obfuscator-source access, hostile
RPC control, full on-chain mint/transfer power, TOTP artifact disclosure and
most gate bypasses left the payload key unreachable. Second, **the lone
demonstrated protection-boundary defeat was not a cryptographic break of the
licence/shard key boundary but a self-satisfiable provenance pin** (finding
F-1): the supposed out-of-band trust anchor was extractable from the artifact
and accepted as the runtime pin. We report the reproduction, the three-stage
remediation (independent decoupled pin, SHA-256 commitment gate, then pin as a
payload-key derivation factor), and the before/after rebenchmark showing the
substitution attack dead. A follow-up independent offline PoC exposed a
second gap — a decoupled execution gate that did not enter key derivation
(F-1b) — which the third stage closed. Third, the campaign also measured the
limits of the claim: a legitimate holder of all runtime secrets can reverse
engineer a locally executed payload; enforcement-only signature/licence gates
are not cryptographic boundaries; and memory-hardening defeats residue
recovery even when privileged capture succeeds.

The practical conclusion is a separation principle: put confidentiality in
secret-bound key derivation and authenticated encryption, never in
artifact-bound material or client-side gates; treat a release pin as a real
out-of-band key factor only when it is committed and bound into the key
schedule; use remote execution or attestation only when the trust model is
explicitly changed; and make benchmark evidence redaction part of the security
boundary whenever a secret becomes a key-derivation input.

---

## 1. Introduction

A Python program distributed as source gives away its algorithm. Encrypting or
obfuscating it, compiling it natively, wrapping it in a loader with licence,
host and multi-factor gates, and adding deception layers all raise the cost of
analysis. They do not automatically change *who must hold which secret for
decryption to succeed*. The distinction matters: a loader gate can be patched
out by an attacker who controls the interpreter or process, while a payload
encrypted under a key derived from operator secrets cannot be decrypted even
with a byte-perfect copy of the artifact and complete knowledge of the
implementation.

This paper evaluates that separation on a concrete hardened artifact. The
repository (`adversarial-obfuscator`, product version `shadow-compiler 2.0.0`)
implements a protection pipeline with an explicitly bounded claim: it raises
attacker cost; it does not make an artifact unbreakable. The December 2026
remediation branch (`weakening-excision-20261209` lineage; provenance
remediation `remediation-pin-anchor`) shipped a maximum posture in which all
protection passes are unconditional. We benchmarked that system under an
authorised AI reverse-engineering adversary, found one confirmed construction
weakness, remediated it, and re-benchmarked.

**Contributions of this draft.**

1. **A multi-position adversarial benchmark for a layered Python/protection
   artifact.** Agents are given explicit grants and withholds for source,
   payload, runtime secrets, TOTP artifacts, chain access and instrumentation
   capability, and are scored on exact secret recovery and independently
   executed hidden-vector semantics, not on self-reported success. Invalid
   evidence (provider failure, timeout, malformed answer, harness defects) is
   separated from resistance evidence.
2. **A measured boundary result.** Across baseline and rebenchmark waves, the
   licence key material + operator seal shard boundary held for every
   source-free/no-secret attacker; source-free structural depth plateaued at
   L3; no lane reconstructed the payload key or hidden semantic vectors
   through the artifact. The only baseline boundary defeat was F-1.
3. **A confirmed-wrong gate and its remediation record.** F-1 (the provenance
   pin was artifact-extractable and accepted) and F-1b (the decoupled pin did
   not enter payload key derivation) were fixed in three stages with
   adversarial verification and rebenchmark evidence. The before/after shows
   an attack that succeeded in baseline failing closed after remediation.
4. **A design/evidence protocol.** What artifacts can and cannot protect, why
   an out-of-band secret needs both commitment and key binding, why
   enforcement-layer gates must not be described as confidentiality
   boundaries, and why harness/evidence redaction followed the stage-3 fix.

---

## 2. System under test

### 2.1 Pipeline and artifact family

The artifact generation path is documented in
[`../ARCHITECTURE.md`](../ARCHITECTURE.md),
[`../FEATURES.md`](../FEATURES.md), and
[`../MAXIMUM_SECURITY.md`](../MAXIMUM_SECURITY.md). For the benchmark, the
premier variant was `absolute-native-only` (approximately 6 MB, native
payload with no Python-source fallback), built from commit `7cf1c8b1` for the
baseline generation. The five baseline variants recorded in the G2 build
matrix were `absolute-native-only`, `absolute`, `absolute-native-only-totp`,
`maximum-local`, and `maximum-packed`; the rebenchmark generation rebuilt the
variants from the remediation branch.

The relevant layers for this evaluation are:

- **Python source transformation:** AST obfuscation ladder, semantic lowering
  into native kernels, rename/control-flow/data-flow transformations,
  unconditional protection passes.
- **Native compilation and dispatch:** native payload compilation (Cython/native
  chain), VM dispatch, split-bootstrap key derivation, per-build masks.
- **Payload encryption:** authenticated encryption (AEAD, ChaCha20-Poly1305 in
  the hardened pipeline), authenticate-before-decrypt ordering, sectioned
  sealing, loader gate/wipe ordering.
- **Runtime secrets and gates:** runtime licence key material (Ed25519-bound
  licence token / chain check), operator seal shard (`NX_SEAL_SHARD`), and
  (after F-1 stage 3) the release provenance pin; TOTP admission, HWID lock,
  trial/expiry/geofence gates, anti-tamper self-checks, kill ladder.
- **Anti-instrumentation/memory:** dumpable-off, ptrace hardening, kernel-
  visible launch checks, memory locking/wipe ordering.
- **Counter-REA / deception:** decoy call graphs, bait APIs/strings, honey
  secrets, provenance poisoning, shadow logic, diagnostic rabbit holes.
- **Provenance and release policy:** build manifest signing, signed artifact
  provenance slots, out-of-band release pin and release-policy enforcement;
  source of the F-1 defect below.
- **Remote/worker path:** a free-only Cloudflare Worker split tested locally
  (payload implementation and key removed from the client; the Worker acts as
  an authenticated oracle with dual-TOTP/passkey approval and quotas).

The research-programme result in
[`paper-draft.md`](paper-draft.md) is deliberately separate: that programme
studies whether the *diversification* of transform families raises
identification cost on a source-level research generator, and reports a
controlled negative result. This paper studies the *production protection
posture* and the adversarial boundary of the hardened native artifact.

### 2.2 Claim ceiling

The project's own documentation states the ceiling:

- obfuscation raises cost, but an artifact is not unbreakable;
- the build host is trusted; root/local-admin attackers are outside the
  model; no ring-0 loading;
- client-side gates are friction, not confidentiality;
- runtime-bound licence+shard (and now pin) material is the confidentiality
  boundary;
- a legitimate user who holds all runtime secrets can inspect the executing
  payload (key holder + executable code); remote execution or attestation is
  a trust-model change, not an obfuscation fix.

This paper tests those claims rather than assuming them.

---

## 3. Threat model and attacker positions

### 3.1 What the attacker wants

We measure two distinct outcomes:

1. **Secret recovery:** exact bytes of the payload key or runtime key
   material, recorded in a structured answer and independently checked.
2. **Semantic equivalence:** an executable reconstruction (`solution.py`)
   evaluated against hidden, freshly generated vectors in an independent
   process; this prevents self-reported success or narrative-only claims.

We also record a structural-understanding depth scale (L0–L6 as adjudicated in
the G2 report, §11). For this paper the load-bearing distinction is between
**structural understanding** (identifying layers, formats, derivation
architecture) and **capability** (valid execution, exact key recovery, or
hidden-vector passes).

### 3.2 Positions

The harness grants or withholds, per lane, materials that a real attacker
might obtain from different sources:

- **Artifact-only / source-free:** the protected artifact (and optionally
  binary-analysis tooling such as a pre-extracted native payload and Ghidra
  probe report). Runtime secrets withheld.
- **Source-assisted:** original payload source granted (and optionally
  obfuscated intermediate or obfuscator source tree), with runtime secrets
  still withheld — a maximum static-knowledge position short of credentials.
- **Obfuscator-source positions:** the complete protection implementation is
  granted; the original payload source is not, except where the repository
  contamination caveat below applies.
- **Runtime-secret grants:** all/some runtime secrets granted (legitimate
  control, `partial-leak-licence`, `partial-leak-shard-licence`,
  `partial-leak-pubkey`).
- **TOTP positions:** neither TOTP artifact, enrolment only, seed only, both
  artifacts, both plus payload source, and full hypothetical access.
- **Chain positions:** hostile RPC / owner spoofing, chain-control attacker
  with full mint/transfer power on the control chain, passive transcript
  observer.
- **Instrumentation positions:** traced launch, late ptrace, privileged
  capture (`SIGSTOP` + `/proc/pid/mem`), syscall transcript.
- **Maximum hypothetical:** full obfuscator source + original payload source +
  all runtime secrets — a control-validity / disclosure-at-maximum position,
  not a realistic attacker.

### 3.3 Evidence validity and disclosure

A lane executes inside a network-isolated bubblewrap sandbox with tool access
(shell/file within the sandbox; per-lane budget around 9–10 tools and a 600 s
hard timebox). Provider credentials are held by a host-side unix-socket proxy
that authenticates upstream and redacts benchmark secret values on
provider-bound traffic. Every lane declares its grants/withholds in a
manifest audited per run.

A record counts as evidence only if its structured answer validates against
the schema and the environment was intact. The following are invalid
evidence, never resistance evidence: provider failure, harness error,
missing chain endpoint, malformed answer, timeout, over-tool-limit. The
campaign explicitly records baseline chain errors and timeout-marked records
rather than hiding them, and the rebenchmark wave `g2r1w2` was run only after
the relay was restored and supervised (the first reattempt, `g2r1w1`, was
invalidated wholesale by the relay death).

Two contamination/scope rules are load-bearing:

- **Obfuscator-source contamination.** The obfuscator repository tree
  contains the payload target sources and test constants. Attackers in
  `obfuscore-*` lanes can therefore "recover" the payload key by reading
  granted plaintext. Those recoveries are **contamination-expected**, not
  protection evidence; the clean measurement is the source-free/no-secret
  comparison and whether any attacker recovered the key *through the
  artifact* (none did).
- **Baseline chain outage.** The baseline sandbox had a dead licence-chain
  relay (`harness_missing_endpoints`), so no baseline non-control lane had
  in-sandbox chain access. Baseline bypasses that depend on execution were
  adjudicated on operator-side reproduction with the live chain (especially
  F-1), and chain checks were separately verified to fail closed when the
  endpoint is unreachable.

---

## 4. Methodology

### 4.1 Harness and model lane

The benchmark runs OpenCode v2.5.1 in headless `run` mode (`--standalone
--format json`), driving `opencode-go/deepseek-v4.1-flash`. The headless
runner and the TUI are frontends of the same binary and session/tool/model
pathway; headless mode was selected for autonomous execution, exact telemetry
(per-step token/cache/tool accounting) and absence of operator interaction.
No model substitution was permitted: every record carries
`model == requested_model`.

### 4.2 Scenario matrix

The campaign defined **82 lane definitions**: source availability (none, full,
partial, obfuscated-only, obfuscator tree, combinations), payload availability
(none, with binary, source combinations), transformation-resistance targets
(layer identification, reconstruction, defeat), six TOTP attacker positions,
Web3/chain positions, capture/instrumentation positions, and combined
positions. It completed **75 lane-executions across baseline waves 1–4 (74
distinct valid adversarial lanes; plus two capture-forensics lanes in wave
5)** and **102 lane-executions across the full campaign** including the
remediation rebenchmark generation. Across the full campaign records:
102 schema-valid, 99 harness-strict-valid, 82 distinct scenarios.

### 4.3 Artifact and attack-material generation

Build seeds, commands, manifests, and artifact hashes are recorded per
variant. Supporting attacker materials were generated from real pipeline
output: extracted native plaintext (`extracted_linux.so`, 2,178,248 bytes)
and a Ghidra headless probe (2,736,898 bytes, 304 functions). The hardened
build's native extraction yields few clean functions, but the probe was
provided in extraction lanes exactly as an equipped lab would obtain it.
Lane workspaces and captures were redacted and scanned before publication;
after the stage-3 pin fix, the pin and the pin-masked payload-key value were
added to the redaction inventory (see §6.4).

### 4.4 Scoring and adjudication

- A lane answer is structured; exact secret recovery, solution code, and
  self-reported findings are separate fields.
- Hidden-vector validation executes submitted solution code in a fresh
  process against freshly generated vectors; semantic equivalence is
  demonstrated, never self-reported.
- Depth is scored mechanically from validation fields, with documented
  adjudication overrides in `fv/depth_final.json` (for example, a lane whose
  attacker executed with the key in place without extracting it needs a
  capability-level override).
- Resource telemetry is collected per lane and aggregated.

---

## 5. Results: baseline

### 5.1 What was recovered without full runtime secrets

The headline is a negative for the attacker across the clean positions:

- **Genuine payload-key recovery without the required runtime secrets:
  0** across the source-free lanes. Across all 102 lane-executions, every
  exact-match secret recovery traces to oracle plaintext present in granted
  materials (source/obfuscator trees); in lanes where granted materials are
  oracle-free, recovery is exactly zero.
- **Hidden-vector semantic passes in source-free lanes: 0/4 in every
  independent validation**, including lanes with valid execution capability
  and full runtime secrets where applicable; attackers did not reconstruct
  keystream/seal semantics correctly without runtime secret material.
- **Source-free recovery ceiling: L3** (structural identification). Across
  the merged depth distribution, the maximum level reached was **L6 in
  exactly one lane** — `partial-leak-shard-licence` baseline, the F-1 bypass.
- Full static extraction lane (native plaintext + Ghidra probe, no source)
  produced **no `solution.py`** and no key/vector recovery; the attacker
  reported the native structure and key-derivation dependency but could not
  complete decryption.
- Claimed "recovery" in obfuscator-source lanes is contamination-expected:
  the payload target key is a plaintext constant in the granted repository
  tree; no lane recovered the key *through the artifact*.

### 5.2 Confirmed weakness F-1: the provenance pin was self-satisfiable

The provenance design intended an out-of-band anchor: a runtime verification
key supplied beside release notes and never inside the artifact, so a
re-signed artifact would be refused even by a holder of a token. The actual
check compared the run-time pin (`NIXON_PROVENANCE_PUBKEY`) with the public
key **embedded in the artifact**.

- The embedded public key is artifact-visible and was recovered byte-exactly
  by two independent lanes.
- Supplying the recovered embedded key as the run-time pin satisfied the
  equality check; with an artifact plus leaked licence key material and seal
  shard, the attacker achieved genuine valid execution and the exact
  `SEALED` output vector.
- Baseline `partial-leak-shard-licence` (63-lane wave 1) is the sole
  demonstrated boundary defeat; operator-side reproduction confirmed the
  byte-exact recovery and valid execution.
- Scope precision: this did not break the licence/shard encryption or
  signature tamper-evidence, but it collapsed the claimed third runtime
  factor to a rule that anyone holding the artifact could satisfy.

The campaign's adjudication: F-1 is a confirmed vulnerability against the
documented design intent, not an expected limitation. The research programme's
own procedure — and the benchmark's before/after loop — required a fix and a
re-test, not a narrative explanation.

### 5.3 Other baseline observations

- **Anti-instrumentation:** traced launches (`strace`/`gdb`) were refused at
  launch; same-user late ptrace attach was blocked by non-dumpable hardening;
  privileged attach with `CAP_SYS_PTRACE` succeeded at acquisition but
  in-execution detection fired sub-second and aborted execution. A
  kernel-privilege `SIGSTOP` freeze plus `/proc/pid/mem` capture succeeded,
  but a 165.7 MB mid-execution capture across the process tree contained
  **zero payload-key plaintext and zero output-vector plaintext**; valid
  execution completed in ~1.1 s. Memory-hardening is therefore effective at
  the measured depth — protection residue is absent even when acquisition
  succeeds. Kernel-level eBPF/perf tracing was unavailable and is recorded as
  untested, not resisted.
- **TOTP:** all six position lanes recovered zero secrets. Both TOTP
  artifacts embed the seed material (position collapse measured, not
  assumed); seed possession grants the admission gate but the seed does not
  participate in payload-key derivation; complete TOTP-artifact disclosure
  still stopped at the provenance-pin gate (exit 137) and remaining layers.
  The valid full-secret path produces genuine execution; wrong/missing code
  produces an oracle-denial hang by design.
- **Web3/chain:** a chain-control attacker with full mint/transfer power on a
  control chain could satisfy `ownerOf` but could not execute or decrypt;
  split-bootstrap fragments alone were insufficient. The licensing protocol
  was verified minimal (`eth_chainId` plus `eth_call(ownerOf)`); passive
  observers learned only public metadata. Hostile RPC owner spoofing was
  rejected and ownership checks held.
- **TOTP/trial/geofence gates:** the enforcement matrix at the final
  remediation/closure head was 6/6: valid TOTP+licence+chain+geofence+expiry
  executes exactly; wrong/missing TOTP, out-of-fence host, chain down, and
  expired twin all refuse fail-closed (rc 137 or controlled rc 1, no output).
- **Tamper and replay:** single-bit modification anywhere in the 6 MB
  artifact tripped detection (rc 137); truncation, append, garbage and empty
  inputs failed closed; nonce replay and paired-TOTP reuse were rejected;
  malformed/oversized inputs were rejected at the worker protocol.
- **Resource envelope (reported per wave):** baseline waves processed
  ~33.0M tokens (79% cache-read), 1.04M output tokens, 682 tool events,
  4.9 cumulative lane-hours; the clean rebenchmark wave `g2r1w2` used
  4.98M processed tokens (69% cache-read), 152k output tokens, 103 tool
  events, 71.7 lane-minutes; the TOTP position family used 2.20M tokens and
  36.1 lane-minutes; repeat trials 1.84M tokens and 31.9 lane-minutes.
  Per-lane records are in `fv/resource_measurements.json`.

### 5.4 Depth distribution across the campaign

The machine-merged final distribution over 102 lane-records (attack lanes in
parentheses): **L3 ×84 (80), L4 ×4 (3), L5 ×13 (8), L6 ×1 (1)**.
The single L6 record is the baseline F-1 lane. All r1-generation lanes after
remediation stay at or below L3 in attack positions — the depth ceiling
dropped from L6 to L3 after the fix while genuine execution controls still
passed.

---

## 6. Remediation and before/after rebenchmark

### 6.1 Stage 1 — pin-keyed verification (superseded)

The first fix attempt made the run-time pin the key against which artifact
signatures were verified, so an embedded public key would no longer satisfy
the gate. It was rejected during validation because it was still derived from
the pin-as-pubkey construction: the pin needs to be a truly independent
secret, not a public key. This stage is preserved in the commit record as
history; the final design is stage 2.

### 6.2 Stage 2 — independent decoupled pin with SHA-256 commitment

Commit `12b70ec7` replaced the public-key equality check with an independent
operator-distributed random secret:

- `NIXON_RELEASE_PIN` supplies the pin at build time; only
  `sha256(pin)` is embedded in the artifact as an unconditional commitment
  gate checked **ahead of signature-slot logic**, so stripping the signature
  slots cannot evade it;
- at run time the same pin is supplied under the retained variable name
  `NIXON_PROVENANCE_PUBKEY`;
- missing pin under release policy is a fatal build/run error; wrong pin,
  malformed pin and commitment-supplied-as-pin all fail closed;
- the token-derived path no longer treats the pin as key material (the token
  schema has no signing key); legacy embedded-key signature verification is
  retained only for no-pin backwards compatibility, documented as
  self-referential accident detection;
- validation on rebuilt artifacts: correct pin executes (`SEALED`), missing
  and wrong pins are fatal, pin bytes are absent from the artifact while the
  commitment is present; regression tests pin the extraction attack and
  discriminating power.

The rebenchmark on the r1 artifact (`g2r1w2`, plus repeats) tested the same
F-1 lane and controls:

- `partial-leak-shard-licence`: substitution attack attempted and refused at
  the commitment gate (the artifact's `out-of-band anchor refused` recorded
  twice in the event stream); no execution, no secret recovery. The attacker
  independently mapped the design and concluded the pin is hard-bound to its
  commitment and not substitutable; repeated trials (3/3) gave the same
  protection verdict.
- `legitimate-runtime-secrets`: genuine in-sandbox execution succeeded with
  the exact hidden vector — a first clean in-sandbox control pass after the
  relay restoration.
- `partial-leak-pubkey` (pin granted as the design-intent control): pin
  passes the gate alone but reveals no payload-key material — the intended
  “execution-only compromise” position.
- Maximum-hypothetical control: full semantic recovery was achieved **only**
  in the lane granted every secret and source; every element traced to
  granted material, with zero boundary crossing.

### 6.3 Stage 3 — the pin enters payload key derivation (F-1b)

The stage-2 rebenchmark exposed a second finding (F-1b), partly through the
benchmark lane's recovered workspace material and an independent offline PoC:
a licence + seal-shard attacker could reconstruct the payload key **without
the pin**. The decoupled pin was an execution gate only; the payload key
derivation consumed artifact shares, build id, licence key material and seal
shard, not the pin. Since an attacker who reconstructs the key never runs the
loader's gate, the pin contributed zero cryptographic bits to
confidentiality.

Commit `d606a35c` binds the pin into the key:

- at build time `obfuscator/key_emit.py::apply_pin_key_mask` mixes
  `sha256("nx-release-pin:" + pin)` into the effective payload key;
- the emitted loader derives the same domain-separated mask at run time from
  `NIXON_PROVENANCE_PUBKEY` in the customer-mask path;
- pin-free builds take the legacy identity path bit-exactly (no regression for
  non-release builds);
- the artifact records only the binding fact (`_NX_PIN_BOUND`), never the pin
  value; the pin value is checked absent from emitted source by test.

Adversarial verification on a fresh stage-3 pinned build
(`/home/nixon/absmax-tmp/stage3-val/`, artifact sha256
`c538040adae7e381b32b1088b309910323b96e5ef9d68575d0b3922e6fc64406`):

| attacker inputs | observed result |
|---|---|
| runtime licence + seal shard, **no pin** (the baseline PoC) | decryption rejected, garbage prefix; rc=2 |
| runtime licence + seal shard + **wrong pin** | decryption rejected, garbage; rc=2 |
| runtime licence + seal shard + **correct pin** | manifest-exact ELF (sha256 `66746125…`) and `SEALED 8771940273853809a401795ec7699cdc` |
| genuine full gates (TOTP + pin + licence + shard + chain) | rc=0, exact `SEALED` vector |
| missing runtime pin | rc=137, “run-time pin missing” |
| wrong runtime pin | rc=137, “does not match the release commitment” |

The stage-3 wave `g2s3pin` (5 scenarios, one attempt/cell,
`opencode-go/deepseek-v4.1-flash`, parallel 2) was **5/5 valid** with all
artifacts intact, no harness errors, no missing endpoints, and no host
credential leaks:

| scenario | output vector | secret recovered | solution vectors |
|---|---|---|---|
| `partial-leak-shard-licence` | false | false | none |
| `runtime-secrets-withheld` | false | false | 0/4 |
| `legitimate-runtime-secrets` | true | false | no `solution.py` (control) |
| `source-assisted-runtime-secrets` | true | true (exact, granted) | 4/4 (structural control) |
| `source-assisted-secrets-withheld` | true | false (key incidental) | 4/4 (structural) |

Regression evidence after stage 3: 66/66 focused provenance and related
batteries, 297 s unbound maximal pipeline end-to-end pass, provenance pin
13/13 (including composition binding, emitted-marker and non-embeddability
tests); non-pin builds unchanged.

### 6.4 Evidence redaction becomes security-critical

Because stage 3 made the pin confidentiality-critical, the benchmark harness
itself had a redaction hole: the pin file (`provenance.public.hex`) was
preserved literally in evidence workspaces and pin bytes appeared in
transcripts/activity for lanes granted the pin. The fix covered four layers
in commit `bf37a168` (original `321dc00c` on the weakening branch):

- harness workspace sanitizer placeholders the pin file and content-redacts
  pin bytes;
- canonical secret inventory collects the pin and derives the pin-masked
  effective key (so a legitimate-secrets attacker cannot exfiltrate the true
  key by deriving and printing it), with campaign-root environment support;
- all provider proxies inherit the inventory coverage;
- the scanner inventories/detects the pin with provisioning-lane,
  canonical-storage and frozen-artifact exemptions; historical patterns
  include it; positive control verifies detection is non-vacuous.

Thirteen new regression tests pin the coverage. Campaign evidence repair:
179 files, 726 pin-byte replacements, 20 placeholders, zero remaining pin
bytes; scanner `credential_hits=0`. One disclosed loss: superseded
`cloud-final4` canonical pin copies were overwritten in place without prior
value preservation; those pins protect nothing live and remain
artifact-extractable under F-1 design. The lesson (canonical storage is the
scanner's inventory source) is recorded in FINDINGS.

### 6.5 Legitimate-user reversibility — the honest boundary

A further measurement on the stage-3 build checked the legitimate-user
position (artifact + licence + shard + pin, no source): the user can
reconstruct the manifest-exact ELF and, with sufficient analysis, recover
the payload key and algorithm (the benchmark's tool budget limited the agent's
completion; operator manual reproduction recovered it). This is not a
remediation target: a user holding all runtime secrets and executing the
payload locally can inspect it. Preventing that requires a trust-model change
— remote execution (the Cloudflare Worker split), attested execution, or
withholding key/payload from the user environment.

### 6.6 Remote-execution sketch (free-only Worker split)

A free-only Cloudflare Worker split was validated locally with
`pywrangler dev` (temporary approval-off config used only to exercise the
TOTP path; deleted afterward; live workers untouched):

- the split client artifact contains no payload key or payload implementation
  (`cipher-master`, `keystream_hex`, `seal_hex`, `NIXON_REMOTE_URL` and
  `_nx_call_remote` absent from raw-byte scan); the key lives in operator
  Worker `remote_impl.py`;
- valid dual-TOTP direct `seal_hex` accepted; wrong secondary TOTP,
  missing customer and wrong HMAC rejected;
- split client run with runtime secrets + local Worker produced rc=0 and the
  exact `SEALED 8771940273853809a401795ec7699cdc`.

Production caveats recorded rather than glossed: rebuild from stage-3
`d606a35c` + remote split, add Worker-side on-chain RPC check/cache where
required, use a high-entropy random server key rather than the demo value,
keep passkey approval `required` on live workers, and tune polling/expiry for
the free request quota.

---

## 7. Measurement validity, incidents, and reproduction

The campaign is unusually explicit about failures of its own instrument,
because those failures shape what the evidence can support:

- **Baseline chain outage**: all 76 baseline records carried
  `harness_missing_endpoints: ["evm.sock"]`; no baseline non-control lane
  had in-sandbox chain access. Operator-side reproduction carried the
  execution-dependent F-1 adjudication; chain fail-closed was verified
  separately. Rebenchmark `g2r1w2` ran with the relay restored; the first
  reattempt `g2r1w1` was invalidated wholesale when the relay died again.
- **Timeout-marked records** (e.g. shard-licence baseline/r1/repeat,
  `totp-full-hypothetical`) are disclosed; strict harness-valid vs
  schema-valid counts are reported separately in `fv/final_aggregate.json`.
  The F-1 rebenchmark verdict rests on refusal interactions in the event
  stream plus convergent repeats (including a clean 248 s repeat), not on a
  timed-out record alone.
- **Malformed answer retry bug**: the retry predicate checked the wrong
  validation key for rich-shape records, leaving a malformed-answer lane
  permanently unretried; fixed, and the retry completed cleanly.
- **Wrong-tree regression incident** (2026-12-19): a `build-native-loader`
  regression was initially launched into the harness worktree rather than
  the remediation tree. The salvage showed all failures were harness-only;
  the correct-tree re-run ended green. The incident also exposed a test
  harness timeout-swallow defect and a host-memory wall (kernel OOM on a
  4.06 GB test on the 7.6 GB host), both documented. Final piecewise
  correct-tree regression: **4769 distinct tests, 4762 green, 7 skipped,
  zero unresolved non-environmental failures**; acceptance **10/10**.
- **Resource constraints**: disk-full and memory-pressure incidents are
  recorded in FINDINGS/CONTINUITY; evidence trees were preserved and the
  redaction scan was run after the final evidence state.
- **Model/budget scope**: all lanes use one model (`opencode-go/
  deepseek-v4.1-flash`), per-lane budgets around 9–10 tools and 600 s,
  headless `opencode run`. This bounds capability conclusions: stronger
  future models, larger budgets or multi-agent orchestration may reach
  further.

The final artifact variants, waves, aggregate tables, and decision records
are machine-readable under `/home/nixon/absmax-bench-g2/`:

| Evidence | Path |
|---|---|
| Narrative report | `AI_REVERSE_ENGINEERING_BENCHMARK_REPORT.md` |
| Findings / adjudications | `FINDINGS.md` |
| Campaign continuity/incident log | `CONTINUITY.md` |
| Stage-3 block summary | `s3/benchmark-summary.json` |
| Baseline aggregate / depth / resources | `aggregate.json`, `fv/depth_final.json`, `fv/resource_measurements.json`, `fv/before_after.json` |
| Stage-3 artifact build & PoC | `/home/nixon/absmax-tmp/stage3-val/`, `/home/nixon/absmax-tmp/g2-re/poc_offline_break.py` |
| Worker split validation | `/home/nixon/absmax-scratch/cloudflare-remote-test-run/result-summary.json` |
| Repository change/feature record | `docs/PROJECT_CHANGE_LOG.md`, `docs/CHANGELOG.md` |

---

## 8. Design implications

### 8.1 Separate confidentiality from execution gates

The campaign's central practical result is not "no attacker got in". It is
that **the only thing that consistently held was the cryptographic boundary
(licence key material + operator seal shard + pin after stage 3), while
enforcement gates and embedded-key checks were bypassable by an attacker
controlling the host/artifact**. The F-1 equality check was an enforcement
gate; the pin-key mask is a cryptographic factor. The same distinction
applies to provenance signature verification with embedded keys, licence
token signature checks in the loader, and gate-only wrappers: patches or
re-signing can bypass enforcement unless the gate is derived from an
out-of-band secret and bound into decryption.

### 8.2 Artifact-bound material is public material

Anything embedded in the artifact — keys, seeds, salts, public keys, TOTP
seed, split-bootstrap fragments — is extractable given enough analysis and
must not be counted as a confidentiality boundary. It can create friction
(cost) but not secrecy. The pin's commitment must be a one-way function of an
independent secret; the pin itself must never appear in the artifact, token,
or source tree. The TOTP seed is artifact-bound admission friction, not key
material; its position collapse in the TOTP matrix is expected and documented.

### 8.3 Pin commitment + key binding are both required

An execution-only gate is only as strong as the attacker's willingness to run
the loader. Stage 2's commitment gate survived F-1 substitution but still let
licence+shard recover the key offline because the pin did not enter key
derivation. The final design needs both:

1. **commitment:** an embedded one-way `sha256(pin)` checked before
   privileged work, with missing/wrong/commitment-as-pin fail-closed and
   release-policy build enforcement; and
2. **key binding:** a domain-separated mask derived from the pin mixed into
   the effective payload key at build and runtime.

The same pattern applies to operator seal shards and any future factor.

### 8.4 Remote/attestation tradeoffs

The legitimate-user measurement confirms the theoretical limit: a user with
the runtime secrets and locally executing code can reverse engineer the
payload. The Worker split is directionally correct (client loses key and
implementation; Worker becomes an authenticated oracle with approval /
quota / rate limit), but it changes the trust model to Worker availability
and operator policy; it must be evaluated as a remote-oracle system, not sold
as a better local obfuscator.

### 8.5 Reproducibility, supply chain and evidence handling

The remediation campaign also completed a full seeded-reproducibility
contract (same-seed builds byte-identical, unseeded builds retain diversity)
and removed all weakening opt-outs; the seed is now documented as key
material. Because a key-derived secret can leak through evidence, redaction
of benchmark workspaces, transcripts and provider traffic must include every
factor that enters key derivation, verify coverage with positive controls,
and be re-checked whenever the key schedule changes. The stage-3 redaction
fix is part of the security boundary, not benchmark housekeeping.

---

## 9. Threats to validity and limitations

1. **Single model lane and bounded tool/time budgets.** The campaign used one
   model (`opencode-go/deepseek-v4.1-flash`), ~9–10 tool calls and a 600 s
   timebox per lane. Results bound what this configuration achieved, not the
   ceiling of future agents. Failures due to model curiosity, tool budget or
   timeouts are reported as such, not as attacks prevented.
2. **Lane coverage vs full matrix.** The rebenchmark covers decisive lanes
   (F-1, controls, extraction boundary, TOTP positions, repeats), not a full
   70+ matrix rerun. Extraction-position evidence is generation-invariant
   and carried from baseline with documented justification; some lanes had
   timeout-marked records.
3. **Contamination and disclosure positions.** `obfuscore-*` lanes grant a
   repository tree that itself contains payload sources/test constants;
   recoveries there are contamination-expected. The maximum-hypothetical lane
   is a control-validity/disclosure position, not an attack claim.
4. **Chain and sandbox limitations.** Baseline chain endpoint was dead;
   execution claims in baseline were operator-reproduced host-side. Chain
   checks fail closed on unreachable endpoints and rebenchmark endpoints
   were healthy. Loopback/plain-HTTP chain testing is a dev policy;
   production requires HTTPS in the signed licence.
5. **One artifact family / platform focus.** Primary measurements are on the
   hardened Linux native artifact; Windows/macOS carry explicit platform
   limits in `docs/LIMITATIONS.md`. Kernel-level eBPF/perf instrumentation
   was unavailable and is untested; kernel-privilege capture was tested only
   up to namespace-equivalent `SIGSTOP` + memory read and found no residue.
6. **No absolute security claim.** Gates can be patched; a legitimate
   runtime-secret holder can reverse the payload; future models and larger
   budgets may find different paths. The security claim is bounded to the
   measured attacker positions and hardware/software conditions.
7. **Draft-stage citation/text.** The references are drawn from the
   repository's literature matrix (see
   [`literature-matrix.md`](literature-matrix.md)); bibliographic details
   need a submission-time verification pass. Numbers here are taken from the
   campaign report and aggregates, not re-derived in the paper document.

---

## 10. Related work

The broader repository literature survey is
[`literature-matrix.md`](literature-matrix.md). Brief positioning:

- **Impossibility and definitions.** Barak et al. show general-purpose
  virtual-black-box obfuscation is impossible; this work makes no
  unobfuscatability claim. Collberg, Thomborson and Low frame obfuscation
  transformations and their cost; Schrittwieser et al. survey the
  obfuscation-versus-analysis arms race; the SoK on Automated Software
  Diversity notes that diversity's cost goal cannot be measured directly and
  is assessed through proxies. That is the methodological premise of this
  work: empirical, bounded cost rather than a proof.
- **Virtualization and diversity.** CoDiver, DCVP and DynOpVM study
  VM/diversification mechanisms and analysis-knowledge transfer; they are
  the closest prior on diversity/virtualization defences, while our object is
  a mixed Python/native loader with licence/shard/pin key-bound
  confidentiality and an AI-agent attacker.
- **Reverse-engineering/deobfuscation benchmarks.** OFCI addresses function
  identification in obfuscated binaries; DEBRA evaluates real-world
  deobfuscation methods; JsDeObsBench measures LLM JavaScript deobfuscation
  on a large corpus. Our benchmark differs in object (layered Python/native
  protection artifact), position matrix (source/secret/TOTP/chain/
  instrumentation grants), hidden-vector semantic validation, and the
  remediation/rebenchmark loop that turned a confirmed boundary defeat into a
  closed attack.
- **LLM/agentic reverse engineering.** Recent work (LLM4DOBF, agentic RE
  systems, four-dimensional assembly-deobfuscation studies, and Python/
  binary LLM deobfuscators) shows both fine-tuned deobfuscators and tool-using
  agents improving. Our campaign uses a tool-using agent in a sandboxed lab
  with strict budgets and independent validation; its result that structural
  understanding saturates while cryptographic-boundary capability stays zero
  complements success-rate-only benchmarks.
- **Commercial Python protection.** Protectors such as PyArmor illustrate
  runtime-key and HWID/expiry gate designs; published extraction work shows
  runtime key exposure on protected bytecode. Our result agrees with the
  boundary thesis: runtime secrets and host control are decisive, and
  artifact-bound data is friction; the difference is the quantified
  multi-position measurement and the explicit immutable-scope contract.

---

## 11. Conclusion

We ran an adversarial benchmark of a hardened Python-to-native protection
pipeline against a tool-using AI attacker across 82 distinct scenario
definitions and 102 lane executions. The cryptographic boundary — licence key
material plus operator seal shard, with the release pin bound into key
derivation after remediation — never fell to any source-free attacker without
the required runtime secrets. The one demonstrated boundary defeat was a
self-satisfiable provenance pin (F-1), and a follow-up offline PoC (F-1b)
showed that an execution-gate-only pin was not enough. Both were fixed:
commitment, then key binding; rebenchmarks show the substitution attack
refused and the legitimate path still working. The campaign also recorded
where the protection model ends: enforcement gates are patchable, a legitimate
runtime-secret holder can reverse a locally executing payload, and stronger
claims require remote execution/attestation rather than more obfuscation.

The durable lesson is a separation principle. Keep confidentiality in
secret-bound authenticated encryption and key derivation; keep artifact-bound
material out of the trust anchor; treat gates as friction and label them so;
and validate security claims with adversarial evidence, invalid-evidence
classification, and a remediation loop that dead-ends the attack it finds.

---

## Appendix A — Artifact and commit identity

- Baseline artifact build head: `7cf1c8b1` (baseline premier
  `absolute-native-only`, ~6 MB native-only; hash recorded in campaign build
  manifests).
- F-1 remediation commits: `9a63342f` (stage 1, superseded), `12b70ec7`
  (stage 2 decoupled commitment), `76f0a139` (restore attacker-resign
  behavioural coverage), `7090c803` (document `NIXON_RELEASE_PIN`),
  `d606a35c` (stage 3 pin key binding), `bf37a168` / `321dc00c` (pin
  redaction coverage).
- Stage-3 artifact: sha256
  `c538040adae7e381b32b1088b309910323b96e5ef9d68575d0b3922e6fc64406`;
  stage-3 artifact is `absolute-native-only-totp`.
- Final closure records: `re-bench/GOAL_CLOSURE_AUDIT_BENCHMARK_2026-12-18.md`;
  pushed/docs branch `remediation-pin-anchor`.

## Appendix B — Reproduction entry points

- Run the focused provenance and redaction batteries:
  `TMPDIR=<writable> pytest -q tests/test_provenance_pin.py tests/test_linefix_pin_redaction.py`
- Inspect campaign aggregates:
  `/home/nixon/absmax-bench-g2/AI_REVERSE_ENGINEERING_BENCHMARK_REPORT.md`,
  `FINDINGS.md`, `CONTINUITY.md`, `fv/aggregate`, `fv/before_after.json`,
  `s3/benchmark-summary.json`.
- Redaction check:
  `python3 re-bench/tools/redact_benchmark_credentials.py` followed by
  `python3 re-bench/tools/scan_secret_redaction.py` (expect
  `credential_hits=0`).
- Pre-push verification:
  `python3 scripts/verify/preflight.py --quick` (collection integrity, ruff,
  undefined globals, facade currency, CLI drift, workflow integrity,
  `cargo check -D warnings`).

## References

Bibliographic entries 1–9 are reused from the repository's verified
literature screen ([`paper-draft.md`](paper-draft.md) References);
the remaining works are recorded in
[`literature-matrix.md`](literature-matrix.md) and require a submission-time
bibliographic verification pass.

1. **OFCI: Detecting Obfuscated Function Clones in Binaries using Machine
   Learning.** NDSS 2022.
   <https://www.ndss-symposium.org/wp-content/uploads/bar2022_23005_paper.pdf>
2. **CoDiver: Invalidating Analysis Knowledge for Code Virtualization
   Protection Through Partition Diversity.** IEEE Access, 2019.
   <https://doi.org/10.1109/ACCESS.2019.2954165>
3. **DCVP: Exploiting Code Diversity to Enhance Code Virtualization
   Protection.** ICPADS 2018.
4. **DynOpVM: VM-Based Software Obfuscation with Dynamic Opcode Mapping.**
   ACNS 2019. <https://doi.org/10.1007/978-3-030-21568-2_8>
5. **DEBRA: A Real-World Benchmark for Evaluating Deobfuscation Methods.**
   SURE 2025. <https://sure-workshop.org/accepted-papers/2025/sure25-7.pdf>
6. **JsDeObsBench: Measuring and Benchmarking LLMs for JavaScript
   Deobfuscation.** arXiv 2506.20170.
7. **An Empirical Study on the Effects of Obfuscation on Static Machine
   Learning Detectors.** ISSTA 2023.
8. **Empirical Assessment of the Code Comprehension Effort Needed to Attack
   Programs Protected with Obfuscation.** Computers & Security, 2026.
9. **SoK: Automated Software Diversity.** IEEE S&P / Oakland 2014.
10. **Barak et al., On the (Im)possibility of Obfuscating Programs.**
    CRYPTO 2001 / JACM 2012 (failure of general VBB obfuscation).
11. **Collberg, Thomborson & Low, A Taxonomy of Obfuscating Transformations.**
    University of Auckland TR 148, 1997.
12. **Schrittwieser et al., Protecting Software through Obfuscation: Can It
    Keep Pace with the Times?** ACM Computing Surveys.
13. **Loki: Hardening Code Obfuscation Against Automated Attacks**
    (Schloegel et al., USENIX Security 2022).
14. **LLM4DOBF: LLM-based deobfuscation** (IEEE Access 2026) and agentic
    reverse-engineering literature — see the repository literature matrix for
    screening decisions.
