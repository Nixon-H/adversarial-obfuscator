# Adversarial Obfuscator

### A measured investigation into Python software protection

This repository is a research prototype and a measurement programme. It asks a
question that the obfuscation literature largely assumes: **does shipping a
differently obfuscated build to every customer actually make an attacker's work
harder?**

It contains a protection toolchain built to make that question testable, an
attacker and benchmark built to measure it, and a record of what the
measurements can and cannot support. The toolchain is real: it ships an AST
obfuscation ladder, semantic lowering, a packed loader with integrity and
licensing gates, and native backends. The research programme is deliberately
narrow: it measures **function identification** in Python source, using a
specification-derived attacker and a probe counter as its cost unit.

> **Status: research prototype.** `shadow-compiler 2.0.0`. The research
> programme has produced one controlled negative result, one invalidated pilot,
> one no-transfer-resistance experiment, and **thirteen correctness defects** in
> the obfuscator (twelve fixed). It has **not** produced a claim that the
> product resists reverse engineering. Read
> [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) before relying on anything here.
>
> **December 2026 product/security status:** the protection engineering track
> completed a remediation/audit cycle and adversarial benchmark campaign
> (Campaign G2). One confirmed protection-relevant construction defect
> (provenance release pin, F-1) was remediated in three stages and
> rebenchmarked; seeded reproducibility is complete; weakening controls were
> excised; the consolidated record, feature/evidence status and open items are
> in [`docs/PROJECT_CHANGE_LOG.md`](docs/PROJECT_CHANGE_LOG.md) and
> [`docs/CHANGELOG.md`](docs/CHANGELOG.md). The complete Campaign G2
> manuscript is [`paper/main.tex`](paper/main.tex) /
> [`paper/main.pdf`](paper/main.pdf), with verified references in `paper/`.
> The research-paper track starts from that evidence record, not from a
> stronger security claim.

---

## Campaign G2: Adversarial Security Evaluation

The Campaign G2 publication package is the bounded security-evaluation study
of the hardened pipeline, distinct from the earlier diversity measurement
programme above:

- **Manuscript:** [`paper/main.tex`](paper/main.tex) and
  [`paper/main.pdf`](paper/main.pdf) — *What the Gate Cannot Hide: A Bounded
  Adversarial Evaluation of a Hardened Python Protection Pipeline*.
- **Artifact and reproducibility bundle:** [`paper/artifact/README.md`](paper/artifact/README.md)
  with aggregate evidence, canonical scenario metadata, validity matrix,
  redacted transcripts, `SHA256SUMS`, an integrity/aggregate-consistency
  verifier (`reproduce.py`), a separately implemented internal validity/scoring
  recomputation (`scoring_verifier.py`; not third-party validation), and a
  public synthetic hidden-vector evaluator demo.
- **Next-generation profile (built-in for native builds, not used in
  Campaign G2):** `nx-crypto-v2` is selected automatically by existing
  `--package native` / `--package native-only` flags (no new CLI switch): RFC
  5869 HKDF-SHA256, ChaCha20-Poly1305 NXAE2 envelopes with context AAD, fresh
  random nonces and tag-before-decrypt. Historical G2 artifacts remain their
  original `nx-g2-nxs1-v1` NXS1 format. Design, envelope, lifecycle, threat model, test, memory and
  performance evidence: [`docs/CRYPTO_ARCHITECTURE_V2.md`](docs/CRYPTO_ARCHITECTURE_V2.md),
  [`docs/CRYPTO_ENVELOPE_V2.md`](docs/CRYPTO_ENVELOPE_V2.md),
  [`docs/CRYPTO_KEY_LIFECYCLE_V2.md`](docs/CRYPTO_KEY_LIFECYCLE_V2.md),
  [`docs/CRYPTO_THREAT_MODEL_V2.md`](docs/CRYPTO_THREAT_MODEL_V2.md),
  [`docs/CRYPTO_V2_TEST_REPORT.md`](docs/CRYPTO_V2_TEST_REPORT.md),
  [`docs/CRYPTO_V2_MEMORY_FORENSICS.md`](docs/CRYPTO_V2_MEMORY_FORENSICS.md),
  [`docs/CRYPTO_V2_PERF_REPORT.md`](docs/CRYPTO_V2_PERF_REPORT.md).
  Independent cryptographic review has not been performed; no v2 AI-attacker
  benchmark has been run.
