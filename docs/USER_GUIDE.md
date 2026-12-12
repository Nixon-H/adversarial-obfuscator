# User Guide

Practical walkthrough for `scripts/build.py` (`shadow-compiler 2.0.0`).
Revised 2026-12-09 for the fixed-maximum CLI: the stage-skipping and
family-selecting spellings earlier revisions of this guide used no longer
exist, so every build below is the full pipeline. Illustrative output
lines were captured on CPython 3.13.x; stage ordering and timings vary
with the payload. For the complete flag reference see
[`CLI.md`](CLI.md); for the current quick start and research overview see
[`../README.md`](../README.md).

## 0. Onboarding — one entry point

Credentials and external-service configuration are not per-build flags.
Run the wizard once:

```bash
python3 -m obfuscator.core.pipeline init
```

It walks nine independent steps in dependency order: pinned
digest-verified `gh`/`glab` install, GitHub auth, GitLab auth (browser
sign-in or a personal access token — the wizard never implements OAuth
itself), validated Cloudflare worker credentials, TOTP posture, licence
issuer identity, artefact-signing identity, optional web3/onchain chain
defaults (contract, RPC endpoint), and docker detection. Secrets are read
with `getpass` (never echoed, never logged) and land in
`~/.config/obfuscator/` written atomically with owner-only permissions;
builds read the store, so subsequent invocations need no credential flags
at all. Every step is skippable and re-runnable — re-run `init` any time
to rotate or repair one piece.

## Two CLIs

| CLI | Produces | Use it for |
|---|---|---|
| `python3 scripts/build.py --payload P` | a **native** binary (obfuscate → IR → LLVM → encrypt → Rust relay) | shipping a compiled artifact |
| `python3 -m obfuscator.core.pipeline build P` | the **hybrid Python loader** | the loader-level gates (trial, HWID lock, KOD, driver check, split-bootstrap) |

The loader gates only exist in the loader. `scripts/build.py` does NOT
accept them, in two different ways:

- `--access ...` is a hard refusal: the build exits before doing anything
  with the message

  ```text
  --access configures the packed loader; run: python3 -m obfuscator.core.pipeline build --access ...
  ```

- the retired per-knob spellings — `--hwid`, `--trial`, `--rename-internal`, `--no-split-bootstrap`, ... —
  are not in its parser at all, so argparse fails with
  `error: unrecognized arguments`.

Sections 3, 4 and 8 below therefore use the loader CLI.

## 1. Basic build

Every packed loader also carries automatic runtime memory protection
with no flag: memory hardening at startup plus, on Linux, the fork-guard
process chain — plaintext only ever exists in a worker process that was
born non-dumpable (see `docs/SECURITY_FEATURES.md` §3.3b for the full
architecture and `docs/PLATFORMS.md` for what macOS/Windows get instead).


`-o/--output` is a staging path; the final artifact is packaged as
`build/<payload>_obfuscated.py`. `NIXON_LOG_REDIRECT=0` keeps logs on the
console (otherwise stdout/stderr go to `build.log`; note `scripts/build.py`
itself calls `setdefault("0")`, so a plain build prints to the console —
but library import paths without that `setdefault` still redirect).

```bash
echo 'print("hello-nixon")' > /tmp/hello.py
NIXON_LOG_REDIRECT=0 timeout 900 python3 scripts/build.py \
  --payload /tmp/hello.py -o /tmp/qs_hello.py --force-output

NIXON_LOG_REDIRECT=0 timeout 60 python3 build/hello_obfuscated.py
# hello-nixon
```

There is no faster weaker tier: the retired `--skip`/`--exclude` spellings
are gone entirely (2026-12-09), because a build that emits less than the
maximum artefact is itself a weakening surface. Every build runs the full
obfuscate → IR → LLVM → encrypt → relay pipeline, so a small-payload build
is minutes, not seconds, and the toolchain (`cargo`, `gcc`, `llc`) is
mandatory, not optional. The multi-token namespace flags that survive
(`--package`, `--verify`, `--research` here; `--access` and `--transforms`
on the loader CLI) take their tokens space-separated in ONE flag, and
repeating the flag accumulates instead of overwriting.

