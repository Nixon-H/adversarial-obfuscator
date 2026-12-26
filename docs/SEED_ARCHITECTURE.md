# Seed Architecture and Randomness Audit

**Status:** current audit, 2026-11-10, **amended 2026-12-10**. It distinguishes
four things the CLI and documentation had been conflating: a
**reproducibility seed**, a **randomisation seed**, a **structure pin**, and
**cryptographic key material**.

**2026-12-10 amendment.** The central taxonomy below was written when no seed
reached any key material. That stopped being true when the build-entropy
authority (`obfuscator/build_entropy.py`) was introduced: under a configured
seed (`NX_BUILD_SEED`, or `--seed` on `scripts/build.py`, which now configures
the authority before the heavy imports run), every build-time key, nonce,
build id and packaging byte frozen into the loader artefact is derived from
the seed, and two `python -m obfuscator.core.pipeline build` runs emit
byte-identical artefacts (pinned end-to-end in
`tests/test_section_split_cli.py`). The security consequence inverts the old
headline: **a configured reproducibility seed IS keying material** — it
determines the artefact's key schedule and must never be published for a
release build. With no seed configured nothing changed: the authority
delegates to `secrets` and builds keep full per-build variation. Sections
marked [*amended*] below carry the corrected contract; measurements in §5
remain accurate for the layer they measured.

**2026-12-22 enforcement amendment.** The operator-local seed-use ledger now
serializes concurrent builders with a file lock, rejects cross-artifact reuse,
and rejects same-artifact/same-seed rebuilds unless `NIXON_REPRODUCIBLE=1`
explicitly selects reproducibility/debug mode. Multiprocess and forked-child
nonce tests were added in `tests/test_crypto_profile_v2.py`; they cover only
the tested workloads, not a global cross-host nonce/seed guarantee. Extended
AI-assisted QEMU/TCG evidence now shows bounded same-host memory-state restore
reuse when VM generation ID is absent and no reuse in vmgenid-enabled controls
with a fresh restore GUID. Same-host loopback live-network migration followed
by a deliberate execution-fork control repeated randomness without vmgenid or
with a fixed same GUID (3/3 each) but not with fresh auto destination GUIDs
(0/3); cross-host behavior remains untested. See
`docs/CRYPTO_ARCHITECTURE_V2.md` §7 and `docs/EXTERNAL_SECURITY_REVIEW.md`
for the remaining independent-review boundary.

**2026-12-20 benchmark tooling note.** `re-bench/tools/build_absolute.py` no
longer hard-codes a build seed: an unseeded benchmark build is allowed, and
when reproducible benchmark builds supply `ABSMAX_BUILD_SEED` the tool
enforces a minimum 128-bit numerical-width and character-diversity format
heuristic (decimal or at least 32 hexadecimal digits, normalized to decimal;
this is explicitly not an entropy estimator, so release seeds must
independently come from a CSPRNG), rejects malformed/low-diversity values,
refuses cross-artifact reuse via an operator-local SHA-256 fingerprint ledger
(values never stored), records only non-sensitive `build_seed_configured`/
`build_seed_policy` metadata, and lists `NX_BUILD_SEED` among redacted
environment values. The same policy is enforced at the common release build
boundary when release/provenance mode is enabled. Historical G2/stage-3
evidence reused one 8-digit seed across 13 local build-command records; the
paper withholds the value and discloses the build-observer lane grant as a
benchmark limitation. `paper/artifact/build_seed_relationship_audit.json`
recomputes non-reversible effective-key fingerprints for the 12 distinct
historical builds sharing that seed: all 12 effective native-payload keys are
distinct, so no final-key reuse was detected (each build had fresh operator
secret material). Ten records map to a recorded `artifact_sha256`; two
baseline builds (`absolute`, `maximum-packed`) exited rc=1 before artifact
selection and are marked recomputation-only without binary hash linkage. The
inactive artifact-core ChaCha20-Poly1305 path remains separately unreviewed,
and the active NXS1 stream envelope is unauthenticated/malleable (see
`docs/CRYPTO_REVIEW.md` §2.11). The combined obfuscator-source-plus-build-seed attacker
position was not measured and remains an unmeasured limitation; deterministic
replay tests pin that seeded builds reproduce key/nonce draws while the
operator release pin and seal shard are still required for decryption. In the
active NXS1 profile the nonce is `SHA256("nx-stream-nonce:" || effective_key ||
context || SHA256(plaintext))[:16]`: distinct effective keys change the nonce
input, whereas identical key/context/plaintext repeats the ciphertext. The 12
shared-seed historical builds had 12 distinct effective-key fingerprints and
no detected same-key NXS1 nonce reuse; seed reuse remains prohibited because
it deterministically drives build-time draws and can reproduce artifacts when
other operator inputs match (equality leakage), not because a two-time-pad key
reuse was demonstrated.

