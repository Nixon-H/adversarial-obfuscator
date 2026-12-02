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
    --package native-only all \
    --opt-level 5
```

**Correction 2026-12-03**: an earlier revision of this document said
`--opt-level 2`. Wrong — O2 is the "balanced" rung (11 of 17 canonical
transform flags). The ladder runs O0..O5 and O5 ("aggressive") is the only
rung that resolves all 17 canonical flags (the 6 base mutations plus junk,
decoys, minify, const_unfold, call_indirection, reflection, dataflow,
watermark, variant_pool, fragmentation, provenance). The error was caught by
operator review asking exactly the right question: why so few flags?

Why the command is still short — the flags are not where the protection
lives. The pipeline's `default_options` already hard-enable fifteen
transforms on every build regardless of flags: cfg_flatten,
opaque_predicates, bogus_exceptions, mba_subs, fragment_strings,
unicode_ids, symbol_rename, strip_meta, split_vars, unfold_constants,
enhanced_junk, break_decompiler, code_checksums, obf_calls,
exception_flow (plus residue_random). `--anti-rea-level` defaults to
`maximum`; section-split and split-bootstrap default on. Most CLI flags in
this tool exist to DISABLE or tune protections, not to enable them — that
is the deliberate design, because a protection you must remember to ask
for is a protection most artifacts will not have.

What `--opt-level 5` adds over the defaults: the full canonical ladder —
decoys, dataflow, fragmentation, provenance, variant_pool, watermark-class
transforms — resolved through `obfuscator/opt_levels.py::resolve`, with
explicit user flags always winning over the level resolution.

Honest remainder — four transforms are default-OFF in `default_options`
(`dynamic_code`, `attention_poison`, `decoy_apis`, `adaptive_rewrite`).
They are NOT part of the documented maximum because their default-off
rationale has not been re-verified: enabling transforms whose exclusion
reason is unknown is exactly how "maximum" becomes "broken artifact".
Before any of them joins the tier, each needs its own evidence pass —
that is future work, recorded here rather than glossed over.

Deployment-binding flags (`--licence`, `--web3`, `--bind`, `--watermark
MSG`, `--access`) are deliberately absent from the tier: they are not
protections but operator-deployment bindings that require your
infrastructure values. They compose freely with the command above.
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
