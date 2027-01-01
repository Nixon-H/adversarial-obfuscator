# Campaign G3 benchmark corpus: specification

Status: **proposed corpus design, not a campaign design, not built**. This
document specifies what a multi-target benchmark corpus must look like for
PCSE validation to mean anything. It is written against the central lesson
of the G2 lineage: implementation-independent is not author-independent,
and a benchmark that only describes its authors' own protection system is
evidence about that system, not about the evaluation methodology.

## 1. Purpose

The corpus exists to answer one question: does the position-conditioned
evaluation methodology produce consistent, interpretable security-surface
measurements when applied to protection systems its designers did not
build? Everything in the design serves external validity of the
methodology, not coverage for its own sake.

## 2. Scale targets (proposed, not results)

| dimension | target | constraint |
|---|---|---|
| independent protection targets | 8–12 | each a complete, executable protected artifact |
| protection architecture families | 4–6 | meaningfully distinct protection mechanisms |
| agent/model configurations | 5+ | with positive sensitivity controls in every family |
| independent research teams | 3+ | see §4 — this is the hard requirement |

These numbers are design targets chosen for diversity coverage, not
statistically justified minimums. A power analysis belongs in the campaign
design document once transition rates from pilot data exist — and the SBTC
validation analysis (this directory) demonstrates why naive power intuition
fails here: censored transitions dominate, and the estimands are outcome
probabilities, not costs.

## 3. Target diversity requirements

The corpus must span axes that plausibly interact with agentic adversary
capability:

- **Artifact class**: native compiled+encrypted payloads; VM-based code
  protection; Python-to-native pipelines; managed-runtime protectors
  (.NET/Java) where agent tooling differs materially.
- **Key architecture**: single-factor embedded derivation; multi-factor
  all-required combiners (G2 lineage); external-secret provisioning;
  hardware-anchored or attestation-dependent keying where reproducible in
  a benchmark environment.
- **Enforcement structure**: license gates, integrity self-checks,
  anti-instrumentation, environment-sensitive behaviour — each present in
  at least one target and absent in at least one, so position-conditioned
  effects are separable.
- **Environment**: at minimum Linux userspace and one additional OS or
  sandboxing regime; the execution-capability lattice element must be
  implementable identically across targets (consistency requirement for
  causal estimands).
- **Provenance diversity**: targets must not share authors, toolchains, or
  design lineage beyond what the architecture family itself implies.

## 4. The independence requirement (the hard part)

G2's honest self-indictment applies: both existing protection families
share one operator-side authoring process, and every validation lane ran
on first-party infrastructure. For G3, each of the following must come
from outside the authoring organisation, or the corpus is internally
honest about which do not:

1. **Target authorship**: at least half the targets authored by parties
   with no involvement in the evaluation harness. Commercial protectors
   used with permission count; open-source protector outputs built by
   their own maintainers count; in-house re-implementations of other
   designs count partially and must be disclosed as such.
2. **Harness re-implementation**: at least one independent implementation
   of the validation/scoring layer against the published artifact format.
   G2's reproduce.py/scoring_verifier.py chain is the template — and its
   known limit: same-author verification is not independent verification.
3. **Adjudication**: inter-rater measurement on the outcome lattice —
   at least two independent adjudicators on a lane sample, with agreement
   statistics published whether or not they are comforting.
4. **Execution**: at least one full matrix executed by an independent
   team on its own infrastructure, with discrepancies published including
   unsuccessful reproductions.

## 5. Mandatory design elements inherited from G2

These are non-negotiable because G2's audit history demonstrates the cost
of each one's absence:

- **Positive sensitivity controls in every lane family**: every model/
  agent configuration must demonstrate it can recover what is recoverable
  in a comparable control before any of its null results count as
  resistance evidence. The beam replication's capability-envelope caveat
  is the standing object lesson.
- **Pre-registration with frozen verdict logic**: analysis code committed
  before lanes execute; amendments of record as the only post-data design
  changes; invalidated passes preserved with `.invalid` naming, never
  deleted.
- **Validity separation frozen ex ante**: exclusion classes decided before
  execution; the validity matrix published as part of the result.
- **Redaction inventory coverage verified pre-launch**: the fam2
  Amendment-1 instrument defect (target key inside the redaction inventory)
  and the B11 containment deviation both trace to inventory-coverage
  failures; G3 requires a canary-verified inventory before any lane runs
  and a containment incident protocol with mandatory disclosure.
- **Secret rotation on exposure**: any derivation input exposed to a
  provider boundary is rotated out of future measurement campaigns, because
  future models trained on provider traffic make recovery measurements
  uninterpretable.
- **Hidden-vector semantic validation**: claimed reconstructions execute
  against held-out vectors; reported success is never evidence.
- **Censoring-aware reporting**: resistance results stated as bounded
  non-crossings at measured positions/budgets, never as proof of
  resistance (see SBTC validation analysis).

## 6. What can be built first-party now vs what waits

Buildable without external parties (and therefore plausibly near-term):
the corpus format specification, the target-ingestion contract (what a
submitted target must ship: artifact, position-grant manifest, hidden-
vector validator interface, provenance declaration), the harness generalisation
layer, the validation/scoring specification against which independents
re-implement, and a pilot corpus of the existing two families used strictly
for harness shakedown — labelled as author-shared and excluded from external-
validity claims.

Not buildable first-party: independent targets, independent adjudication,
independent execution, independent harness re-implementation. These are
collaboration commitments, not engineering tasks. The corpus design
therefore ships in two tiers: a **pilot tier** that is honestly
first-party throughout, and a **validation tier** whose entry requirements
are the independence commitments above. Claims made on the pilot tier
carry the same author-shared caveat as the G2 lineage; claims requiring
external validity may only cite the validation tier.

## 7. Relation to the PCSE validation programme

This corpus is item 5 of the validation programme in
`PCSE_FORMAL_FRAMEWORK.md` §10 — the external-validity step. Items 1–4
(independent re-implementation of scoring, repetition study, factorial
pilot, mechanism diversity with positive controls) are cheaper and
prerequisite: they establish that the measurement instrument itself is
sound before asking whether it generalises. Building the corpus before
those are done risks a large, diverse, well-governed measurement of a
broken instrument.
