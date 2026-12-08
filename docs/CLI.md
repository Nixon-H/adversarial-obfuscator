# Command-Line Reference

`shadow-compiler 2.0.0` has two entry points. They do not share a flag set, and
they write to different places.

| Entry point | Output | What it is for |
|---|---|---|
| `python3 scripts/build.py --payload P` | `build/<name>_obfuscated.py` | the source emitter: AST ladder, semantic lowering, IR/LLVM, encryption, packaging |
| `python3 -m obfuscator.core.pipeline build P` | `<dirname(P)>/dist/<name>_protected.py` (+ `_dbg`), `nixon_core.so`, cert | the packed loader: counter-REA, section splitting, licensing, attestation |

For task-oriented examples, see [`USER_GUIDE.md`](USER_GUIDE.md). For the
minimum build with no toolchain, see the quick start in
[`../README.md`](../README.md). For what each feature *is*, see
[`FEATURES.md`](FEATURES.md); this document is the spelling and default
authority, not the mechanism catalog.

Verified against the live parsers on 2026-12-08.

## Which entry point do I want?

- **AST/advanced-protection obfuscation only, no external toolchain:** `scripts/build.py`
  with `--skip irgen llvmgen encrypt relay extras generate-payload-h` (the stages
  are unified under one `--skip` flag since the 2026-11-12 flag consolidation —
  there are no per-stage `--skip-*` spellings). Advanced-protection features from
  `config/default.json` still run; there is no longer any way to exclude them
  (see the next section).
- **Full source pipeline (IR, LLVM, encryption, Rust relay):**
  `scripts/build.py` without the skips; needs `cargo`, `gcc`, `llc`.
- **Licensing, trial, HWID, watermark, section splitting, loader gates:** the
  packed loader (`python3 -m obfuscator.core.pipeline build`). The source
  emitter has no payload key, so it refuses those flags — `--access` on
  `scripts/build.py` is a hard error with a pointer to the loader CLI, not a
  silent no-op.

`-o` on `scripts/build.py` is a staging path, not the final output. The artefact
is always packaged as `build/<payload>_obfuscated.py`; writing outside the build
directory is refused unless `--force-output` is given.

`scripts/build.py` sets `NIXON_LOG_REDIRECT=0` itself, so a plain build prints
to the console. The loader CLI writes `build.log` unless you set
`NIXON_LOG_REDIRECT=0`.

## The security-default posture (2026-12-08)

The first security-default increment (commits `f96dfa03`, `dd9bf835`) inverted
the control philosophy: **protection is not optional**. A protection tool whose
strongest posture is opt-in ships the weakest posture to every user who does not
read the whole manual, so the defaults are now the protected artefact and the
remaining controls select cost tradeoffs, not protection removal.

Unconditional in every build, on both pipelines:

- the data-layout obfuscation pass (level 3), the function-intent renaming pass,
  and the speculation-resistant pass — these existed as opt-in `--transforms`
  tokens before the increment and are now simply part of the pipeline;
- the advanced-protection feature set from `config/default.json`;
- the six canonical AST base transforms at the default ladder level (O5);
- counter-REA shields at `maximum` intensity (both pipelines);
- semantic lowering with family spec `all` — every implemented lowering family;
- SMT semantic validation in the non-fatal mode (source emitter);
- function-level virtualisation (`--vm-dispatch`, default `alternate` in the
  native pipeline) — there is no off opt-out; the family selectors `a`, `b`,
  `alternate` choose the dispatcher shape and anything else fails closed.

Deleted because they existed purely to weaken security posture:

- the retired `--no-cfg-flatten` and `--no-opaque-predicates` opt-outs, plus the
  retired `--no-bogus-exceptions`, `--no-mba-subs`, `--no-fragment-strings`, and
  retired `--no-unicode-ids` per-transform opt-outs;
- the retired `--exclude transforms.*` and `--exclude advanced-protection`
  escape families;
- the retired protection tokens `data`, `data-level`, `function-intent`,
  `speculation`, `struct`, and `struct-level` under the loader's `--transforms`
  (what remains there is operational: `remote*`, `string-key-env` — see the
  generated loader table);