- **Reference and transparency records:** [`paper/REFERENCE_NOTES.md`](paper/REFERENCE_NOTES.md),
  [`paper/claim-source-matrix.json`](paper/claim-source-matrix.json),
  [`paper/artifact/claim_evidence_matrix.json`](paper/artifact/claim_evidence_matrix.json),
  [`paper/artifact/model_runtime_provenance.json`](paper/artifact/model_runtime_provenance.json),
  and [`paper/REVIEW.md`](paper/REVIEW.md).

**Research questions.** RQ1: which artifact, source, leaked runtime-secret,
or instrumentation positions let a tool-using AI attacker recover the payload
key or pass campaign hidden-vector validation? RQ2: do provenance and
enforcement gates act as confidentiality boundaries or friction under artifact
control? RQ3: what defects appear across those positions, and does
remediation close them under rebenchmark? RQ4: what residual boundaries
remain for legitimate runtime-secret holders and instrumentation-capable
attackers?

**Threat model.** The build host and operator secret store are trusted; a
local root/kernel attacker and a legitimate holder of all runtime secrets are
outside the confidentiality claim (a local secret holder can inspect an
executing payload). Confidentiality is claimed only against attackers lacking
the operator-held runtime secret set (licence key material, seal shard, and
for pinned builds the release pin) and without a payload-source/full-disclosure
grant. The system under test is the packed-loader artifact path, not the
source emitter's AST transforms alone.

**Main findings.** The campaign reports 102 primary AI-agent lane executions
over 82 scenario definitions plus a separate five-lane stage-3 wave. Under the
primary dynamic-required endpoint/timeout policy, 65 primary lanes are strictly
scorable, including 45 source-free attack lanes with zero exact payload-key
recoveries and zero hidden-vector passes; every recovery or passing
reconstruction occurred in a source-granted or control lane. Endpoint
sensitivity is also reported (dynamic-allowed A: 48 scorable / 33 source-free;
dynamic-required B: 65/45; observed execution attempt C: 77/58), with the same
zero source-free recovery/pass result under all three policies. The sole
demonstrated boundary defeat was the baseline self-satisfiable provenance
release pin (F-1), remediated in three stages; its lane was timeout-marked and
endpoint-invalid and its adjudication uses the event log plus operator-side
reproduction. F-1b showed why an execution-only pin was insufficient.

**Limits.** Results are bounded to one model lane, one artifact family, and
operator-side checks: there is no independent third-party reproduction or
independent human cryptographic review (an AI-assisted independent-context
source review was performed and its findings remediated, but it is not a
substitute for human review). The evaluated `absolute-native-only` profile
uses the custom NXS1 keyed stream envelope (SHA-256 counter-mode XOR with a
digest-derived nonce), which has no authentication tag/MAC and is malleable;
it is a packing/confidentiality transform, not an AEAD, and the repository's
ChaCha20-Poly1305 path is inactive in this profile. Historical G2/stage-3 builds reused an
8-digit configured build seed (value withheld, never published); new
benchmark tooling enforces a minimum 128-bit numerical-width/diversity format
heuristic at the common release boundary (not an entropy estimator), refuses
cross-artifact reuse via an operator-local fingerprint ledger, and audits the
12 historical builds (12 distinct effective-key fingerprints; no final-key
reuse detected). The source-plus-seed position was not measured, 64 baseline
scenarios were not re-run after remediation, and a full new AI matrix was not
rerun.

