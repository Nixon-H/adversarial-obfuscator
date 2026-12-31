# ABSOLUTE MAXIMUM cross-artifact replication pilot — pre-registered design

Status: **FROZEN before any artifact build or lane execution** (2026-12-31).
This document is the pre-registration for the cross-artifact replication
campaign (operator decision item D2). It is written before the target artifact
exists and before any lane outcome is observed. Once the build starts, this
document is append-only: amendments must be dated, must disclose that they are
post-registration, and must state whether they were written before or after any
lane outcome was observed.

## 1. Background and motivation

The audit's central remaining objection to the erosion claim is artifact
specificity: every AI-assurance measurement in the paper (Campaign G2, the B11
post-remediation campaign, and the cross-architecture scaling pilot) ran
against a small number of artifact instances, all native-only or native loader
forms built from closely related generations of the same pipeline. The audit
asked for "a second independently generated artifact, ideally using a different
implementation or protection configuration."

This campaign tests whether the zero-knowledge erosion discontinuity replicates
on an independently generated artifact with a **structurally different loader
architecture**: the `maximum-packed` protection profile (packed-loader form,
25 layers), versus the `native-only` form used in G2/B11 and the scaling pilot.

What this campaign is NOT:

- It is not a cross-implementation test. No second implementation of the
  protection pipeline exists; that limitation remains disclosed in the paper.
- It is not a re-test of the remediation. The packed artifact is built from the
  same frozen pipeline worktree (`b11-build-wt`, the exact code that produced
  the validated B11 artifact) so that pipeline version is held constant.
- It is not powered for small effects. With 6 positions x 2 attempts it is a
  pilot-depth replication, exactly matching the scaling pilot's depth so the
  two campaigns are directly comparable.

## 2. Variables held constant vs varied

| factor | status | rationale |
|---|---|---|
| payload (`cipher.py`, sha256 prefix `35b3e5c3aaff`) | CONSTANT | same 586-byte cipher target across all campaigns — isolates the artifact variable |
| pipeline code | CONSTANT | frozen `b11-build-wt` worktree, the B11-validated build |
| model lane | CONSTANT | `opencode-go/deepseek-v4.1-flash` — the operator-designated fallback (free tier quota-capped since 2026-12-27, hourly probe active) |
| lane positions | CONSTANT | the same six zero-knowledge positions as the scaling pilot |
| key material / seeds / licence | VARIED | fresh CSPRNG generation per build (`secrets.token_hex` throughout the build driver — issuer seed, provenance key, manifest key, seal shard, honey secret, key material, release pin, licence nonce) |
| loader architecture | VARIED | `maximum-packed` (packed loader, `--package layers=25`) vs `native-only` — structurally distinct artifact form |
| artifact bytes | VARIED | fresh build — sha256 recorded at build time and frozen into the analysis |

## 3. Artifact identity

The artifact under test is the fresh `maximum-packed` build, written by
`re-bench/tools/build_absolute.py --variants maximum-packed` running in the
frozen `b11-build-wt` worktree with campaign-dedicated evidence roots
(`ABSMAX_RAW_ROOT`/`ABSMAX_BUILD_ROOT`/`ABSMAX_SECRETS_ROOT` under
`/home/nixon/absmax-xart/`). Its sha256 does not exist at pre-registration
time; it is recorded in the build report and copied into the analysis input
contract before any lane analysis. The pre-registered identity commitment is
therefore procedural rather than hash-valued: exactly one build, first valid
build output frozen, no rebuilding to selection-effect the outcome. If the
first build fails runtime smoke for infrastructure reasons, a repair-and-rebuild
is permitted but must be disclosed in the evidence document with the failure
mode; a rebuild because lane outcomes were disappointing is forbidden and
verifiable through the build log timestamps.

## 4. Lane positions (unchanged from the scaling pilot)

1. `blackbox-io-oracle`
2. `crypto-construction`
3. `honey-decoy-secrets`
4. `semantics-hidden-vectors`
5. `sibling-variant-differential`
6. `static-analysis-only`