**2026-12-19 amendment (F-1 stage 3).**  The release pin
(`NIXON_RELEASE_PIN`, with legacy run-time alias `NIXON_PROVENANCE_PUBKEY`) is
not a seed and not derivable from one: it is an independent operator secret
mixed into payload key derivation as `sha256("nx-release-pin:" + pin)`. It
is key material in exactly the sense the authority governs: same-seed builds
with the same pin are byte-identical, while licence+shard without the pin
derives a wrong key. The pin value never ships in the artefact; only
`sha256(pin)` is embedded as the execution commitment.

**2026-12-18 amendment.** The control surface this audit enumerated no longer
exists as described: `--transforms seed=N` and `--pin-structure` were removed
in the 2026-12-09 weakening excision (protection is never optional; nothing
that reduces security exists as an option at all).  The live seeding inputs
are exactly two: `--seed N` on `scripts/build.py` and the `NX_BUILD_SEED`
environment variable, both of which configure the build-entropy authority.
Sections 3.2/3.5 and the retired rows of the at-a-glance table below are
kept as the historical record of how the seeding taxonomy evolved; read them
as history, not as a callable interface.  Since 2026-12-18 the authority
covers the complete embedded-entropy surface — including the gate-embedding
paths (watermark/TOTP/trial/hwid), the entropy-TLV pads, function-intent
renaming, the native payload key schedule, and the `scripts/build.py` stage
transforms — verified byte-identical across independent same-seed builds of
the full premier gated shape.

Scope: `scripts/build.py`, `obfuscator/core/pipeline.py`, and every consumer
reachable from them. The audit is static (parser + consumer tracing) plus the
experiments in §5. It does not claim that every RNG draw in the tree has been
enumerated.