**Publication identifiers.** arXiv preprint DOI: *to be assigned on
submission* (planned `cs.CR`, cross-list `cs.SE`). Journal publication DOI:
*to be assigned if accepted* (planned IEEE TDSC primary; JCS fallback subject
to target-venue confirmation).

**Local checks:**

```bash
python3 paper/artifact/reproduce.py
python3 paper/artifact/scoring_verifier.py
python3 paper/artifact/hidden_vector_evaluator.py
```

---

## The problem

Python is normally distributed as source, or as bytecode that can be lifted
back to something close to source. That removes the usual binary-protection
story. A vendor's algorithm is readable; a licence check executes on a machine
the attacker controls; and "closed source" is a distribution convention, not a
control.

Obfuscation is the practical response, and the literature has no shortage of
transformations. What it has much less of is **measurement**: how much does a
given transformation cost an attacker, and does that cost survive when the
vendor ships a *different build* to the next customer?

That second question is the deployment justification for per-build diversity —
the claim that analysing one build does not transfer to another. It is widely
assumed and rarely tested. This project tests one narrow version of it, and
builds the tooling needed to test the rest.

---

## The research question and the result

**Question.** Does per-build transform-family diversification raise the cost
for an attacker to identify a function in Python source?

**Result.** Once the number of module-level callables each family inserts is
held constant, the answer on this instrument is **exactly 0.00 difference** —
on all three family pairings, all 17 tasks, and all 51 task/seed cells.

Uncontrolled, the same comparison shows +0.33 probes for A-vs-B and 0.00 for
B-vs-C, which reads as a null. It is not. Family A inserts one fewer
module-level callable than B and C, and the probe counter tracks callable
count. **What looked like a diversity effect was the cost of the callables
diversification happened to insert.**

| Pairing | Uncontrolled | Callable counts matched |
|---|---|---|
| A vs B | +0.33 probes | **+0.00** |
| A vs C | +0.33 | **+0.00** |
| B vs C | 0.00 | **+0.00** |

What *does* move cost is module size: from **2.0 probes at one candidate to 8.6
at four**, monotone in nine of nine tasks and invariant to sibling order on the
task whose permutations were run. A blind-property baseline costs 8.0 at one
candidate and 20.0 at four, so the growth is not merely the size of the search
space.

The honest statement is therefore about the instrument, not the defence: a
specification-derived property set is blind to semantic transformation but
sensitive to structure, and the benchmark conflated the two. We do **not**
claim that diversification fails to raise attacker cost. We claim that this
instrument cannot tell, and we explain why so the next attempt does not repeat
it.

The result is scoped to **11 load-bearing tasks** — seven hand-written, two
independently specified, two prior external. Only the two blind tasks are
independent of this paper's author. See
[`docs/RESULTS.md`](docs/RESULTS.md) for the full result and
[`docs/BENCHMARK.md`](docs/BENCHMARK.md) for the method.

---

## What this repository contains

Two coupled efforts. Confusing them is the most common way to over-read the
project.

| Track | What it is | Evidence status |
|---|---|---|
| **Protection engineering** | `shadow-compiler`: 17-transform AST ladder, semantic lowering, IR/LLVM stages, packed loader, runtime gates, licensing, native backends | Implemented and tested; individual controls evaluated against named tests, **not** against a general attacker |
| **Measurement programme** | `docs/research/` and `scripts/transfer/`: benchmark, attacker, protocols, defect discovery, paper draft | One controlled negative result; one invalidated pilot; one no-transfer-resistance experiment; one full-tool payload-recovery result; thirteen defects; a retraction record |

The measurement programme uses the obfuscator as its system under test. It does
**not** evaluate the complete default production build: the experiments use the
source-level research generator, not `scripts/build.py` or the packed loader.
That scope is stated in the paper and is not a detail to gloss over.

---

## What is implemented

Nine layers, independently switchable. "Status" is deliberately conservative:
*Verified* means measured in this repository; *Implemented* means code and
tests exist but it has not been independently evaluated; *Experimental* means
opt-in and partially validated.

