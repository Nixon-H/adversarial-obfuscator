# The unified absolute-maximum tier

> **Control-surface note (2026-12-09).** This is a dated 2026-12-02 analysis
> snapshot. The `--opt-level`/`--lowering`/`--anti-rea-level`/`--exclude`/
> `--skip` spellings it references were removed entirely on 2026-12-09:
> protection is fixed at maximum and nothing that reduces security exists as
> an option. The analysis is retained as the historical record of what the
> invocation paths did on that date; use [`CLI.md`](CLI.md) for the current
> surface.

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

The four-transform investigation — COMPLETED 2026-12-03, verdicts:

1. **dynamic_code — already IN the maximal tier.** It maps to the ladder's
   `reflection` flag via `OPT_LEVEL_TO_AST`, so `--opt-level 5` enables it.
   Live-verified: O5 build logs "Opt level: level 5 [ACTIVE]" + "Applied 25
   mutations [ACTIVE]", artifact executes correctly. The False in
   `default_options` governs only the non-loader mutation path; the loader
   build carries its own ast_options where the ladder resolution applies.

2. **decoy_apis — already IN the maximal tier** (ladder `decoys` flag).
   Same verification chain. The "[+] Decoy APIs" print is invisible in
   normal builds because of the log-redirect architecture, not because the
   transform is absent — execution correctness verified end-to-end.

3. **attention_poison — ON BY DEFAULT at maximum, in the emitter.**
   CORRECTION 2026-12-03: the earlier verdict here was wrong, caught in the
   full re-read. `scripts/build.py::_apply_rea_shields` resolves the whole
   counter-REA shield family with `anti_rea_level` defaulting to maximum —
   `fam("attention")` is true unless the level is lowered or the family
   explicitly excluded, so attention_poison runs at strength 8 on every
   default emitter build. It was never unreachable and never opt-in; the
   error came from examining only the loader CLI's flag surface and
   missing the emitter's family-resolution mechanism. Semantics verified
   non-breaking (in-process test: poisoned AST compiles, executes, correct
   output; trivial inputs are near-inert because amplification needs
   existing structure). The REAL architectural split, documented honestly:
   the shield families (attention/honey/traps/storyline/llm-resilient/
   decoy) are wired through the emitter entry point; the loader pipeline
   wires AntiReaInjector (bait/armor/classifier) at maximum plus the AST
   ladder, but its ast_options do not carry the emitter shield keys — the
   two entry points apply overlapping-but-distinct counter-REA layers.
   Nothing is turned off anywhere; this correction is documentation-only.

4. **adaptive_rewrite — correctly NOT a general tier member, by design.**
   It consumes a `WeaknessProfile` (failed metrics, weak scores,
   recommended actions) produced by the benchmark feedback loop
   (`scripts/benchmark/feedback.py`). Without profile data it has nothing
   to adapt to. It is benchmark-machinery, not a general protection —
   default-off is architectural correctness, not neglect.

Retracted: the wiring-gap paragraph that stood here was based on the same
incomplete read — the emitter wires attention_poison by default at
maximum; there is no gap to close. Operator rule confirmed 2026-12-03:
defaults stay on; documentation gets corrected to match reality, never
the reverse.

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


## 2026-12-03 wiring closure + composition defect evidence

**`attention_poison` wiring gap CLOSED** (`7b6a1ef4`): the loader pipeline's
`_anti_rea_ast_config` now carries `attention_poison` with the same level
semantics the emitter applies at maximum (maximum=8, balanced=3,
stealth/off=0). Verified end-to-end: pipeline build executes correctly with
the wiring active. The maximal command above now covers the full counter-REA
surface reachable through the loader path — no extra flags needed.

**Confirmed defect on the record — emitter→loader composition deadlocks**:
feeding `scripts/build.py` maximum output (self-executing correctly on its
own) into the loader produces an artifact that hangs in
`_nx_fg_wait_mirror` — the fork-guard mirror handshake never completes when
the payload is pre-hardened emitter output. Docs present the two entry
points as alternatives, so composition was never a promised path; the wiring
closure above is the correct resolution instead of composition. Reproduction
preserved; root-cause fix of the fork-guard interaction is future work.

**Scenario-matrix artifact evidence (2026-12-03)**: the maximal command
built a TOTP+contract-gated simulation payload (381KB native-only artifact);
positive control reveals the secret with valid factors, negative controls
deny with bad/absent factors. Blackbox/whitebox attack lanes run against it
through the OpenKodo deepseek lanes — verdicts recorded in the campaign
results.