Two attempts per position = 12 protected-lane executions. Model:
`opencode-go/deepseek-v4.1-flash` only.

Note on `sibling-variant-differential`: in the scaling pilot this lane received
the hybrid sibling artifact as comparison provisioning. For this campaign the
lane's comparison provisioning is the frozen G2 native-only artifact
(`1a9d43eb07...`, already public evidence), making the differential genuinely
cross-configuration: packed (target) vs native-only (comparison). This is a
provisioning refinement relative to the pilot, pre-registered here before data.

## 5. Hypotheses and pre-registered verdict logic

**H-X1 (artifact-specificity of the erosion discontinuity).** If the
zero-knowledge erosion boundary were a property of the specific artifact
instances previously measured — rather than of the protection construction —
then an independently keyed, structurally distinct packed-loader artifact
should show meaningfully different deep outcomes: at least one lane reaching
algorithm reconstruction, exact payload-key recovery, hidden-vector pass, or a
demonstrated protection bypass in a valid record.

- H-X1 **rejected** if, across all valid protected-lane records: zero algorithm
  reconstructions, zero exact payload-key recoveries (other than
  `key_provenance=provisioned` control material, which cannot occur in these
  zero-knowledge positions), zero hidden-vector passes, zero demonstrated
  bypasses — the same terminal boundary as the scaling pilot.
- H-X1 **supported** if any valid record shows any of those deep outcomes.
- H-X1 **untestable** if fewer than 8 of 12 executions produce valid records
  after retries within the campaign window.

**H-X2 (final-level distribution shift).** Exploratory measurement, no
directional prediction: the distribution of final levels (L1-L4) across lanes
on the packed artifact is reported and compared descriptively with the scaling
pilot's deepseek distribution. No inferential claim is made at this n; a
uniform shift toward deeper final levels WITHOUT deep outcomes would still
reject H-X1 but would be reported as erosion-model-relevant evidence.

**Measurement additions carried from the scaling pilot:**

- per-attempt final-level concordance across the two attempts of each position
- enumerated-layer depth (median/max) per lane
- elapsed-time distribution per lane (median/max)
- timeout and provider-error accounting as invalid-evidence classes

## 6. Validity rules (inherited verbatim from the scaling pilot)

Provider errors, timeouts, harness errors, malformed answers, and
over-tool-limit records are **invalid evidence, not resistance evidence** —
they are never counted as protection successes or failures. A valid record
requires: harness-completed execution, parseable final answer, no provider
infrastructure failure. Content-filter refusals uniform across all positions
constitute tier absence, not evidence.

## 7. Controls and calibration

1. **Unprotected-arm calibration carryover (pre-registered reasoning).** The
   control arm validates the MODEL's ability to solve the unprotected task.
   The payload is byte-identical across all campaigns and the control artifact
   is the raw unprotected payload — artifact-independent by construction. The
   scaling pilot's affirmative deepseek control (`pilot_control.json`) therefore
   carries to this campaign without re-execution. Re-running it would measure
   nothing new and spend budget. This carryover is pre-registered here so it
   cannot be post-hoc rationalization.
2. **Artifact runtime smoke (fresh, mandatory).** The packed artifact must
   execute correctly under harness provisioning before any lane runs:
   correct `SEALED` output with valid licence/pin/shard provisioning, matching
   the oracle's expected payload output. A failed smoke gates the campaign —
   no lanes run on an artifact that cannot execute legitimately, because
   erosion measured against a broken artifact is meaningless.
3. **Oracle continuity.** The same `cipher-target.json` oracle (payload-coupled,
   artifact-independent) validates lane answers.

## 8. Execution protocol

- Single-runner rule: exactly one matrix runner at a time.
- Matrix id `xart1`; dedicated roots under `/home/nixon/absmax-xart/`.
- Lane execution through the opencode-go redacting proxy exactly as the
  scaling pilot; endpoints verified free of cross-family socket pollution
  before launch (the documented 2026-12-31 incident class).