- the retired `--transforms` flag on `scripts/build.py` itself (the native
  pipeline never had operational tokens to keep).

What still legitimately weakens a build, by design:

- `--opt-level` below 5 is the informed-choice ladder: it resolves fewer of the
  17 canonical transform bits (semantics below). O0 is the explicit minimal
  debug tier, not a silent default.
- `--lowering none` / `--lowering -family` is the documented cost-tradeoff
  opt-out: lowering is measured at 1.46×–3.84× per-op overhead
  (`scripts/benchmark/lowering_perf.py`), and a performance-critical payload may
  deliberately pay less.
- `--validate false` opts out of the SMT validation *cost* (the assurance, not
  a protection pass).
- `--anti-rea-level stealth|balanced|off` and `--exclude rea.FAMILY` lower or
  selectively disable the *deception* layers — counter-REA is a time-wasting
  objective, not a cryptographic boundary, so per-family control remains.
- `--exclude integrity.snapshot` / `integrity.stdlib-audit` /
  `integrity.audit-hook` on the loader omit one default-on integrity gate each.

The `obfuscate` subcommand's weakest-posture trap is closed (`dd9bf835`): the
bare invocation used to write explicit `False` for the six transform flags into
the options dict, overriding the transformer's secure defaults, so the command
that looked like the safe one produced the weakest output in the product. The
flags are deleted; the transforms are unconditional there too.

## `--opt-level` semantics (O0–O5)

The ladder is defined in `obfuscator/opt_levels.py::resolve` over the 17
canonical flags in `obfuscator/opt_levels.py::ALL_FLAGS` — six pipeline base
flags plus eleven extras. Levels are monotonic: each is a superset of the
previous one. [`FEATURES.md`](FEATURES.md) §3.1 maps each canonical flag to its
implementing transform; the membership table is:

| Level | Name | Base flags (6) | Extra flags enabled |
|---|---|---|---|
| 0 | none | all off | none |
| 1 | safe | all on | `minify` |
| 2 | balanced | all on | + `junk`, `const_unfold`, `call_indirection`, `reflection` |
| 3 | strong | all on | + `decoys` |
| 4 | recommended | all on | + `dataflow`, `provenance` |
| 5 | aggressive | all on | + `watermark`, `variant_pool`, `fragmentation` (all 11 extras) |

The six base flags are `cfg_flatten`, `opaque_predicates`, `bogus_exceptions`,
`mba_subs`, `fragment_strings`, `unicode_ids`. An honest caveat from the
implementation: the top four extras (`watermark`, `variant_pool`,
`fragmentation`, `provenance`) are *feature-family bits* whose realisation
depends on downstream stages, so O4 and O5 are close in byte-level effect on the
source emitter today; the benchmark maximum-posture lanes build at O5 and the
default follows them.

How the level applies differs by entry point:

- **`scripts/build.py`:** `--opt-level` defaults to **5** since 2026-12-08
  (previously 4), so a bare build is the maximum ladder. Because the default is
  always set, the ladder decides all 17 canonical bits in every emitter build;
  explicit per-transform flags no longer exist to override it.