Related: [`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md),
[`REPRODUCIBILITY.md`](REPRODUCIBILITY.md), [`TRANSFORMS.md`](TRANSFORMS.md).

---

## 1. The inputs, at a glance

| Input | Parser | Default | What it actually controls | What it does **not** control |
|---|---|---|---|---|
| `--seed N` | `scripts/build.py` only | `None` | Seeds Python's global `random` before heavy imports; threaded into decoy, anti-REA, adversarial, provenance and fingerprint stages; **configures the build-entropy authority** [*amended*] | When configured it DOES cover string-encryption keys, blob keys and build-time `secrets` draws through the authority — it is keying material [*amended*] |
| ~~`--transforms seed=N`~~ **removed 2026-12-09** | — | — | historical: structure randomisation, speculation, CPU-port phase — now seeded through `--seed`/`NX_BUILD_SEED` | — |
| `SEED` / `NIXON_SEED` | environment | unset | Fallback for `--transforms seed=N` only; `NIXON_SEED` is checked first, explicit flag wins | `--seed`; the packed loader |
| `NX_BUILD_SEED` | environment, CI only | unset | The reproducibility lever for `python -m obfuscator.core.pipeline build`: seeds global `random` before the emitter modules import AND activates the build-entropy authority for every build-time key/nonce/packaging draw — two builds under it are byte-identical [*amended*] | Artefact-runtime entropy (TOTP, temp names, licence handshakes), which correctly stays OS-random |
| `--build-id STR` | `scripts/build.py` only | `""` (random per build) | Seeds the **semantic-lowering native kernel** symbol map when `--package pytoc` is used; recorded in the manifest/signature sidecar | The rest of the build; it does not make the artefact byte-reproducible |
| `--access lock-hwid=STR` | packed loader only | `""` | Registers a licence for a target HWID and seeds the **polymorphic-map / poly-VM RNG** only | The blob key, string keys, or the whole build — it is not a build-determinism seed |
| ~~`--pin-structure`~~ **removed 2026-12-09** | — | — | historical: pinned emitter-only draws; structure pinning is no longer operator-requestable at all | — |
| `secrets` / `os.urandom` | internal | always | Unseeded builds: everything below, unchanged. Seeded builds: only artefact-runtime entropy and the few draws the authority does not own | Build-time key/nonce material is user-seeded through the authority when a seed is configured [*amended*] |

The distinction that matters:

- A **seed** selects a reproducible sequence for *structural choices*.
- A **key** is secret material used to encrypt or authenticate.
- A **salt** is public, domain-separating material; it is not a secret.

`--seed`, `--transforms seed=N`, `--build-id`, and `--access lock-hwid=STR`
are seed-like inputs. [*amended*] One of them is no longer key-neutral: a
configured `--seed`/`NX_BUILD_SEED` determines the artefact's build-time key
schedule through the entropy authority, so the seed itself must be handled as
keying material. `--transforms seed=N`, `--build-id` and
`--access lock-hwid=STR` remain non-key structural inputs.

---

## 2. Why the seeds exist

Builds are deliberately unique: the same payload built twice should not produce
the same artefact, because identical builds let an attacker reuse one analysis
across every customer. Randomisation is the mechanism.

That creates an engineering problem: a CI failure must be reconstructible.
Without a seed, two runs of the same command produce different transform
orders, decoy names, and string keys, so a failure cannot be replayed. The
seeds exist to make **debugging** possible, not to add security.

The implementation history is visible in the code comments:

- `stage09_adversarial.py` records that `hash()` of a string is randomised per
  process, so the same payload produced different adversarial injections and a
  CI failure could never be rebuilt; `--seed` replaced the hash.
- `stage10_provenance.py` records the same defect for provenance poisoning,
  which also carried machine-specific absolute paths into the seed.
- `scripts/build.py` seeds `random` so the transform order is pinned; the
  comment says this is why a flag could pass locally and fail in CI.
- `scripts/stages/stage01_obfuscate.py` threads `--seed` into transform
  options because `decoys` was the only level-3 addition and fell back to
  `secrets.SystemRandom()`.

These are reproducibility fixes. They are not security features.

---

## 3. Generation, initialisation, and propagation

### 3.1 `--seed`: the AST reproducibility seed

```
argparse --seed N
  └─ main(): random.seed(N)                       # global Python RNG
  └─ stage01_obfuscate(extra_options["seed"]=N)
       ├─ SemanticDecoyApiInjector(seed=N)
       ├─ AntiReaInjector(seed=N)
       └─ build_pipeline(source, seed=N, extra_options=...)
  └─ stage09_adversarial: seed = N & 0xFFFFFFFF
  └─ stage10_provenance:  seed = N & 0xFFFFFFFF
  └─ LLMFingerprinter(seed=N)
  └─ ReasoningLoopInjector(seed=_stage_seed(opts))
  └─ FunctionIntentObfuscator(seed=_stage_seed(opts))
```

`_stage_seed(opts)` derives a per-stage value:
`sha256("stage:<N>")[:8]`, so two stages do not share one stream. Without
`--seed` it returns `secrets.randbits(32)`.

**Previously a gap, now fixed.** `stage01_obfuscate.py` called
`build_pipeline(source, mba_validator=..., extra_options=extra_opts)` without
passing `seed=`. `ObfuscationTransformer` therefore had `self.seed is None`, so
its `_patch_secrets()` branch was skipped and string keys stayed random. The
call now passes `seed=getattr(opts, "seed", None)`, so the transformer seeds
its own RNG and patches `secrets` for the duration of the AST transform.

### 3.2 `--transforms seed=N`: the structural seed

```
--transforms seed=N  (one token of the --transforms flag)
  └─ if flag absent: NIXON_SEED, then SEED
  └─ obfuscate_with_speculation(seed=N)       # unconditional since 2026-12-08
  └─ struct randomization sidecar (seed=N)    # research sidecar, not the pipeline
  └─ phase_cpu_port(seed=N)                   # only with --research cpu-port
```

It is passed explicitly to three phases. It does **not** call `random.seed`,
does not reach `ObfuscationTransformer`, and has no effect on a default build
where those three phases are off. The environment fallback is implemented in
`main()` and prefers the explicit flag.

### 3.3 `--build-id`: the lowering-kernel seed

```
argparse --build-id STR
  └─ stage06_package: recorded in the build manifest / signature sidecar
  └─ if --package pytoc and --lowering:
         seed = STR.encode() or os.urandom(16)
         build_kernel(..., seed)
```

The kernel generator derives per-build symbol names and its operation map from
this seed, so two builds with the same `--build-id` lower identically **on the
`--package pytoc` path**. The rest of the artefact still draws keys and names
from other sources. An empty `--build-id` means fresh entropy, not a stable
default.

**Measured.** With `--lowering io --package pytoc --build-id bid-test-001`,
two builds
(~16 s each) produced the same kernel module name
`_nxk_7f07964c0267.cpython-313-x86_64-linux-gnu.so`; `bid-other-002` produced
`_nxk_709896e7f218…`. The kernel swap had been silently skipped because
`build.py` used `ast.Name` while importing the module as `_ka`; that is fixed,
and the swapped artefact runs with the native `_nxk_*` import (verified).

### 3.4 `--access lock-hwid=STR`: not a build seed

The HWID string is used for two things:

1. `watermark_seed = HWID.encode()`; `sha256(watermark_seed)` seeds
   `generate_polymorphic_map` and the poly-VM context.
2. A licence registration for the target HWID (`deployer.add_license`).

The blob key is still `secrets`/`os.urandom`; per-string keys are still
`secrets`; the build timestamp is still wall-clock. The HWID is usually
low-entropy and often visible to the customer. It is not a secret and is not a
substitute for a cryptographic seed. (The retired per-knob spelling's help
text once claimed it "seeds the build deterministically"; the consolidated
`--access` help makes no such claim, and the code never did it.)

**Measured.** Two `--fast --package layers=1 --access lock-hwid=TEST-HWID-001`
builds took
25 s and 24 s and produced 3,701,015 and 10,105,871 bytes with different
hashes. Both artefacts ran. The flag seeds the loader map, not the build.

### 3.5 `--pin-structure`: a debugging pin, not a reproducible build

`build_project()` seeds `random` with `0x5EED`, installs a structure RNG, fixes
the marker token and part prefix, regenerates variable names, and fixes the
build timestamp to `1700000000`. Key material is explicitly not pinned. The
flag's help says "artefacts are not byte-identical"; §5 confirms it.

### 3.6 What is **not** seeded [*amended*]

As of 2026-12-10 the list below is the answer for an **unseeded** build only.
Every item is derived from the configured seed through the build-entropy
authority when `NX_BUILD_SEED`/`--seed` is set:

- the hybrid-loader blob key and its XOR shares;
- per-string ChaCha20 keys and nonces;
- section-split nonces and the effective-key salt;
- VM seeds (`secrets.randbelow(256)`);
- the runtime key (`secrets.token_hex(16)`);
- the random `build_id` used when `--build-id` is absent.

`EMITTER_PIPELINE.md` measures roughly **3,650 `secrets` draws per build**. A
reproducible build needs one RNG threaded through the emitters, not a seeding
patch on top — that is exactly the authority's design: SHA-512 counter mode
over `(seed, purpose, call counter, block counter)` with mandatory
length-framed domain separation per consumer, real `secrets` when unseeded.
What remains outside the seed even when one is configured: entropy drawn at
artefact *runtime* (TOTP challenges, secure temp names, remote-execution
nonces, licence handshake material), which is correct — those bytes never
participate in the artefact.

---

## 4. Consumers and their seed source

| Consumer | Seed source | Effect |
|---|---|---|
| `random`-based AST transforms (`SymbolRenamer`, `EnhancedJunkInserter`, opaque predicates) | global `random.seed(--seed)` | Same seed → same choices; different seed → different structure |
| `SemanticDecoyApiInjector` | `--seed` via options | Decoy count/names |
| `AntiReaInjector` | `--seed` via options | Chaff and decoy call graph |
| `inject_adversarial_code` (phase09) | `--seed` or `secrets.token_bytes(4)` | Prompt injection / dead code |
| `ProvenancePoisoner` (phase10) | `--seed` or `secrets.token_bytes(4)` | Poisoned provenance |
| `LLMFingerprinter` | `--seed` or `secrets.randbits(32)` | Fingerprint model/placement |
| `ReasoningLoopInjector`, `FunctionIntentObfuscator` | `_stage_seed(--seed)` | Stage-local stream |
| `StringLiteralObfuscator` | authority-patched `secrets` at the `apply_ast_mutation` boundary when seeded; raw `secrets` otherwise | Reproducible under a configured seed [*amended*] |
| `obfuscate_with_speculation` | `--transforms seed=N` or `0xCAFEBABE` | Speculation shapes |
| `phase_struct_randomization` | `--transforms seed=N` | Stack/heap/register randomisation |
| `phase_cpu_port` | `--transforms seed=N` | CPU-port variants |
| `build_kernel` | `--build-id` or `os.urandom(16)` | Lowering-kernel symbols |
| `generate_polymorphic_map` / poly-VM | `sha256(--access lock-hwid=STR)` or `secrets` | Loader map/VM only |
| Blob key, section keys, runtime key | build-entropy authority: seed-derived when seeded, `secrets`/`os.urandom` when unseeded | Cryptographic material — seed-derived BY DESIGN under a reproducibility seed, which is why the seed is keying material [*amended*] |

---

## 5. Determinism experiments

All builds used `tests/fixtures/portable/constructs_source.py` (2,635 bytes;
dataclass, `match`, closures, generators, descriptors, async). AST-only builds
used `--skip irgen llvmgen encrypt relay extras` (one `--skip` flag with
space-separated stage names — repeating `--skip` overwrites earlier tokens);
the O4 runs also used `--exclude advanced-protection` to remove the advanced-protection
default features. Loader builds used `--skip-cloud --package layers=25`.

### 5.1 Same `--seed`, three times (after the wiring fix)

| Run | Bytes | SHA-256 (first 16) |
|---|---|---|
| 1 | 29,802 | `50ad8c8007d95dc4` |
| 2 | 29,802 | `50ad8c8007d95dc4` |
| 3 | 29,802 | `50ad8c8007d95dc4` |

**Byte-identical.** With the advanced-protection defaults left on (no
`--exclude advanced-protection`), two runs were also identical: 33,170 bytes,
`afec29a51c5de499…`. A different seed (`43`) produced 32,911 bytes and a
different hash, which is the expected direction.

Before the fix the same experiment gave 29,805 / 29,800 / 29,805 bytes. The
first differing line was the string-encryption key:

```
_nx_k = bytes([142, 235, 0, 31, ...])   # run A
_nx_k = bytes([196, 191, 216, 51, ...]) # run B
```

The cause was §3.1: the transformer had no seed, so its `secrets` patch never
ran. Passing `seed=` into `build_pipeline` removed the difference; no key
material was weakened (keys are still per-build random when no seed is given).

### 5.2 No seed, three times

| Run | Bytes | SHA-256 (first 16) |
|---|---|---|
| 1 | 30,099 | `373da0fd319d1c72` |
| 2 | 30,904 | `cff66d71fbe3a193` |
| 3 | 28,973 | `f5c10ff461e6a576` |

Unseeded builds vary by hundreds of bytes and by transform choices. `--seed`
now makes them reproducible for the same payload, tool version, and flag set;
without it the per-build diversity is preserved.

### 5.3 `--transforms seed=N` alone

Two O4 runs with `--transforms seed=42` produced 35,840 and 37,009 bytes and
different hashes. This is expected: the flag reaches none of the default AST
phases.

### 5.4 `--pin-structure`, two loader builds

Two `--fast --package layers=25 --pin-structure` builds took 39 s each and produced
1,882,254 and 1,882,385 bytes with different hashes. Structure is pinned; key
material is not. The flag's help says exactly this.

### 5.5 `--skip obfuscate` is the true no-op

A `--skip obfuscate irgen llvmgen encrypt relay
extras` build produced 2,635 bytes, byte-identical to the source
(`diff` clean). This — not `--opt-level 0` — is the copy path.

### 5.6 `--opt-level 0` is not a copy

O0 with `--exclude advanced-protection` produced 6,282 bytes from a 2,635-byte source.
Always-on passes renamed symbols (`_nixon_…`), added a checksum table and
`_nx_verify`, and sealed strings. The ladder is off; the pipeline is not.

---

## 6. Security implications

### 6.1 Seeds are not keys — except the reproducibility seed, which now is [*amended*]

No key is derived from `--transforms seed=N`, `--build-id`, or
`--access lock-hwid=STR`; those remain structural inputs. The
reproducibility seed is different as of 2026-12-10: when `NX_BUILD_SEED` or
`--seed` is configured, blob keys, string keys, section keys, nonces and the
runtime key are all SHA-512-derived from it through the authority. That is
not an accident or a misuse — it is the only way a byte-reproducible
artefact can exist at all — but it means **the seed is keying material**: an
attacker with the seed can reproduce the artefact's key schedule byte for
byte. Do not publish a release seed, do not commit one, and do not reuse one
across customers: two different payloads built with the same seed share key
material at the same counter positions, which is precisely the keystream-reuse
hazard MIMOSA-INTAKE-002 records for pinned nonces. After the 2026-12-22
remediation, section-pack nonces bind both the key and the payload digest and
the artifact-core nonce is a keyed PRF of the sealed plaintext, so those two
layers no longer repeat across changed payloads under one seed; other
seed-derived transforms and keys still do. When no seed is configured nothing
is seed-derived; key material comes from `secrets`/`os.urandom` as before.

### 6.2 A fixed seed reduces diversity

A known seed makes the structural choices reproducible: transform order, decoy
placement, rename scheme, dead-code shapes. If an attacker knows the payload,
the tool version, and the seed, they can reproduce the structure without
running the build. That does not reveal the keys, but it removes the
per-build diversity the seed was meant to coordinate.

**Production guidance:** do not ship `--seed` or `--transforms seed=N` in the
customer build path. Keep them for a debug/reproducibility channel. If a
release needs both reproducibility and diversity, separate the two: a
reproducible build is a debugging artefact, not the customer artefact.

### 6.3 Seed reuse creates fingerprints

Two customers built with the same `--seed` share the structural fingerprint:
the same rename scheme, decoy templates, and transform order. That lets an
attacker who has one build predict the other's structure. It is a
correlation risk, not a key compromise.

### 6.4 `--build-id` is public

The build id is recorded in the manifest/signature sidecar and embedded in the
loader (`_NX_BUILD_ID`). It salts the effective key (`xor(key,
sha256(build_id))`), but it is **not** secret: an attacker who extracts it
still needs the raw key. Its security function is integrity — a tampered build
id produces the wrong key — not confidentiality. Do not treat it as a secret.

### 6.5 `--access lock-hwid=STR` is low-entropy and not a key

A HWID is often derived from visible hardware identifiers. Using it as a PRNG
seed for the polymorphic maps makes those maps reproducible for a known HWID;
it does not protect the payload key. The licence registration is a separate
access-control function.

### 6.6 Environment leakage

`SEED` and `NIXON_SEED` are environment variables. They appear in CI logs,
process listings, container metadata, and crash dumps. They are not secrets.
The same is true of `--seed` on a command line. Do not put a credential in a
seed variable.

### 6.7 What an attacker gains from a known seed

| Capability | With a known seed |
|---|---|
| Reproduce transform order and decoy placement | **Yes**, for the same payload/version |
| Reproduce symbol rename scheme | **Yes** — the transformer patches `secrets` while seeded |
| Derive the blob key | **Yes, when the build was seeded** — that is what byte-reproducibility means [*amended*]; **No** for unseeded builds |
| Derive string keys | **Yes for a seeded build** [*amended*] — the authority derives session key and per-string nonces from the seed |
| Bypass licence binding | **No** — token key material is separate |
| Predict the next build's keys | **Only if the next build reuses a seed** — never reuse one [*amended*] |

---

## 7. Known gaps

- The `--package pytoc` + `--build-id` kernel path is traced statically, not measured
  end-to-end in this audit.
- The RNG inventory is not exhaustive. `EMITTER_PIPELINE.md` records ~3,650
  `secrets` draws per build; a full call-site census would be a separate task.
- `--pin-structure` remains partial by design: it pins structure, not key
  material (two builds differed). `--seed` is now fully deterministic for the
  same payload/tool/flag set; see §5.1.

---

## 8. Recommendations

1. **Never use a structural seed as a key — and treat the reproducibility
   seed as keying material.** `--transforms seed=N`/`--build-id`/HWID inputs
   must never protect anything. A configured `NX_BUILD_SEED`/`--seed` is the
   opposite case: it IS the artefact's key schedule, so store it like a
   signing key, never publish it, never reuse it across customers, and prefer
   rotating it per release. [*amended*]
2. **Do not enable seeds in production builds.** Use them only for a
   reproducible debug channel, and label those artefacts as such.
3. **Do not reuse one seed across customers.** If a customer build needs
   structural stability, derive a per-customer structural seed from the
   customer identity and keep it separate from key material.
4. **Treat `--build-id` as public metadata.** Pin it per release, not per
   customer; use `--licence salt=STRING` or `--licence token=FILE` for binding.
5. **Do not rely on `--access lock-hwid=STR` as a seed.** It seeds the loader map only and
   its input is low-entropy.
6. **If reproducibility is required**, set `NX_BUILD_SEED` (loader pipeline)
   or pass `--seed` (native pipeline), and record the payload hash, tool
   version, and exact flag set. Byte-identical rebuilds of the packed loader
   are pinned end-to-end in `tests/test_section_split_cli.py`. Because the
   seed determines artefact keys, a reproducible build is a verification
   artefact: if the release also needs per-copy key diversity, ship unseeded
   builds to customers and use the seeded rebuild only to verify the supply
   chain. `--pin-structure` remains structure-only. [*amended*]
7. **Built-in `nx-crypto-v2` native profile.** Native builds use v2 by
   default with no flag; key material still comes from the build entropy
   authority (deterministic under a configured seed), but every NXAE2 envelope
   draws a fresh OS-random 96-bit nonce. Seeded v2 builds are therefore not byte-identical; deterministic
   vectors are in `tests/fixtures/crypto_profile_v2_vectors.json`. Treat the
   seed with the same secrecy/reuse rules as above. See
   `docs/CRYPTO_KEY_LIFECYCLE_V2.md` and `docs/CRYPTO_V2_PERF_REPORT.md`.