## 2. Semantic lowering (unconditional)

Semantic lowering is not selectable: the retired `--lowering` family
selector was removed on 2026-12-09 with the rest of the weakening surface
(it accepted `none` = no lowering at all), and every `scripts/build.py`
build now lowers with `all` — the full 20 families. There is no way to
reduce or disable the family set; the cost tradeoff is not selectable
because protection is not optional.

The 20 families (`tests/test_lowering.py`, `obfuscator/lowering.py:
FAMILIES`): `io scalar string container service protocol range function
import fusion list dict set tuple bytes` (the original default-ON fifteen)
plus `arithmetic truth slice format augassign` (node-kind rewrites,
Phase-2, no runtime functions yet — excluded from the benchmark per
`scripts/benchmark/lowering_perf.py` header). All twenty are active in
every build.

The lowered artifact is self-contained: `lower_source_self_contained`
inlines the kernel shim into the artifact before the other transforms run,
so the shim is renamed and obfuscated together with the payload and no
`lowering_shim` module needs to be on the path at run time
(`tests/test_lowering.py` pins that pipeline artifacts ship no top-level
`from lowering_shim import` line). Running the artifact needs nothing
beyond a plain interpreter:

```bash
NIXON_LOG_REDIRECT=0 timeout 60 python3 build/hello_obfuscated.py
# hello-nixon
```

Overhead reference: Phase-1 shim per-family geomeans **1.46x–3.84x** vs
plain CPython (`obfuscator/lowering_DESIGN.md`, reproduced with
`NIXON_LOG_REDIRECT=0 python3 scripts/benchmark/lowering_perf.py`).
Vendor-native 0.19x–1.56x figures are not reproduced in-repo.

## 3. Trial gate (`--access trial=7d`)

```bash
NIXON_LOG_REDIRECT=0 timeout 300 python3 -m obfuscator.core.pipeline build \
  /tmp/hello.py --access trial=7d
```

Spec format (`obfuscator/macros.py: parse_trial`): number+unit pairs such
as `90s`, `1w2d`, `1mo1hr`. Units: `s m h d w mo` — **`m` = minute,
`mo` = month**. Empty string = disabled. Garbage raises `ValueError`
(`tests/test_macros.py`, `tests/test_trial_bind.py`). `trial` takes a
value: a bare `--access trial` (no `=`) is refused, and any token that is
not a known sub-option — e.g. a stray second `7d` — is refused as an
unknown sub-option rather than ignored.

The trial clock is wall-clock from **build time**, not first run:
`obfuscator/trial_bind.py::build_trial_context` computes
`deadline = now + trial_seconds` while the artifact is being emitted and
embeds it as `_NX_TRIAL_DEADLINE`. A loader build takes minutes, so a
very short trial (seconds) produces an artifact that is already expired
on its first run — it dies silently with exit code 137 before printing
anything. Use realistic durations (`trial=7d`) and treat sub-hour trials
as a testing-only feature. Verified 2026-11-30 on master: a `trial=15s`
artifact SIGKILLed on first run (build time exceeded the trial), a
`trial=3600s` artifact ran the payload inside its window, and an
ungated artifact ran normally.

This is a LOADER gate. `scripts/build.py --access trial=7d` does not run
at all: the native pipeline exits before building with

```text
--access configures the packed loader; run: python3 -m obfuscator.core.pipeline build --access ...
```

## 4. HWID binding (`--access hwid=... hwid-lock`)

> These are LOADER gates: they apply to
> `python3 -m obfuscator.core.pipeline build`, not to
> `scripts/build.py` (which emits a native binary and no hybrid loader).
> On the native pipeline `--access` is refused outright (see section 3),
> and the retired bare `--hwid` spelling is an unrecognized argument on
> both build CLIs.