- **The packed loader:** `--opt-level` defaults to *absent*, and an absent level
  applies the **full transform set** (the loader's historical behaviour).
  Passing a level re-resolves the 17 ladder-controlled bits from it — so
  `--opt-level 5` on the loader is redundant, and `--opt-level 0` is the
  explicit minimal debug tier there as well. Flags the ladder does not control
  (the loader's structural requirements) are untouched either way.
- **`obfuscate` subcommand:** same rule — a level decides the canonical flags;
  without it the unconditional defaults apply.
- Level 0 also resolves `vm_dispatch` off (the explicit minimal tier), but the
  always-on correctness/packaging passes still change bytes: `--opt-level 0` is
  **not** a byte-identical copy. `--skip obfuscate` is the copy path.

## The `--verify` lane namespace

`scripts/build.py --verify NAME [NAME ...]` runs verification, measurement, and
reporting lanes. **A report is not protection**: these lanes produce evidence
about the build; they do not make the artefact harder to break. There are 64
lanes registered in `scripts/build.py::_VERIFY_CATALOG`; the per-lane catalog
with implementation anchors is [`FEATURES.md`](FEATURES.md) §13 and is not
duplicated here.

Mechanics (implemented in `scripts/build.py::_run_report_namespace`):

- `--verify all` expands the whole catalog inline, except the deliberately
  mutating lane `update-baseline`;
- `no-<name>` negates an expanded or explicit entry, so
  `--verify all no-benchmark` works;
- `key=value` tunes a lane parameter, e.g. `--verify security-gates
  gate-threshold=0.8` or `--verify confidence-interval confidence-level=0.99`.
  Tunable parameters: `attack-store`, `artifacts-output`, `benchmark-model`,
  `confidence-level` (0.95), `coverage-output`, `gate-threshold`,
  `knowledge-graph-output`, `max-cpu-overhead` (20.0), `max-size-mult` (3.0),
  `min-resilience`, `min-security` (0.5), `require-live-features`,
  `verification-bundle-output`.

Both space- and comma-separated values work (`--verify reality-score,metrics`).

## The `--research` lane namespace

`scripts/build.py --research NAME [NAME ...]` runs experimental/sidecar phases —
the ones that write `build/` metadata but do not change the artefact (where they
do change it, the catalog entry says so). There are 57 lanes registered in
`scripts/build.py::_RESEARCH_CATALOG`; the per-lane catalog is
[`FEATURES.md`](FEATURES.md) §14.

Same mechanics as `--verify`: `all` expansion, `no-<name>` negation,
`key=value` tuning (`genome-generations`, `genome-population`,
`fragment-size`, `ssa-variants`, `tee-type`, `remote-unlock-ttl`, … — the
parameter defaults are in `scripts/build.py::_RESEARCH_PARAMS`).

Seven lanes are **on by default** because they are non-destructive, cheap,
non-cancelling, and consumed by the evidence chain: `gpu-hybrid`,
`uarch-watermark`, `uarch-diversity`, plus the IR/LLVM-dependent `fhe-vm`,
`io-research`, `kernel-assist`, and `rop` — the last four stand down
automatically in stage-skipping builds rather than erroring (graceful
degradation in `scripts/build.py::_degrade_unsupported_defaults`). Opt out
per-feature with `--research no-<name>`.

## The canonical absolute-maximum invocation

The benchmark maximum-posture lanes are built by
`re-bench/tools/build_absolute.py`; its profiles are the canonical "strongest
configuration" invocations, measured in the ABSOLUTE MAXIMUM campaigns rather
than assembled by hand. The common spine (all profiles):

```bash
python3 -m obfuscator.core.pipeline build payload.py \
  --watermark NX-ABS-MAX-CIPHER-001 \
  --opt-level 5 \
  --transforms string-key-env=NX_SEAL_SHARD \
  --access trial=45d expire=<DATE> hwid=<HWID> hwid-lock kod hostguard \
          driver-check name-gate rename-internal bind-mac vm-threshold=65 \
  --licence token=<TOKEN> env-only bootstrap-encrypted chain
```

per-profile packaging (from `re-bench/tools/build_absolute.py::PROFILE_CONFIG`;
the profiles briefly carried the retired `stego` package token after the
feature was removed on 2026-12-06 — with it the invocations fail at parse time
with `unknown option`, a removal pinned by regression tests — and the tool was
corrected in commit `eb05226c`):

| Profile | Packaging additions |
|---|---|
| `absolute` | `--section-count 8 --package native layers=25 zips=3 --lowering all` |
| `absolute-native-only` | `--package native-only layers=0 zips=0 --lowering all` |
| `absolute-native-only-totp` | same native-only packaging as `absolute-native-only`, with the additional `--access totp` gate token |
| `absolute-cloud` | `--section-count 8 --package native platform=github layers=25 zips=3 --lowering all` (cloud farm) |
| `maximum-local` | `--section-count 8 --package native layers=25 zips=3` |
| `maximum-packed` | `--section-count 6 --package layers=25` |

The build environment carries the key material: `NX_SEAL_SHARD` (string-seal
shard, required at build *and* run time), `NIXON_LICENCE_PUBLIC_KEY` (issuer
pin), `NIXON_ARTEFACT_SIGN_KEY`, `NIXON_BUILD_MANIFEST_KEY`,
`NIXON_REQUIRE_PROVENANCE=1`, `NIXON_VM_DISPATCH=alternate`, `NX_BUILD_SEED`.
[`MAXIMUM_SECURITY.md`](MAXIMUM_SECURITY.md) §5.3 walks the same recipe with the
operational setup; note `--lowering` no longer needs to be passed explicitly —
`all` is the default since 2026-12-08 — and the protection tokens that used to
appear in these commands are gone because the passes are unconditional.

## Loader-CLI subcommands

`python3 -m obfuscator.core.pipeline` is itself a multi-command CLI:

| Subcommand | What it does |
|---|---|
| `build` | the packed-loader build described above — the main artifact path |
| `init` | first-run onboarding: pinned digest-verified gh/glab install, GitHub/GitLab auth (browser or token), optional TOTP seed, web3 chain binding, docker detection. Every step skippable, safe to re-run |
| `ci` | native binary CI distribution: `ci configure/status/providers/auth`, remote build trigger, attested artifact retrieval — see [NATIVE_DISTRIBUTION.md](NATIVE_DISTRIBUTION.md) |
| `obfuscate` | AST transformations only, no compilation — the shared mutation implementation without packing. Flags: `-o/--output` (default stdout), `--rename-internal` (opt-in, default off), `--opt-level` |
| `build-farm` | trigger a GitHub Actions build-farm workflow and wait for artifacts. Flags: `--payload`, `--resume`, `--python`, `--public`, `--tor`/`--tor-proxy`, `--platform {auto,github}` |
| `auth` | register a target-machine HWID to the Cloudflare licensing system (`--hwid` required, `--token-file` optional) |
| `clean` | obliterate all traces of the project from your Cloudflare account — destructive, read the prompt twice |
| `version` | version information |

## Licensing, the licence worker, and the nx-ntru-v2 migration

Two different licensing surfaces exist and are easy to confuse:

1. **Offline licence tokens** — `python3 -m obfuscator.licensing` with
   subcommands `pubkey`, `issue`, `verify` (Ed25519 over canonical JSON). These
   are the tokens `--licence token=FILE` consumes. Full flag reference:
   [`LICENSING.md`](LICENSING.md). Typical flow:

   ```bash
   python3 -m obfuscator.licensing pubkey --key-file issuer.seed
   python3 -m obfuscator.licensing issue --key-file issuer.seed \
       --customer acme --days 365 --features pro --out acme.licence
   python3 -m obfuscator.licensing verify acme.licence --pubkey-hex "$PUB"
   ```

   Prefer `--key-file` over `--key-hex`: the hex form is visible in process
   lists.

2. **The Cloudflare licence worker** — the network gate behind HWID/network
   authorisation. It is deployed automatically by the loader build when
   Cloudflare credentials are in play (`--cf-token`/`--cf-account`, or the
   stored config from `init`, on the `--package cloud` path), author HWIDs are
   registered with the `auth` subcommand, and `clean` tears the whole
   deployment down.

**nx-ntru-v2 (commits `342b3b60`, `420a5001`).** The worker's licence envelope
encryption is now a proper sparse-trinary NTRU round trip:
`N = 509`, `q = 2048`, `p = 3`, `f` distributed as T(127,126) — implemented in
`obfuscator/core/license_ntru.py`, with the artifact-side encryptor embedded as
stdlib-only source and the JavaScript worker decryptor generated from the same
spec. The wire envelope is version-domain-separated
(`nx-ntru-v2 || len || ntru_blob || iv || AES-256-GCM`) and the worker secret is
a JSON object with `scheme == "nx-ntru-v2"` including both `f` and `fp`. The
retired v1 construction sampled an even-weight `f` that is never invertible
modulo a power-of-two `q`, so v1 could not round-trip at all.

Migration consequences, operator-visible:

- **Legacy ciphertexts fail closed.** A length-first v1 envelope, an envelope
  with damaged v2 magic, or a legacy array-shaped worker key is rejected
  explicitly — the worker answers 403 (`Unsupported license envelope` /
  `Invalid license envelope`) rather than falling back to the broken algebra.
- **The worker must be redeployed.** A worker still holding a v1 key cannot
  decrypt a v2 request; redeploy through the normal loader-build cloud path (or
  `clean` first if the deployment state is uncertain). Deployment validates the
  complete v2 private key, including `fp`, before upload.
- **Artifacts must be reissued.** An artifact built before the migration speaks
  the v1 envelope and cannot authenticate against a v2 worker, and vice versa.
  There is no compatibility shim by design: silent fallback was exactly the
  failure mode the redesign removed.

## Verified minimal build

```bash
echo 'print("hello-nixon")' > /tmp/hello.py

NIXON_LOG_REDIRECT=0 timeout 300 python3 scripts/build.py \
  --payload /tmp/hello.py -o /tmp/qs_hello.py --force-output \
  --skip irgen --skip llvmgen --skip encrypt --skip relay --skip extras

NIXON_LOG_REDIRECT=0 timeout 60 python3 build/hello_obfuscated.py
# hello-nixon
```

About one second; ~15 KB from a 21-byte source at the default `--opt-level 5`.
Level 0 disables the ladder but not the always-on passes; `--skip obfuscate`
is the byte-identical copy path.

The packed loader writes **next to the payload**, not to the current directory:
`<dirname(payload)>/dist/<name>_protected.py` when `--in-place` is given, and
`dist-staging/<name>-<time>/` beside the payload otherwise (the staging default
keeps the source directory clean — a build directory is a different trust
boundary from the artefact). A build of `/tmp/hello.py` therefore writes under
`/tmp/dist-staging/` or `/tmp/dist/`.

## What the skips buy

`--skip` accepts the stage names in `scripts/build.py::_SKIP_CATALOG` plus
`generate-payload-h`, space- or comma-separated:

| Skip | Stage removed | Needs |
|---|---|---|
| `--skip conflict` | the conflict-detector pre-pass | — |
| `--skip obfuscate` | the entire AST mutation stage — the byte-identical copy path | — |
| `--skip irgen` | IR construction | — |
| `--skip llvmgen` | LLVM codegen | `llc` |
| `--skip encrypt` | Post-link encryption | — |
| `--skip relay` | Rust relay build | `cargo` |
| `--skip extras` | Optional native extras | — |
| `--skip generate-payload-h` | the payload-header emission step | — |

Drop them only when the toolchain is present; a full build is minutes, not
seconds. Skipping stages also stands down the default-on research lanes that
depend on them (graceful degradation, logged as `DEGRADED`).

## Flags that need a warning

| Flag | Reality |
|---|---|
| `--research temporal-keys` | **Inert.** ~19 s of hashing to produce metadata nothing reads. |
| `--research crypto-binding` | **Build-time only.** Nothing decrypts at run time. |
| `--research code-genome` | Real but expensive: 50 × 30 = 1,500 evaluations by default. Tune with `genome-generations=N genome-population=N`. |

The generated tables below carry the long-form notes next to each affected
flag.

---

## Generated reference

The blocks below are machine-generated from the parsers' own `--help` by
`scripts/gen_cli_reference.py`. They are checked in CI by
`tests/test_readme_matches_cli.py`, so they cannot drift from the code.


<!-- BEGIN GENERATED CLI REFERENCE -->

Every option `scripts/build.py` accepts, generated from its own `--help` by
`scripts/gen_cli_reference.py` and checked by `tests/test_readme_matches_cli.py`,
so it cannot drift. Editorial notes are marked where a flag is inert or archived.

**24 options.**

### Input, output and build control

| Option | What it does |
|---|---|
| `--build-id BUILD_ID` | Stable build id: seeds the semantic-lowering kernel and is recorded in the signature sidecar, so two builds with the same --build-id lower identically. It does not by itself make the whole build reproducible (default: empty = random per build) **PyTOC-path seed only.** The kernel-seed consumer is the `--package pytoc` native-extension path, and `--seed` overrides it there; in every other build the id is only recorded in the signature sidecar. It does not make the whole build reproducible. |
| `--diagnostic` | Diagnostic build: per-stage timings + transform counts + NOT-FOR-RELEASE marker |
| `--force-output` | Allow -o/--output outside the repo build dir (default: refuse absolute/escaping paths) |
| `--include-original` | Include original payload in build/ |
| `-o, --output OUTPUT` | Staging path for the obfuscated script (the final artifact is written to build/) |
| `--payload PAYLOAD` | Python script to obfuscate |
| `--skip STAGE [STAGE ...]` | Skip build stages: conflict, obfuscate, irgen, llvmgen, encrypt, relay, extras, generate-payload-h |
| `--version` | show program's version number and exit |

### Obfuscation ladder and AST transforms

| Option | What it does |
|---|---|
| `--exclude FAMILY [FAMILY ...]` | Skip counter-REA shield families (the transforms.* and advanced-protection families were removed 2026-12-08: they existed purely to weaken security posture). 'rea' turns every counter-REA layer off; namespaced entries skip one: rea.poison, rea.honey, rea.decoy, rea.attention, rea.traps, rea.storyline, rea.llm- resilient, rea.red-team, rea.self-critique, rea.manipulation, rea.prompt, rea.false-confidence, rea.multi-agent, rea.adversarial |
| `--lowering LOWERING` | Semantic-lowering families CSV; default 'all' since 2026-12-08 (every implemented family on in every build -- protection is not optional). The measured per-op overhead (1.46x-3.84x, scripts/benchmark/lowering_perf.py) is the accepted cost tradeoff: 'none' disables lowering, '-family' drops one family |
| `--opt-level {0,1,2,3,4,5}` | Optimization/protection ladder O0-O5 (default: 5, maximum; the benchmark maximum-posture lanes build at 5) |
| `--optimize` | Enable cost-aware protection optimizer |
| `--seed SEED` | seed every randomised domain: transform order, struct randomization, and the semantic-lowering kernel (reproducible builds) **Reproducibility seed.** Seeds the global `random` module, the AST transformer's RNG and its `secrets` patch, and several injectors. With the same payload, tool version and flags, the source emitter is byte-identical. It does **not** make the packed loader reproducible, and it is not key material. `--skip obfuscate` is the copy path. |
| `--validate [[fail]]` | SMT semantic validation is ON by default (non-fatal) since 2026-12-08; 'fail' also aborts the build when validation fails, false/no/0 opts out of the cost |

### Anti-analysis, counter-REA and deception

| Option | What it does |
|---|---|
| `--anti-rea-level {off,stealth,balanced,maximum}` | Counter-REA shields are ON by default at maximum: there is no enable flag. Pass this only to LOWER the intensity (stealth or balanced) or 'off' to disable every counter-REA/deception layer. Per-family control: --exclude rea.FAMILY |

### Licensing, binding, watermarking and provenance

| Option | What it does |
|---|---|
| `--access OPT [OPT ...]` | Loader-only access gates (hwid, trial, kod, ...). This native pipeline emits no packed loader, so --access is refused here; use 'python3 -m obfuscator.core.pipeline build --access ...' instead |
| `--sign-key-env SIGN_KEY_ENV` | Env var name holding hex key for artifact signing sidecars (.sig.json; default: '' = disabled) |
| `--watermark WATERMARK` | Embed semantic watermark string into IR |

### Packaging, loaders, native backends and build farm

| Option | What it does |
|---|---|
| `--package OPT [OPT ...]` | Packaging. All options: pytoc = compile the result to a Cython .so; pytoc-out=PATH = where that .so goes; pyinstaller = write a PyInstaller spec; python- dll=PATH = embed a Python DLL in the payload header; rust-exe=PATH = embed a Rust EXE in the payload header; cross=TARGETS = cross-compile for win,linux,macos,linux-arm; all (or everything) = package with everything else: pytoc pyinstaller cross=all targets plus fail-strict validation |
| `--vm-dispatch {a,b,alternate}` | Function-level virtualisation: compile eligible functions to a per-seed stack VM (a=switch dispatcher, b=threaded handlers, alternate=pick per build). Default ON at 'alternate' in the native pipeline; NO opt-out (2026-12-12): a\|b\|alternate select the family, anything else fails closed. Coverage spans the widened ISA; ineligible shapes skip as plaintext. |

### Verification, proofs and formal checking

| Option | What it does |
|---|---|
| `--verify NAME [NAME ...]` | Run report/verification phases. Names are the old flag names without '--' (e.g. reality-score, security- gates, proof-coverage, verify-preservation); 'all' runs every report. key=value tunes a phase, e.g. confidence-level=0.99 or gate-threshold=0.8 |

### Research, evaluation and reporting

| Option | What it does |
|---|---|
| `--research NAME [NAME ...]` | Run experimental/sidecar phases (the ones that write build/ metadata but do not change the artefact), e.g. cfg-mutation, code-genome, tee, gpu-execution. 'all' runs every research phase |

### Other

| Option | What it does |
|---|---|
| `-h, --help` | show this help message and exit |
| `--retirement-measurements RETIREMENT_MEASUREMENTS` | JSON mapping feature names to normalized measured retirement evidence (attack_resistance, execution_evidence, performance_cost); without it retirement recommendations are evidence-capped bookkeeping |

> **Note verification status**: the per-flag notes in this reference are manually maintained assessments validated only for flag-existence drift, not behavioral re-verification. Treat them as orientation, not assurance evidence.
<!-- END GENERATED CLI REFERENCE -->

## Generated reference: packed loader

<!-- BEGIN GENERATED LOADER REFERENCE -->

Every option `python3 -m obfuscator.core.pipeline build` accepts, generated from its own `--help` by
`scripts/gen_cli_reference.py` and checked by `tests/test_readme_matches_cli.py`,
so it cannot drift. Editorial notes are marked where a flag is inert or archived.

**25 options.**

### Input, output and build control

| Option | What it does |
|---|---|
| `--skip-cloud` | Skip the cloud build farm: build the artifact locally even if --package compile/cloud would send it to the farm |

### Obfuscation ladder and AST transforms

| Option | What it does |
|---|---|
| `--exclude FAMILY [FAMILY ...]` | Skip shield families: "rea" turns every bait layer off; "rea.compliance", "rea.cognitive", "rea.bio" skip one; "integrity.snapshot", "integrity.stdlib-audit", "integrity.audit-hook" omit one default-on integrity gate |
| `--lowering LOWERING` | Semantic-lowering families CSV (default 'all' since 2026-12-08: every implemented family is on in every build -- protection is not optional. The measured per-op overhead (1.46x-3.84x, scripts/benchmark/lowering_perf.py) is the one accepted cost tradeoff: 'none' disables lowering and '-family' drops one family for performance-critical payloads. The node-kind families arithmetic/truth/slice/format/augassign are forward Phase-2 tokens: accepted, currently no-ops) |
| `--opt-level OPT_LEVEL` | Protection ladder 0-5: resolve the 17 canonical transform flags from the level. Without it the loader build applies the full set |
| `--transforms OPT [OPT ...]` | Operational transform options on the payload before packing. The protection passes (data-layout obfuscation at level 3, function-intent renaming, speculation-resistant code) are UNCONDITIONAL since 2026-12-08 -- they no longer exist as tokens because protection is not optional. Options: remote = remove every module-level @remote function from the client artefact, remote-bundle=PATH = write the operator-side implementations required by remote (required when @remote functions are present), remote-cloudflare=DIR = also write a deployable customer-bound dual-TOTP Cloudflare Python Worker project with replay/quota controls, remote-cloudflare-name=NAME = override its worker name. string-key-env=NAME = derive the string-seal key from environment variable NAME (hex shard) instead of shipping it in the artefact, so the artefact alone cannot be decrypted offline (the shard must be present at BOTH build and run time; without it the default inline key lets an analyst call the shipped decoder and recover every string) |

### Anti-analysis, counter-REA and deception

| Option | What it does |
|---|---|
| `--anti-rea-level {stealth,balanced,maximum}` | Counter-REA shields are ON by default at maximum: there is no enable flag. Pass this only to LOWER the intensity (stealth or balanced) |

### Licensing, binding, watermarking and provenance

| Option | What it does |
|---|---|
| `--access KEY=VALUE [KEY=VALUE ...]` | Access gates: one flag for HWID/trial/expiry, hostile-host gates, geofence and alerting. Sub-options: hwid=STR hwid-lock lock-hwid=STR trial=7d expire=YYYY-MM-DD bind-mac one-shot kod hostguard driver-check name-gate rename-internal totp allow-countries=US,DE block-countries=RU allow-regions=R1 block-regions=R2 webhook=URL net-url=URL vm-threshold=50 (the former per-knob spellings were removed 2026-11-12) |
| `--licence KEY=VALUE [KEY=VALUE ...]` | Licence configuration: one flag for the whole licence gate. Sub-options: token=FILE = require this signed token at run time (the token key material is the seal mask and is NOT in the artefact -- a missing token means the payload cannot decrypt); salt=STRING = per-customer differ WITHOUT a token: the salt ships in the artefact, so this separates customer builds but is NOT a secret -- use token= for real binding; env-only = read the token only from NIXON_LICENCE; bootstrap-encrypted = encrypt the loader string table with a token key; chain = verify the signed ERC-721 owner on-chain. Booleans may be bare or =true/=false |
| `--watermark WATERMARK` | Embed an owner-supplied watermark message in the loader, HMAC-tagged and checked at load time: a stripped or edited watermark kills the artifact |

### Packaging, loaders, native backends and build farm

| Option | What it does |
|---|---|
| `--package OPT [OPT ...]` | Packaging and mode. All options: native = Cython compile (the payload becomes a per-OS native blob: .pyd/.so/.dylib) keeping the bytecode fallback; native-only = same with no fallback; cloud = auto-build (cf); platform=github = build farm (the only implemented one; matrix builds win/linux/mac Cython blobs); layers=N = recursive packaging layers; zips=N = ZIP wrapper count; portable = no native core, run anywhere; all (or everything) = every LOCAL packaging option: layers=25 zips=3. The cloud compile (native/compile/cloud) is NOT part of all: it needs build-farm credentials — add it explicitly for cloud builds |
| `--public` | Legacy flash-mode alias; farm repos are deleted by default after use |
| `--python PYTHON` | Python version for GitHub Actions (Defaults to local) |
| `--resume RESUME` | Resume waiting for a specific GitHub Run ID (skip upload) |
| `--section-count SECTION_COUNT` | Number of sealed sections when section splitting is on (default 4) |
| `--tor` | Route build traffic through Tor (default 127.0.0.1:9050; override via --tor-proxy or NIXON_TOR_PROXY) |
| `--tor-proxy TOR_PROXY` | Tor SOCKS endpoint host:port (default 127.0.0.1:9050; env NIXON_TOR_PROXY) |

### Other

| Option | What it does |
|---|---|
| `--bind BIND` | Bind files inside payload |
| `--cf-account CF_ACCOUNT` | Cloudflare Account ID (overrides the stored config) |
| `--cf-token CF_TOKEN` | Cloudflare API Token (overrides the stored config) |
| `--debug-dump-raw` | Compile the plaintext-dump debug aid into the artifact (it writes the decrypted payload to a 0600 temp file when NIXON_DUMP_RAW=1). Off by default: a normal artifact has no such capability |
| `--in-place` | Write dist/ beside the source (default: stage into dist-staging/<name>-<time>/ so the source directory stays clean -- a build directory is a different trust boundary from the artefact) |
| `--pin-structure` | Pin the EMITTER-ONLY draws (encoding order, slot picks, names, VM op-map) so two builds share a structure. Debugging aid; key material is not pinned, so artefacts are not byte-identical. **Structure only.** Pins emitter draws and the build timestamp; key material is not pinned, so artefacts are not byte-identical. |
| `--private-key PRIVATE_KEY` | Deployment key |
| `--tls-ca-bundle TLS_CA_BUNDLE` | PEM CA bundle for the emitted key fetch. The artifact verifies the certificate chain AND the hostname against the system trust store plus this CA (it never disables verification) |
| `--web3 KEY=VALUE [KEY=VALUE ...]` | Web3 configuration: one flag for RPC, explorer, contract, deployment and key shards. Sub-options: rpc=URL explorer=URL contract=ADDR shards=URL1,URL2 deploy deploy-rpc=URL (the former per-knob spellings were removed 2026-11-12) |

> **Note verification status**: the per-flag notes in this reference are manually maintained assessments validated only for flag-existence drift, not behavioral re-verification. Treat them as orientation, not assurance evidence.
<!-- END GENERATED LOADER REFERENCE -->