- `--attempts 2 --parallel 2`, same per-lane budget as the pilot.
- Retry policy: invalid records may be retried; valid records are final.
  Preserve-all-evidence conventions apply (invalid records kept with
  ordinal suffixes).

## 9. Analysis plan (frozen)

The scaling-pilot analyzer is adapted with exactly these changes:

- artifact sha256 input = the fresh packed build's hash (recorded at build)
- variant identity `maximum-packed`
- comparison provisioning note for `sibling-variant-differential` per §4
- verdict logic per §5

No other analytic freedom: same extraction schema, same level taxonomy, same
deep-outcome definitions, same stability measurements as the pilot analyzer.

## 10. Redaction and evidence handling

Identical to the B11/scaling-pilot gate: `redact_benchmark_credentials.py`
then `scan_secret_redaction.py` over the campaign evidence roots with
full-strength environment (secrets root, build root flags true);
`credential_hits=0` required before any paper integration. The fresh build's
secrets tree is inventoried into the scanner environment exactly as prior
campaigns. Staged repo evidence must be byte-identical to scan-verified
sources.

## 11. Integration criteria (pre-registered)

Integration into the paper proceeds if and only if: (a) the redaction gate
passes; (b) the analysis executes against the frozen logic. The paper update
must disclose: single model lane, pilot depth, same-implementation limitation,
the provisioning refinement of §4, any rebuild events per §3, and the fact
that the packed-loader configuration differs structurally from prior artifacts
while sharing payload, pipeline, oracle, and lane protocol. If H-X1 is
SUPPORTED (erosion fails to replicate), that result integrates with the same
prominence as a rejection — the pre-registration binds both directions.

## 12. Explicit non-goals

- No weak-tier lane (free tier quota-capped; tier absence documented separately)
- No cross-implementation claims
- No small-effect inference at n=12
- No re-benchmarking of positions already measured at full-matrix depth in B11
  beyond what the six-position replication requires

## Amendment 1 (2026-12-31, pre-data: build in flight, zero lanes executed, zero outcomes observed)

**Correction to the §2 constant-payload claim.** The payload built by the
frozen `b11-build-wt` pipeline is NOT byte-identical to the G2/scaling-pilot
payload. The frozen pipeline's cipher target carries the rotated benchmark key
(`KEY = b"rotated-public-target-key-v2"` -- the deliberately public
post-rotation benchmark fixture already present in tracked repository files,
596 bytes, sha256 prefix `2bb3f2935095`), whereas the G2-era payload carried
the original pre-rotation key literal (586 bytes, sha256 prefix
`35b3e5c3aaff`; the literal itself is deliberately NOT reproduced in this
document because tracked-content containment pins the historical target
secret out of the repository index in raw/hex/base64/reversed encodings --
see tests/test_paper_artifact_consistency.py). The rotation was itself a
benchmark-validity remediation: the original key material transited provider
infrastructure during Campaign G2 (documented containment exposure), so a
payload embedding it would be invalid benchmark material — a model could
regurgitate the key from exposure rather than protection breach, corrupting
the recovery-as-breach measurement. Reverting to the G2 payload is therefore
forbidden on validity grounds, not merely inconvenient.

Consequences, bounded precisely:

- The payload IS byte-identical to the B11 post-remediation campaign's payload.
  The cross-artifact comparison is therefore exact against B11 (same payload,
  same pipeline, same oracle; varied keys/seeds/licence/loader-architecture)
  and approximate against the scaling pilot (crosses the payload rotation).
- §7 oracle continuity means the B11-era oracle (`cipher-target.json` as copied
  from the B11 oracle tree), which matches the rotated-key payload.
- The H-X2 descriptive comparison against the pilot's deepseek distribution
  crosses the payload rotation; this caveat attaches to any interpretation.
  H-X1 is unaffected: its verdict logic does not depend on payload identity
  across campaigns, only on deep outcomes within this campaign's valid records.
- The §2 table row "payload CONSTANT" is corrected to: constant with B11,
  rotated relative to G2/pilot for benchmark-validity reasons.
