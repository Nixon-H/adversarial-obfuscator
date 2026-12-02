# The unified absolute-maximum tier

Analysis date: 2026-12-02. Method: read the actual invocation paths, not the
marketing names. Verdict first, evidence after.

## Verdict: there are no competing protection profiles to merge

What exists is ONE pipeline (`build_project` in `obfuscator/core/pipeline.py`)
with additive capabilities layered over it. Every execution mode — local
build, farm/CI build, cloud-remote build — runs the same protector. This is
not a claim: the cloud path itself prints "Generating Universal Loader
(Standard Pipeline)" and calls the same `build_project(args)`; the farm and
the cibuild matrix run the same `scripts/ci/native_payload_build.py` +
`build_local_cython` on the runner, with the same enforcement-presence and
import verification gates (live-verified 5/5 platforms, run 46931076055).

## The knob matrix — what each mode actually changes

| knob | local build | farm/CI build | cloud remote-exec | protection delta |
|---|---|---|---|---|
| AST transforms | identical | identical | identical | none — enforced since the 2026-11 fix that ended raw-source native builds |
| enforcement.c | compiled in or build refuses | same | same | none |
| strict detections | always on (strict/fast removed 2026-12) | same | same | none — the reduced path no longer exists in the codebase |
| Python fallback | present in hybrid, absent in native-only | same | same | operator choice, not mode weakness |
| remote-exec capability | absent | absent | ADDED — function calls offload to the worker | pure addition |
| recursive packaging (layers/zips/stego) | only with `--package all` | same availability | same | wrapper recursion over the same protected core |
| carrier provenance | local compile | CI-built + sigstore attested | n/a | CI carriers are STRONGER on provenance, identical on protection |

Platform-parity truths that are NOT mode weaknesses: Windows has no
dumpable/core-dump enforcement equivalent (documented, `nx_apply_protections`
is a no-op there by design); ELF hardening flags don't exist on Mach-O. These
are platform truths, identical in every mode.

## What unification means, then

Nothing needed weakening-removal because nothing was weaker. What was missing
is a single canonical maximal invocation. This is it:

```bash
obfuscator build app.py \
    --package native-only --package all \
    --opt-level 2
```

composition: default-on maximum protections (anti-REA maximum, sectioned
sealing, split bootstrap, strict detections, integrity gates, temporal
redundancy — all unconditional since the strict/fast removal) + native-only
carrier with no Python fallback + recursive packaging layers/zips/stego.
With the CI cache populated (`obfuscator ci trigger && obfuscator ci
download`), the carriers arrive sigstore-attested — cloud distribution
feeding the same artifact, which is the "cloud and local unified" shape:
the cloud builds the carriers, the local pipeline packs them, one artifact.

Optional additive capability, not part of the base tier: cloud remote-exec
(`--package cloud`) for function-call offloading with passkey approval —
a deployment architecture, not a protection-level increase of the artifact
itself.

## The no-weakening proof obligations, discharged

1. same-protector proof: single `build_project` — read at
   obfuscator/core/pipeline.py, cloud path emits "Standard Pipeline" and
   calls it with the same args object
2. same-runner-proof: workflow legs import-verify + enforcement-verify on
   every platform before artifact upload — a reduced runner build cannot
   pass its own job
3. no reduced path exists to fall into: the strict/fast machinery was
   deleted, not defaulted (commit 17d875bf) — weakening is impossible by
   construction, not by discipline
4. fallback policy: native-only fails closed with no embedded Python path
   (runner-verified on 5 platforms incl. Windows after the MZ-magic fix)

## What this deliberately does not claim

- stego/layers recursion is packaging-depth, not new protection primitives
- the tier does not require docker, cloud infra, or CI access — those are
  distribution/isolation conveniences feeding the same artifact