Two modes (`obfuscator/hwid_lock.py`):

- dynamic (default): any opaque string; the loader collects
  `format(uuid.getnode(), 'x')` at runtime.
- static (GAP #33): canonical `HWID:<64 hex chars>` fingerprint
  (case-insensitive, lowercased) binding the artifact to a known value.

```bash
NIXON_LOG_REDIRECT=0 timeout 300 python3 -m obfuscator.core.pipeline build \
  /tmp/hello.py \
  --access hwid=HWID:9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c9f2c hwid-lock
```

`hwid-lock` is a boolean sub-option and requires `hwid=...` in the same
build: the loader refuses to ship an unlocked artefact otherwise
(`--access hwid-lock requires --access hwid=...`). The native pipeline
accepts neither spelling (see the refusal in section 3).

Malformed `HWID:`-prefixed values raise `ValueError`
(`tests/test_hwid_static.py`, `tests/test_hwid_lock.py`).

## 5. Watermark (`--watermark`)

> On the native pipeline `--watermark` embeds a semantic watermark in the
> IR.  On the loader CLI it is the owner-supplied message the loader's
> watermark gate checks at load time: a stripped or edited watermark
> kills the artifact.

```bash
NIXON_LOG_REDIRECT=0 timeout 900 python3 scripts/build.py \
  --payload /tmp/hello.py -o /tmp/stage_hw.py --force-output \
  --watermark testmark-123
# [   WATERMARK] Embedding semantic watermark: 'testmark-123'
# [   WATERMARK] Watermarked IR written to .../build/program_wm.ir
```

Semantic watermarking operates on IR, and the IR stage is unconditional —
there is no way to skip it — so the semantic watermark plus the
refuse-to-run gate (`obfuscator/watermark_gate.py`,
`tests/test_watermark_gate.py`) are baked into every watermarked build.
`--verify verify-watermark` verifies after embedding
(`tests/test_watermark.py`).

## 6. Diagnostic build (`--diagnostic`)

```bash
NIXON_LOG_REDIRECT=0 timeout 900 python3 scripts/build.py \
  --payload /tmp/hello.py -o /tmp/out2.py --force-output \
  --diagnostic
# [         OPT] DIAGNOSTIC BUILD (not for release)
# [  PROVENANCE] Provenance removal loaded for 20 bytes (diagnostic only)
```

Adds per-stage timings + transform counts and stamps a NOT-FOR-RELEASE
marker (`tests/test_diagnostic.py`). Never ship a `--diagnostic` artifact.

## 7. `--package pytoc` and `--package pyinstaller` (best-effort)

Both are best-effort and never fail the build
(`scripts/build.py --help`, `tests/test_pytoc.py`,
`tests/test_pyinstaller_spec.py`):

```bash
NIXON_LOG_REDIRECT=0 timeout 900 python3 scripts/build.py \
  --payload /tmp/hello.py -o /tmp/stage_hw.py --force-output \
  --package pyinstaller
# [         OPT] PyInstaller .spec generation requested (best-effort)
# build/hello_obfuscated.spec   (alongside the packaged payload)
```

`--package pytoc [pytoc-out=PATH]` compiles the obfuscated output to a native
extension via Cython (default output: alongside `-o` as
`<out>_pytoc.<so/pyd>`); missing toolchain = skipped, build continues.
`--package` takes its options as space-separated tokens in ONE flag, and
repeating the flag accumulates instead of overwriting.

`--package all` (alias `everything`) is the one-flag maximum: it packages
with everything else — `pytoc pyinstaller cross=win,linux,macos,linux-arm`
plus fail-strict validation (`--validate fail`). Every protection pass is
already unconditional, so there is nothing left for it to opt into (see
`docs/MAXIMUM_SECURITY.md`).

## 8. Opt-in hardening: `--access name-gate`, `--access rename-internal`, `--access driver-check`

All three are LOADER-build features: they take effect only in
`python3 -m obfuscator.core.pipeline build`. None of them works on
`scripts/build.py` — `--access` is refused there (see section 3), and the
retired bare `--rename-internal`/`--no-split-bootstrap` spellings are
unrecognized arguments everywhere: no subcommand carries them, including
the lightweight single-file `python3 -m obfuscator.core.pipeline
obfuscate` (which accepts only `-o/--output`).

```bash
# Per-build token map for privileged call sites (default off; tests/test_name_gate.py)
--access name-gate
# Rename proven-internal public methods/attributes only (default off; tests/test_internal_rename.py)
--access rename-internal
# Bake the read-only BYOVD driver gate into the loader (default off; tests/test_driver_blocklist.py)
--access driver-check
```

The Shamir (n=3,k=2) split bootstrap key + fragmented decoder are
unconditional in the packed loader (`tests/test_split_bootstrap.py`):
there is no opt-out spelling — the retired `--no-split-bootstrap` flag
shipped the bootstrap key as one string, a strictly weaker artefact, so
it was removed with the rest of the weakening surface.

Fail-closed since 2026-12-01: if split-bootstrap material cannot be
emitted, the build exits with an error — the split path is unconditional,
so a broken split means a broken build rather than a silently degraded
single-key artefact; and if Shamir activation fails at runtime (corrupted
or missing shares below the k=2 threshold) the artefact dies on the kill
ladder with exit 137 instead of falling back to the single-key path —
both derivation paths yield the same key, so the old fallback "worked",
which was exactly the problem: corrupting the shares silently downgraded
the protection.

`--access driver-check` on the loader build logs:

```text
[OPT] Kernel-driver gate baked into loader (--access driver-check; also armable via NIXON_DRIVER_CHECK=1)
```

## 9. Environment-variable reference

Each var verified by grep against the tree (sources + tests):

| Variable | Effect | Default | Source |
|---|---|---|---|
| `NIXON_LOG_REDIRECT` | `1` redirects stdout/stderr to `build.log`; `0` keeps console | `1` (but `scripts/build.py` calls `setdefault("0")`, so a plain build prints to console) | `obfuscator/core/utils.py`, `scripts/build.py` |
| `NIXON_KOD` | Anything but `"0"` arms kill-on-detect for the VM verdict (`os._exit`); unset or `"0"` = report-only, while even `""` (empty string) arms. It does NOT arm the audit-hook timing gate -- that one is `NIXON_AUDIT_TIMING` | report-only | `obfuscator/vm_score.py`; `tests/test_vm_score.py`, `tests/test_vm_subset.py` |
| `NIXON_DRIVER_CHECK` | Arms the BYOVD driver gate at runtime (fail-closed `_nx_kill("driver-blocked")`, exit 137, + 60 s daemon re-check); disarmed = enumerate-only, never exits (Python loader snippet; the native `CheckBYOVDDrivers` gate returns immediately without enumerating when disarmed) | disarmed | `obfuscator/driver_blocklist.py`, `obfuscator/core/pipeline.py`; `tests/test_driver_blocklist.py` |
| `NIXON_AUDIT_TIMING` | Arms timing-kill in the audit hook; unset or `"0"` = disarmed, any other value (including `""`) arms | disarmed | `obfuscator/hook_detector.py`; `tests/test_hook_timing.py` |
| `NIXON_LADDER_DEBUG` | `1` prints kill reasons to stderr (kills are silent otherwise) | silent | `obfuscator/kill_ladder.py`; `tests/test_kill_ladder.py` |
| `NIXON_FARM_ID` | The farm identity bound into the signed artifact sidecar. The download path pins it, so a sidecar minted by a different farm is a mismatch, not a pass | unset (no pin) | `scripts/artifact_sign.py`, `obfuscator/core/utils.py`; `tests/test_artifact_sidecar_binding.py` |
| `NIXON_ARTIFACT_TTL` | How long a signed sidecar stays valid, in seconds. The MAC covers `expires_at`, so it cannot be edited forward; `0` means no expiry | 30 days | `scripts/artifact_sign.py`; `tests/test_artifact_sidecar_binding.py` |

Three integrity-gate opt-out variables are deliberately absent from this
table because they no longer exist: `NIXON_SNAPSHOT_OFF`,
`NIXON_STDLIB_AUDIT_OFF` and `NIXON_AUDITHOOK_PLANT_OFF` were removed on
2026-12-09 with the rest of the weakening surface. The frozen-stdlib
snapshot gate, the stdlib function-audit gate and the audit-hook plant
detector are unconditional — nothing in the runtime environment can
disable them, and setting the old names has no effect at all.

Runtime examples:

```bash
# Fail-closed on VM detection (default is report-only)
NIXON_KOD=1 python3 build/hello_obfuscated.py
# Arm the driver gate without rebuilding
NIXON_DRIVER_CHECK=1 python3 build/hello_obfuscated.py
# See why a gate killed the process
NIXON_LADDER_DEBUG=1 python3 build/hello_obfuscated.py
```

## Capability map: what this guide does not walk through

The walkthroughs above cover the basic build paths. The loader CLI carries
major capabilities not covered step-by-step here; each is documented in depth
at the linked location:

| Capability | Invocation | Where documented |
|---|---|---|
| Licence token binding (token key = seal mask; missing token = payload cannot decrypt) | `--licence token=FILE` | [`ARCHITECTURE.md`](ARCHITECTURE.md) §5.1, [`LICENSING.md`](LICENSING.md) |
| ERC-721 on-chain licence verification | `--licence chain` | [`LICENSING.md`](LICENSING.md) |
| Split execution — `@remote` implementations leave the client entirely | `--transforms remote remote-bundle=PATH` | [`TRANSFORMS.md`](TRANSFORMS.md) §remote |
| Dual-TOTP Cloudflare worker with phone approval, replay limitation, throttling | `--transforms remote remote-cloudflare=DIR` | [`TRANSFORMS.md`](TRANSFORMS.md) §remote |
| Geofence gates | `--access allow-countries=US,DE` / `block-countries=RU` | [`ARCHITECTURE.md`](ARCHITECTURE.md) §5.2 |
| Hostile-host gates | `--access hostguard driver-check` | §8 below, [`ARCHITECTURE.md`](ARCHITECTURE.md) §5.2 |
| Memory hardening (enforcement precedes blob operations in every loader) | automatic, no flag | [`ARCHITECTURE.md`](ARCHITECTURE.md) §4, invariant 8 |
| Recursive layers / ZIP wrappers / cloud farm | `--package layers=N` / `zips=N` / `cloud` (the stego feature and its token were removed on 2026-12-06) | [`ARCHITECTURE.md`](ARCHITECTURE.md) §5.4 |
| Runtime alerting | `--access webhook=URL net-url=URL` | [`ARCHITECTURE.md`](ARCHITECTURE.md) §5.2 |

## 10. Kernel-driver stance (why read-only)

`obfuscator/driver_blocklist.py` is deliberately narrow and defensive-only:
pure enumeration + blocklist comparison. Read-only sources (Linux
`/proc/modules` first column; Windows `EnumDeviceDrivers` +
`GetDeviceDriverBaseName` in `try/except`; `[]` elsewhere), case-insensitive
stem matching against ~20 LOLDrivers-derived vulnerable/malicious stems.
No driver loading, no ring-0, no IOCTLs, no service installation, no writes.
Rationale: a userland obfuscator shipping ring-0 code would be a supply-chain
liability and a false-positive availability bug; detection-with-fail-closed
covers the BYOVD threat without it. Legit AV and hypervisor-guest drivers are
deliberately excluded from the blocklist.