| Layer | What it does | Status |
|---|---|---|
| **AST transforms** | 17 canonical transforms, all unconditional — there is no level ladder: `obfuscator/opt_levels.py::resolve` is fixed at the maximum set and weakening values fail closed | Implemented |
| **Semantic lowering** | 20 families / 140 verified operations rewritten to per-build kernel calls, every family unconditional | Implemented; Python shim overhead measured at **1.46×–3.84×** |
| **Counter-REA shields** | Decoy call graphs, canary credentials, evidence poison, shadow logic, diagnostic rabbit holes | Implemented; effect on an analyst **not measured** |
| **Deception** | Poisoned imports/APIs/paths, honey functions, traps aimed at automated analysis | Implemented; hypothesis, not a measured defence |
| **Runtime integrity** | Frozen-stdlib snapshot, stdlib function verification, audit-hook plant detector, traceback suppression | Implemented; on by default |
| **Memory hardening** | Enforcement leads every packed loader before any blob decode/`dlopen` — no plaintext while the process is dumpable; native second application after `dlopen` | Implemented; ordering pinned by test |
| **Access gates** (`--access`) | HWID lock, trial/expiry, hostile-host gates (hostguard, driver-check), geofence, webhook/net-url alerting, kill-on-detect | Implemented; client-side by construction |
| **Split execution** (`--transforms remote`) | `@remote` implementations leave the client artefact entirely; optional dual-TOTP Cloudflare worker serves them with per-customer HMAC credentials, replay limitation and throttling | Implemented; the architecturally sound answer to client-side trust |
| **Anti-tamper** | Shamir section splitting, rolling keys, attestation, challenge-response, history-bound decryption | Implemented; several opt-in; six mutation flags are metadata-only, `--research temporal-keys` is inert and `--research crypto-binding` is build-time only |
| **Licensing and binding** | HWID, trial expiry, semantic watermark, signed licence tokens; `--licence token=` makes the token key material the seal mask — a missing token means the payload **cannot decrypt**; `chain` verifies the ERC-721 owner on-chain; key-policy rotation with monotonically increasing versions, operator revocation lists, signed replay protection (`licensing.py`) | Implemented; token-as-key is the strongest client-side binding |
| **Packaging** | Cython native blobs, recursive layers, ZIP wrappers, portable mode, cloud build farm (win/linux/mac matrix), split bootstrap | Implemented or research-only, marked per flag |
| **Verification** | Preservation checks, SMT validation, proof coverage, evidence ledger, artefact gate | Implemented; a variant mismatch fails the build |

The complete flag surface — 18 options for the source emitter and 15 for the
packed loader, plus the `--verify`/`--research` namespaces — is in
[`docs/CLI.md`](docs/CLI.md), generated from the live parsers and checked in
CI. The retired `--skip`/`--exclude`/`--opt-level`/`--anti-rea-level` spellings
are gone entirely: protection is never optional, so nothing that reduces
security exists as an option at all.

**A configured reproducibility seed is keying material.** `--build-id` seeds
the `--package pytoc` lowering kernel and `--access lock-hwid=` seeds only the
loader's polymorphic map, but `--seed`/`NX_BUILD_SEED` makes the build
byte-reproducible end to end: source emitter, packed loader keys, nonces, and
packaging draws derive from the seed through the build-entropy authority.
Unseeded builds use fresh `secrets`/`os.urandom` entropy and keep per-build
variation. Never publish or reuse a release build seed; see
[`docs/SEED_ARCHITECTURE.md`](docs/SEED_ARCHITECTURE.md) and the Campaign G2
seed policy/tests.

### What it does not claim

- **Not unbreakable.** Every client-side control is editable by the client's
  owner. The only architectural answer that holds is moving the secret and the
  trust decision to a server.
- **Not a measured defence against a frontier analyst.** No adversary-in-the-loop
  measurement of the full stack exists in this repository.
