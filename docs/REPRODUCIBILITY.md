# Reproducibility

**Status:** current. Every command below was run in this repository; the
research commands were re-run on 2026-11-10. Where a claim cannot be reproduced
from the repository, this document says so instead of supplying a plausible
command.

Related: [`BENCHMARK.md`](BENCHMARK.md), [`RESULTS.md`](RESULTS.md),
[`DEVELOPER.md`](DEVELOPER.md).

---

## 1. Environment

| Item | Value |
|---|---|
| Primary host | Linux x86_64 |
| Interpreter used for verification | CPython 3.13.5 |
| Supported builder/payload range | Python 3.10–3.14 |
| Quick start | stdlib only |
| Full pipeline | `cargo`, `gcc`, `llc` (checked at startup) |
| Dependency lock | `requirements.lock`, hash-pinned, CI installs with `--require-hashes` |

If a result depends on the interpreter, state which one. The programme spent
fifteen rounds on an intermittent failure that turned out to be **two Python
installations on the same machine**, with different `cryptography` versions.
The lesson is in [`research/evidence-archive.md#test-isolation-flake`](research/evidence-archive.md#test-isolation-flake):
run `which python3` before reading a version from it.

---

## 2. The four research checks

These are the checks the research README names. All are deterministic: explicit
seeds, no network, repository inputs.

### 2.1 Reproduction of the paper's tables

```bash
python3 scripts/transfer/reproduce.py
```

Prints ten tables, each with the regenerated value beside the document's claim.
It does **not** assert equality; a human must compare. Expected output
(re-verified 2026-11-10):

```text
singleton            | {'cells': 51, 'non_singleton': 0}   | 51 cells, 0 non-singleton
module-size          | {1: 2, 2: 3.4, 3: 5.8, 4: 8.6}      | 2.0 at 1 candidate, 8.6 at 4
diversity            | {'A-vs-B': 0.33, ...}               | A-vs-B +0.33, ...
fixed-build          | [9, 9, 9, 9, 9]                      | 9 9 9 9 9
fault-control        | {'correct': 9, 'fault': 11}         | 9 then 11 probes
authoring            | {'properties': 38}                  | 38 properties across 9 tasks
calibration          | [9, 11, 20, 20]                     | 9, 11, 20, 20 probes
sibling-substitution | {'mean': 5.11, 'min': 3, 'max': 8}  | 5.11 probes, range 3 to 8
diversity-sd         | {'per_task': [0.333], ...}          | sd 0.00 ...
blind-baseline       | {1: 8, 2: 12, 3: 16, 4: 20}         | 8.0 / 12.0 / 16.0 / 20.0
```

If a value differs, either the build changed or the document is stale. Both
are worth a round.

### 2.2 The artefact gate

```bash
python3 scripts/transfer/artefact_gate.py --variants 1 --seeds 4242
```

Expected: **38 artefacts at one index, 0 failures**. The gate compiles, imports,
and runs each artefact. It writes `docs/research/gate-count.json`, which the
number guards compare against documents.

A wider sweep is also clean but produces a different count:
`--variants 2 --seeds 4242,7` checks **152 artefacts, 0 failures**. Quote the
command alongside the count; the count depends on both options.

Do not quote the count from an old round. The count depends on `--variants` and
conditional corpus inclusion, so it is a measurement, not a source property.
An earlier attempt to derive it from the gate's AST reported 21 against a real
38.

### 2.3 Task validity

```bash
python3 scripts/transfer/evaluate_tasks.py
```

Checks that every gated cell has a unique evaluator-decided identity and a
singleton attacker set. The validity failures and repairs are recorded in
[`research/task-validity.md`](research/task-validity.md).

### 2.4 External validity

```bash
python3 scripts/transfer/evaluate_external.py
```

Expected: 12 of 12 cells valid after the round-171 evaluator fix (the original
run reported 8 of 9). Recorded in
[`research/external-tasks-evaluated.md`](research/external-tasks-evaluated.md).

---

## 3. Documentation guards

```bash
python3 -m pytest tests/test_research_docs_consistency.py \
                 tests/test_research_numbers_match_sources.py -q
```

These check that the research documents agree with each other and with the
code: benchmark counts, defect-table contiguity, the retracted flat-curve
claim, the module-size figure, the authoring count, and artefact counts.

```bash
python3 -m pytest tests/test_readme_matches_cli.py -q
```

Checks that [`CLI.md`](CLI.md) is regenerated from the live parsers.

```bash
python3 -m pytest tests/test_documented_flags_exist.py -q
```

Checks that every flag the user-facing docs mention exists.

To regenerate the CLI reference after changing a parser:

```bash
python3 scripts/gen_cli_reference.py --write
```

---

## 4. Product verification

```bash
# The whole suite (large; read the live count, not a doc)
NIXON_LOG_REDIRECT=0 python3 -m pytest tests/ -q

# Lint: ruff plus a runtime undefined-global check
make lint

# Every build must produce an artefact that RUNS
make e2e

# What the last commit removed, and which removals dropped a call
make audit-commit

# Full make target: core, whitebox, py_compile, relay
make all
```

Targeted subsets that are faster than the full suite:

```bash
NIXON_LOG_REDIRECT=0 python3 -m pytest \
  tests/test_lowering_parity_141.py tests/test_diagnostic.py \
  tests/test_trial_bind.py tests/test_hwid_static.py \
  tests/test_hwid_lock.py tests/test_pytoc.py \
  tests/test_pyinstaller_spec.py tests/test_stdlib_audit.py \
  tests/test_frozen_snapshot.py tests/test_watermark_gate.py \
  tests/test_name_gate.py tests/test_internal_rename.py \
  tests/test_split_bootstrap.py tests/test_driver_blocklist.py -q
```

`NIXON_LOG_REDIRECT=0` keeps pytest output on the console instead of
`build.log`.

---

## 5. Verified build examples

### 5.1 Minimal build (no toolchain)

```bash
echo 'print("hello-nixon")' > /tmp/hello.py

NIXON_LOG_REDIRECT=0 timeout 300 python3 scripts/build.py \
  --payload /tmp/hello.py -o /tmp/qs_hello.py --force-output

NIXON_LOG_REDIRECT=0 timeout 60 python3 /tmp/qs_hello.py
# hello-nixon
```

Corrected 2026-12-18: the `--skip`/`--opt-level` controls no longer exist —
protection is never optional, so a `scripts/build.py` invocation always
applies the full transform ladder (the optimisation level is fixed at 5 in
`obfuscator/opt_levels.py::resolve`; there is no level surface).  The
one-second/~15 KB measurement above predates the excision and described the
skippable build; expect a full-protection build to cost more.  There is no
byte-identical passthrough path by design.

### 5.2 Packed loader build

```bash
NIXON_LOG_REDIRECT=0 PYTHONPATH=$PWD \
  python3 -m obfuscator.core.pipeline build /tmp/hello.py \
    --skip-cloud --package layers=25

python3 /tmp/dist-staging/hello-*/hello_protected.py
```

The packed build writes beside the source, not the current directory and not
`build/` — to `<dirname(source)>/dist-staging/<name>-<epoch>/` by default
(`<dirname(source)>/dist/` with `--in-place`).  For `/tmp/hello.py`, that is
`/tmp/dist-staging/hello-<epoch>/hello_protected.py` (layout re-verified
end-to-end 2026-12-18; the 2026-11-10 measurement: 58 s, 2.8 MB). Without
`--package layers=25`, the default is 100 packaging layers; loader defaults then took
**387 s** on a 2,635-byte payload. Its flags do not overlap with `build.py`'s.

### 5.3 Maximum-security build

```bash
# One-time: generate an issuer seed and keep it out of the repository.
ISSUER_SEED=$(python3 -c 'import secrets; print(secrets.token_hex(32))')

# Issue a token for one customer.
python3 -m obfuscator.licensing issue --key-hex "$ISSUER_SEED" \
  --customer acme --days 30 --features pro --out payload.licence

NIXON_LOG_REDIRECT=0 PYTHONPATH=$PWD \
  python3 -m obfuscator.core.pipeline build payload.py \
    --skip-cloud \
    --watermark NX-MAX-001 \
    --access trial=7d \
    --licence token=payload.licence \
    --package layers=25
```

Measured on a 2,635-byte payload: **69–99 s**, **1.46–8.25 MB** (size varies
between runs), runs with the token and exits 1 without it. The retired `--opt-level`/section-toggle
spellings are omitted: the loader default is already maximum, and the
spellings no longer exist. With the default 100 packaging layers, the same
anti-REA-maximum configuration **did not finish in 600 s** — see
[`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md). Loader defaults alone measured
**387 s** and 3.55 MB. Output includes `nixon_core.so` (in
`<dirname(source)>/dist/`) and the artefact pair in
`<dirname(source)>/dist-staging/<name>-<epoch>/`; no certificate is emitted.

Correction 2026-12-18: the trial/HWID reachability gap this paragraph used
to record is closed — the gates fire in the standard packed-loader artefact,
proven by the enforcement matrix at the validation head: the expired-trial
twin refuses with exit 137 and no output, the wrong-geofence twin likewise,
and a licence-bound build refuses without its token.  The licence token
remains the binding with the richest evidence chain.

### 5.4 Verifying a hardened build

```bash
python3 <dirname(payload)>/dist-staging/payload-*/payload_protected.py
strings <dirname(payload)>/dist-staging/payload-*/payload_protected.py | grep -c NX-WM-001
```

A build whose phase-3 table reports a variant **mismatch** fails (exit 1). A
variant that could not be run is inconclusive and does not fail — a gate that
fires on its own inability to check is not a gate.

---

## 6. What is deterministic, and what is not

| Artefact | Deterministic? | Notes |
|---|---|---|
| Research tables | **Yes** | Explicit seeds, no network |
| Artefact gate | **Yes** | `--seeds` is required for a stable count |
| Tests | **Mostly** | Some tests are host-sensitive; CI covers 3.10–3.14 |
| Product build, no seed | **No, by design** | ~3,650 `secrets` draws per build |
| Product build with `--seed` | **Yes** | Same payload, tool version and flags produce identical bytes (verified) |
| `--skip obfuscate` | **Yes** | Byte-identical copy of the payload |
| Packed loader, no seed | **No, by design** | The entropy authority delegates to `secrets`; full per-build variation |
| Packed loader under `NX_BUILD_SEED` | **Yes** | Byte-identical end to end — pinned in `tests/test_section_split_cli.py` (updated 2026-12-10) |

### 6.1 The build-reproducibility caveat

`--seed` seeds Python's global `random`, the AST transformer's own RNG, its
`secrets` patch, and several AST injectors. **With a fixed seed, the source
emitter now produces byte-identical output for the same payload, tool version,
and flag set.** Measured after the wiring fix: three O4 builds gave 29,802 bytes
each with SHA-256 `50ad8c8007d95dc4…`; two builds with the advanced-protection defaults on
gave 33,170 bytes each; a different seed gave 32,911 bytes.

Until 2026-12-10 this did **not** make the packed loader reproducible: its
blob key, string keys, section keys, timestamps and packaging draws came from
`secrets`/`os.urandom`. That is no longer true — those draws now go through
the seed-aware build-entropy authority, and the seeded packed loader is
byte-identical end to end (§6.2). The `--pin-structure` flag itself was removed in the
2026-12-09 excision; neither structure nor key material is operator-pinnable
outside the seed authority any more.

Before the fix, three `--seed 42` builds differed (29,805 / 29,800 / 29,805
bytes); the first differing line was the string-encryption key. The cause was
that `stage01_obfuscate.py` never passed `seed=` into `build_pipeline`, so the
transformer never ran its `secrets` patch. [`SEED_ARCHITECTURE.md`](SEED_ARCHITECTURE.md)
records the experiment and the fix.

`docs/CHANGELOG.md` carries a dated correction to its old "the flag is gone"
entry. The retired `--randomization-seed` and `--transforms seed=N` spellings no
longer exist; the live inputs are `--seed N` on `scripts/build.py` and the
`NX_BUILD_SEED` environment variable, both of which configure the
build-entropy authority that seeds structure randomisation, speculation, the
CPU-port phase, and every embedded key-material draw.

### 6.2 The packed loader IS byte-reproducible under an opt-in seed — the decision, revised

This subsection previously recorded a deliberate decision **against**
byte-reproducible packed loaders. That decision was reversed on 2026-12-09 by
operator directive, and the reversal is now implemented and pinned. The
reasoning behind the old decision is preserved here because it is still
correct security analysis — it is exactly why the reproducibility seed must
be handled as keying material.

**The trade, then and now.** Byte-identical builds give release engineering
and supply-chain verification an easy integrity story: build twice, compare
hashes, publish the hash. The cost, unchanged:

* **Per-build key uniqueness.** `BLOB_KEY`, the string-encryption key, the
  section keys and the per-section nonces are seed-derived in a reproducible
  build, so two artefacts built with the same seed share their key schedule.
  One recovered key opens every copy of that build — the exact opposite of
  what per-customer key diversity achieves. The mitigation is operational,
  not technical: never reuse a seed across customers, never publish a release
  seed, and treat reproducible builds as verification artefacts rather than
  the per-customer ship artefact when both properties are needed.
* **Nonce reuse across different payloads.** Because the authority derives
  key/nonce material from the seed alone, two *different* payloads built with
  the same seed share material at the same counter positions — the keystream
  hazard MIMOSA-INTAKE-002 records. After the 2026-12-22 remediation,
  section-pack nonces bind key and payload digest and the artifact-core nonce
  is a keyed PRF of the sealed plaintext, so those layers no longer repeat
  across changed payloads under one seed; other seed-derived material still
  does. The contract therefore is: one seed pins one (payload, tool-version,
  flag-set) tuple for verification; it is not a batch constant.
* **Analyst cost.** A frozen build lets a reverse engineer solve one copy and
  apply the solve to every copy of that build. Correct — which is why the
  DEFAULT remains unseeded: with no seed configured the authority delegates
  to `secrets` and per-build diversity is fully preserved (pinned in
  `tests/test_section_split_cli.py::test_unseeded_build_entropy_still_varies`).

**What is now offered.** Both properties, as an explicit operator choice:

| Property | How it is established |
|---|---|
| Same input program behaves the same | The suite builds a payload, runs the artefact and asserts its observable output; `test_pipeline_loader_e2e.py` and the `security-artifact.yml` real-artefact jobs do this in fresh processes |
| Seeded builds are byte-identical end to end | `NX_BUILD_SEED` pins every build-time key, nonce, build id and packaging byte through `obfuscator/build_entropy.py` (SHA-512 counter mode, per-purpose domain separation); pinned in `tests/test_section_split_cli.py::test_seeded_builds_are_byte_reproducible`, including execution of the artefact |
| Unseeded builds keep full diversity | The authority delegates to `secrets`/`os.urandom` when no seed is configured; nothing about the default posture was weakened |
| Released artefacts are attributable | The signed build manifest records the payload hash, the tool identity and the full provenance tuple; reproducible rebuilds now add a byte comparison on top of, not instead of, that chain |
| Artefact-runtime entropy stays random | TOTP challenges, secure temp names, remote-execution nonces and licence handshakes execute inside the running artefact, were never part of its bytes, and remain OS-random even in seeded builds |

**What this costs, stated plainly.** A seeded artefact's keys are seed-derived
by construction — there is no way around that, it is what reproducibility
means. Anyone holding the seed can recompute the artefact's key schedule. The
seed is therefore keying material: never commit it, never publish it, never
reuse it across customers or payloads. Reproducible-build verification and
per-copy key diversity remain in tension when both are needed for the same
artefact; the resolution is to separate the artefacts, not to weaken either
path.

---

## 7. CI

Fourteen workflows fan out from `all-checks.yml`. The ones that matter for
reproduction:

| Workflow | What it covers |
|---|---|
| `ci.yml` | Full suite on Ubuntu × Python 3.10–3.14; `pip-audit` gate |
| `portable-build-matrix.yml` | 3 OSes × 3.10–3.14, payload types, audits |
| `portable-deep-matrix.yml` | 12 configurations, 8 isolated packing flags, 12 isolated ladder transforms |
| `flag-isolation.yml` | One flag at a time; PASS/FAIL/CONFLICT/CATALOGUE/NONSTANDALONE/SLOW |
| `security-artifact.yml` | Real artefacts, fresh processes, strip/tamper probes |
| `codeql.yml` | Static analysis |

A hosted job that compiles or unit-tests a gate is **adversarial testing**, not
deployment validation. `THREAT_MODEL.md` caps every row except the watermark at
`ADVERSARIAL_TESTED` for this reason.

---

## 8. What cannot be reproduced here

| Item | Why |
|---|---|
| The paper's build-spread sizes (30,424 … 34,208) | No seed set or command is committed; the paper gives a description, not a reproduction |
| Analyst time | No human study exists |
| Independent specification at scale | Six blind tasks, two load-bearing; a corpus needs more authors |
| Sealed reports | They live outside the repository |
| Full suite on another machine | CI covers Linux; host-specific tests exist |
| The H0–H5 pilot's intended arms | The runner always used variant ID 0; a corrected rerun is future work |
| Counter-REA / deception effect on an analyst | No adversary-in-the-loop measurement exists |

These are the gaps. [`LIMITATIONS.md`](LIMITATIONS.md) says what would close
each one.

---

## 9. `nx-crypto-v2` profile reproducibility (2026-12-21)

The built-in `nx-crypto-v2` native profile deliberately draws a fresh
OS-random 96-bit nonce for every envelope, so repeated builds are semantically
equivalent but not byte-identical. Deterministic reproducibility of the construction is
provided by `tests/fixtures/crypto_profile_v2_vectors.json` (RFC 5869/8439
vectors and deterministic test-only envelope/key-schedule vectors) and
`tests/test_crypto_profile_v2.py`. The reproducible example build procedure is
`scripts/build_crypto_v2_example.py` with payload `examples/crypto_v2_demo.py`
(evidence: `docs/evidence/crypto_profile_v2/example_build.json`). Seeded builds
still derive deterministic key material through the build entropy authority,
but v2 nonces remain random; seed reuse across releases remains prohibited.
Historical G2/default-profile reproducibility is unchanged.