- **Not reproducible builds by default.** Unseeded builds of the same payload
  deliberately differ; byte-reproducible builds are available under `--seed`/
  `NX_BUILD_SEED` (the seed is keying material — never publish or reuse it
  across customers).
- **Not a finished research result.** The paper's claim is narrow, and its
  primary limitation — only two independently specified load-bearing tasks — is
  not fixable by re-analysis.

The full list is in [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

---

## How the research works

1. **A corpus.** 17 internal tasks (9 hand-written, 8 from real modules), plus
   five external sources gated for execution. Each task is a target function
   among siblings.
2. **An attacker.** A specification-derived property set: three to five
   executable assertions per task, written from documentation rather than the
   function body, applied **frozen** to every build. It never sees clean source,
   evaluator vectors, labels, or another build.
3. **A cost unit.** Specification-derived probe evaluations — one assertion
   applied to one candidate. CPU seconds are recorded but not used for
   inference; at this scale they are dominated by interpreter startup.
4. **Gates.** Evaluator distinguishability, behavioural equivalence,
   compile/import/run, and singleton identity. A cell where the evaluator
   cannot name a unique target is invalid, not a zero.
5. **A record.** Every claim gets a check that can fail; every check gets a
   stated blind spot; every wrong turn stays next to the claim it corrected.

The identity/conclusion separation matters: the evaluator alone holds the
original function and decides identity; the attacker's property set decides only
its own conclusion. Conflating them produced three rounds of unattributable
numbers.

---

## Research contributions

1. **A controlled negative result with the confound identified.** Transform-family
   diversity added no measurable cost once callable counts were equalised; the
   apparent effect was the callables the families inserted.
2. **A reusable benchmark and gates.** Seventeen tasks, five external sources,
   38 gated artefacts (20 external), and four instruments that run
   deterministically from the repository.
3. **A defect corpus from code the project did not write.** Thirteen defects in
   the obfuscator, ten of which the project's own tests could not have found.
   Ten produce artefacts that compile and then fail; three do not compile.
4. **A methodology record.** Eight withdrawn claims, each kept beside what it
   corrected. Five were the programme's own instrument failing, not the system
   under test.
5. **An engineering testbed.** A protection toolchain broad enough to make the
   measurement question concrete, with its own threat model, evidence taxonomy,
   and failure-mode audit.
6. **A narrower next question.** The frozen-versus-adaptive transfer study is
   specified, with a pre-registered equivalence bound and a project-held-out
   corpus. It is **not yet run**.

The paper draft is [`docs/research/paper-draft.md`](docs/research/paper-draft.md).
The programme index is [`docs/research/README.md`](docs/research/README.md).

---

## Limitations and open questions

The short list:

- **Corpus.** Small, mostly one author, 37–51 lines per task. Not a Python
  corpus in the sense a general claim needs.
- **Independent specification.** Six blind tasks, two load-bearing. This is the
  primary limitation.
- **Probes are not analyst time.** No human has been timed; no
  probe-to-minutes mapping is claimed.
- **Identification is not comprehension.** Nothing here measures whether an
  analyst could explain or repair a recovered function.
- **The full product is not the research path.** The benchmark studies a
  source-level generator, not the packed loader with counter-REA and native
  backends.
- **One open defect.** A module with public functions and no `__all__` can be
  obfuscated into something its own package cannot import. A caller-side scan
  fixes it for callers that supply it.
- **No measurement against a frontier automated analyst.** The counter-REA and
  deception layers are implemented hypotheses.

The open questions, in priority order: Does an adaptive attacker recover what a
frozen one misses? Do the results hold on a project-held-out corpus? Does the
instrument track human effort? Can independent authors reproduce the
specification? See
[`docs/research/research-program-plan-2026-10-29.md`](docs/research/research-program-plan-2026-10-29.md).

---

## Documentation

| Start here | Why |
|---|---|
| [`docs/RESEARCH.md`](docs/RESEARCH.md) | Problem, research questions, threat models, prior work, evidence standard |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Two artefact producers, pipeline stages, runtime, invariants |
| [`docs/TRANSFORMS.md`](docs/TRANSFORMS.md) | What each protection layer actually changes, and what is inert |
| [`docs/SECURITY_FEATURES.md`](docs/SECURITY_FEATURES.md) | Objective-level classification; IP protection vs licensing vs integrity |
| [`docs/MAXIMUM_SECURITY.md`](docs/MAXIMUM_SECURITY.md) | Measured configuration matrix, bounded attack probe, interactions, negative results |
| [`docs/research/ai-layer-bench-2026-11-11/RESULTS.md`](docs/research/ai-layer-bench-2026-11-11/RESULTS.md) | Fresh per-layer AI benchmark: crack/recall and refusal rates, read-only agent replication, and full-tool packed-loader recovery |
| [`docs/CRYPTO_REVIEW.md`](docs/CRYPTO_REVIEW.md) | Internal crypto review; **not independent** |
| [`docs/SEED_ARCHITECTURE.md`](docs/SEED_ARCHITECTURE.md) | Seeds vs randomisation vs key material; measured determinism |
| [`docs/BENCHMARK.md`](docs/BENCHMARK.md) | Corpus, attacker, cost unit, gates, protocols, validity threats |
| [`docs/RESULTS.md`](docs/RESULTS.md) | Measured results, defect register, retractions, claim status |
| [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) | Scope limits, open questions, what would falsify the claims |
| [`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md) | Exact commands for every claimed number |
| [`docs/CLI.md`](docs/CLI.md) | Complete generated flag reference for both entry points |
| [`docs/DEVELOPER.md`](docs/DEVELOPER.md) | Prerequisites, layout, lint, tests, extension points |
| [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) | Verified walkthroughs with pasted output |
| [`THREAT_MODEL.md`](THREAT_MODEL.md) | Attacker-by-attacker coverage and evidence taxonomy |
| [`docs/research/`](docs/research/) | The complete research record, round by round |
| [`docs/archive/`](docs/archive/) | Quarantined historical audits — pre-consolidation flag spellings, **not current**; CLI.md is the live reference |

A full map is in [`docs/README.md`](docs/README.md).

---

## Quick start

### Prerequisites

| Need | Version / note |
|---|---|
| Python | **3.10–3.14** for the builder and payloads; verified on 3.13.5 |
| Quick start | **stdlib only** — no install required |
| Full source pipeline | `cargo`, `gcc`, `llc` (checked at startup) |
| Tests / lint | `pip install -r requirements-dev.txt` |

Recommended install for normal use:

```bash
python3 -m pip install -r requirements.txt
```

The dependency lock (`requirements.lock`) is hash-pinned; CI installs it with
`--require-hashes`.

### Operator configuration (one entry point)

All operator credentials and identities are configured once through the
unified onboarding wizard — GitHub authentication (browser sign-in or PAT),
Cloudflare Workers credentials, licence/artefact signing identities, and
web3/oracle defaults:

```bash
python3 -m obfuscator.core.pipeline init
```

Every step is skippable and the wizard is safe to re-run. There are no
per-build credential flags: builds resolve operator credentials from the
wizard's mode-0600 store (or the environment in automation), never from
the command line.

### Build (verified)

Every stage runs in every build — obfuscation, IR, LLVM, encryption,
packaging — because no stage may be skipped or weakened: a build that
emitted less than the maximum artefact would itself be a weakening surface.
Advanced-protection features from `config/default.json` are likewise
unconditional.

```bash
echo 'print("hello-nixon")' > /tmp/hello.py

NIXON_LOG_REDIRECT=0 timeout 900 python3 scripts/build.py \
  --payload /tmp/hello.py -o /tmp/qs_hello.py --force-output

NIXON_LOG_REDIRECT=0 timeout 60 python3 build/hello_obfuscated.py
# hello-nixon
```

A full small-payload build is minutes, not seconds; there is no faster weaker
tier. The artefact carries the complete protection stack on every invocation.

### Practical build (packed loader)

The packed loader is the second entry point and the one that can apply
licensing, trial, HWID, watermark and section splitting. This command keeps the
default protections but bounds packaging to 25 layers so it finishes in about a
minute on the representative payload:

```bash
NIXON_LOG_REDIRECT=0 PYTHONPATH=$PWD \
  python3 -m obfuscator.core.pipeline build /tmp/hello.py \
    --skip-cloud --package layers=25

python3 /tmp/dist-staging/hello-*/hello_protected.py
# hello-nixon
```

The packed loader writes **next to the payload**, not to the current directory.
The default is a staging layout — `<dirname(payload)>/dist-staging/<name>-<epoch>/`
holding `<name>_protected.py` (+ `_dbg`) — because the source directory is a
different trust boundary from the artefact; pass `--in-place` to write
`<dirname(payload)>/dist/<name>_protected.py` instead.  A default build of
`/tmp/hello.py` therefore writes `/tmp/dist-staging/hello-<epoch>/hello_protected.py`
(verified end-to-end 2026-12-18: build + execution print `hello-nixon`).

### Verify the output

1. The file exists: `ls -lh /tmp/dist-staging/hello-*/hello_protected.py`.
2. It runs: `python3 /tmp/dist-staging/hello-*/hello_protected.py` prints the payload's output.
3. The loader furniture is present: `nixon_core.so` lands in
   `<dirname(payload)>/dist/` beside the staging tree.  No
   `Nixon_Security_Root.cer` is produced — the trust-launcher feature that
   installed one was removed 2026-12-07 because nothing that weakens the end
   user's machine may exist in the product.
4. A licence-bound build refuses without its token (exit 1); a trial-bound
   build reports expiry after the window.

A build is not evidence that the artefact works — run it.

Detailed walkthroughs: [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md). Complete
flags: [`docs/CLI.md`](docs/CLI.md). Deployment requirements:
[`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md).

---

## Maximum security: what is actually verified

Enabling every flag is **not** maximum protection. Six flags write metadata
that no runtime component reads, `--research temporal-keys` is inert, `--research crypto-binding`
does not decrypt at run time, and the maximum-flags build with the default 100
packaging layers **did not finish in 600 s**. Licensing and watermarking are
access control and leak tracing, not reverse-engineering resistance. One more
measured gap: `--access trial=7d` and `--access hwid-lock` did **not** reach the standard
packed-loader artefact; the licence token is the binding that fires.

The measured matrix (2,635-byte payload, Linux x86_64, CPython 3.13.5):

| Configuration | Enabled protections | Compatibility | Build time / size | Security assessment |
|---|---|---|---|---|
| **Default (source)** | O5 ladder (17/17 since the 2026-12-08 default raise; the measurements in this table predate it) + unconditional protection passes | Runs standalone | ~2 s / ~34 KB | Basic static obfuscation; no loader gates |
| **Balanced (source + lowering)** | O5 (17/17) + 20-family lowering | Runs only with `obfuscator/` on `PYTHONPATH` | ~2 s / ~37 KB; shim 1.46×–3.84× | Stronger static surface; deployment cost |
| **High (loader defaults)** | Full ladder, sections (4), anti-REA **maximum** (was balanced when measured), strict enforcement (unconditional since 2026-12-02), integrity gates; recursive layers are strictly opt-in now — the noninteractive default is **0**, not the measured 100 | Runs; 3.55 MB artefact | 387 s / 3.55 MB | Strongest default posture; all client-side |
| **Maximum practical (verified)** | High + anti-REA **maximum**, 6 sections, watermark, trial 7 d, licence token, **25 layers** | Runs **with token**; exit 1 without | **69–99 s** / **1.46–8.25 MB** | Strongest verified under a ~2-min budget; anti-REA caused no refusal in the LLM probes |

The verified maximum command (token generation included) is in
[`docs/MAXIMUM_SECURITY.md`](docs/MAXIMUM_SECURITY.md). A **bounded attack
probe** exists there too. The no-tool probe found no payload identifier or
plaintext in the maximum-loader surface, while the O4 source artefact exposed
its string-cipher key. A later **full-tool** Kern Qwen agent recovered the
packed payload and verified its HMAC, but still scored 0/12 original names.
That is a floor, not a claim of resistance. Read
[`docs/SECURITY_FEATURES.md`](docs/SECURITY_FEATURES.md) for the
objective-level classification for every flag; [`docs/CLI.md`](docs/CLI.md)
has the generated per-flag reference.

---

## Reproducing the research

```bash
# The paper's ten tables, printed beside the documents' claims
python3 scripts/transfer/reproduce.py

# 38 artefacts at one index, compile + import + run, 0 failures
python3 scripts/transfer/artefact_gate.py --variants 1 --seeds 4242

# Task validity and external validity
python3 scripts/transfer/evaluate_tasks.py
python3 scripts/transfer/evaluate_external.py

# The product suite (large; read the live count, not a doc)
NIXON_LOG_REDIRECT=0 python3 -m pytest tests/ -q
```

Expected today: **10 of 10 tables match**, **38 artefacts and 0 failures**,
**31,000+ tests**, and **12 of 12 external cells valid**. All four research
commands are deterministic: explicit seeds, no network, repository inputs. The
reproduction script prints values beside claims and leaves comparison to a
human.

---

## Project status and version numbering

| Item | State |
|---|---|
| Product | `shadow-compiler 2.0.0` |
| Research programme | Paper draft complete; core result reproducible; final review verdict **submit with named caveats** |
| Benchmark | 17 internal tasks, 11 load-bearing; 5 external sources; 38 gated artefacts |
| Defects | 13 found, 12 fixed, 1 design-level open |
| Retractions | 8 claims withdrawn, plus the cost-curve endpoint; all retained in the record |
| Adaptive study | Designed, **not run** |
| Independent specification | 2 of 11 load-bearing tasks |
| Seed determinism | **Source emitter: yes** with `--seed` (byte-identical for same flags); **packed loader: no** (random keys/packaging) |
| Strongest verified build | Loader + anti-REA max + 6 sections + licence/trial/watermark + 25 layers; 69–99 s, runs only with its token |
| Analyst-time study | **Not done** |
| Systematic review | **Not done** |

### Which version numbers are which

| Numbering | Meaning |
|---|---|
| **2.0.0** | **this product's** version. One constant, in `obfuscator/version.py`; the CLI reports it and `config/default.json` carries the same value (a test checks they agree). See [`docs/CHANGELOG.md`](docs/CHANGELOG.md). |
| **v1.1 … V10** | the **vendor's** obfuscation-technique generations, tracked in the audit report's version matrix. They are **not releases** of this tool and must not be compared with 2.0.0. |

Research documents are dated records, not releases. `docs/research/README.md`
is the current index; the per-round documents are the evidence trail.

---

## Testing and contributing

```bash
make lint        # ruff + the runtime undefined-global check
make e2e         # every build must produce an artefact that RUNS
make test        # pytest + runtime/relay cargo tests
```

The standing rules are simple and enforced: do not add test skips to make the
suite green; do not claim an option works because it is accepted; do not trust
a check that cannot fail. [`docs/DEVELOPER.md`](docs/DEVELOPER.md) has the
prerequisites, layout, and extension points.

## Security

Report suspected vulnerabilities privately rather than in a public issue.
[`SECURITY.md`](SECURITY.md) states the supported versions, the reporting
process, and the enforceable security invariants. [`THREAT_MODEL.md`](THREAT_MODEL.md)
states what each control is claimed to do and the evidence behind it.

## License

Copyright © 2026 Nixon H. **All rights reserved.** This repository is published
for transparency and review; no licence to use, copy, modify, or redistribute
is granted by its publication. The obfuscation technology exists to protect
software against unauthorised analysis — not to defeat security products, hide
malware, or evade detection. See [`LICENSE`](LICENSE).
