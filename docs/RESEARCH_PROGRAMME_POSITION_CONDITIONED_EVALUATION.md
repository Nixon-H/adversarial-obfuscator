# Research programme direction: position-conditioned security evaluation

Status: **proposed research direction, not an established framework, not a
campaign design**. This document records the forward direction identified in
the 2027-01-01 external audit so it is not lost. No campaign is pre-registered
here; nothing in this document is evidence. When and if the operator directs a
campaign, the project convention applies: a pre-registered design document
frozen before any measurement, with its own amendments-of-record discipline.

## The direction

Campaign G2's transferable kernel is not the specific pipeline it measured.
It is the proposition that the security of protected software against an
autonomous adversary cannot be characterised by a single attack-success rate,
but must be measured as a function of:

- **access position** — what the adversary possesses or can observe;
- **secret availability** — which runtime secrets and keying factors are granted;
- **execution capability** — whether the adversary can execute, instrument,
  modify, or observe the target;
- **infrastructure access** — chain state, signing infrastructure, build metadata;
- **budget** — time, interaction steps, tool calls, compute;
- **evidence validity** — whether an alleged recovery passes cryptographic or
  semantic verification, as distinct from the adversary merely reporting success.

The causal form of the research question: *which combinations of adversarial
capability and information availability are sufficient to cross particular
security boundaries, and which are not* — measured through the marginal effect
of each access grant, including interactions (a factor worthless alone may be
decisive in combination; factorial designs are the natural instrument).

## What Campaign G2 already establishes (citable as such)

- the multi-position protocol itself, with validity-aware scoring;
- the measured enforcement-versus-confidentiality distinction;
- hidden-vector semantic validation against claimed reconstruction;
- the defect-remediation-rebenchmark chain (F-1, F-1b, three-stage remediation);
- erosion analysis describing where reconstruction stops;
- pilot-depth replication: cross-architecture, cross-artifact, budget, and
  cross-implementation.

## What the generalisation requires (none exists yet)

1. Protection targets developed independently of this pipeline — multiple
   architecture families, multiple independent implementers. A benchmark
   another research group can use against its own protected software is more
   valuable than one describing only this system.
2. Positive sensitivity controls in every lane family — the second-lane
   replication's null sensitivity result is the standing object lesson.
3. Independent research-team replication, including published discrepancies
   and unsuccessful reproductions. AI-model review of the same code is not
   independent validation.
4. Validation that position-grant effects are measurable rather than artifacts
   of one harness — the marginal-effect estimates must survive harness variation.
5. Any transition-cost metric (the audit's "SBTC" sketch or similar) must be
   validated to add information beyond the underlying measurements, or
   discarded. A simple validated metric beats an impressive-looking arbitrary
   formula; the underlying measurements must always be reported alongside.

## Programme shape the audit recommends (recorded, not endorsed into existence)

- Paper 1: Campaign G2 — the foundational study (the current manuscript).
- Paper 2: the general evaluation framework, formalised and validated across
  independent protection targets.
- Paper 3: cross-model/cross-architecture replication with external teams.
- Paper 4: NXAE2 — the cryptographic engineering study, with independent human
  cryptographic review.

## Programme artifacts (2027-01-01)

The agent-actionable intellectual core now exists in `docs/pcse/`:

- `PCSE_FORMAL_FRAMEWORK.md` — the mathematically precise framework:
  configuration space, outcome lattice, validated-vs-reported outcome
  separation, causal estimands (marginal and interaction effects),
  identification requirements, falsification conditions, and an honest
  instantiation map of what G2 does and does not establish.
- `ASRE_CHAIN_SCHEMA.md` + `asre_f1_chain.json` + `validate_asre_chain.py` —
  the machine-readable defect-remediation-rebenchmark chain schema,
  demonstrated on the real F-1/F-1b chain; the instance validates PASS
  with 5 disclosed historical gaps visible by design rather than hidden
  in prose.
- `SBTC_VALIDATION_ANALYSIS.md` — the honest negative result: the proposed
  transition-cost metric is structurally non-estimable on campaign data
  (transitions censored exactly where meaningful, confounded by
  provisioning wherever measurable) and is discarded per the audit's own
  criterion; the censoring-aware reporting discipline is salvaged.
- `G3_CORPUS_SPECIFICATION.md` — the multi-target corpus design with the
  independence requirements stated as hard constraints, including what
  cannot be built first-party.

What remains human-external is unchanged: independent teams, independent
adjudication, independent execution, independent harness re-implementation.

## Hard constraints carried forward

- Implementation-independent is not author-independent: both existing
  protection families share one authoring process. Any future claim of
  generality must reckon with that.
- The B11 containment deviation permanently affects interpretability of any
  future measurement involving the exposed derivation inputs; the operator
  mitigation is secret rotation for any future campaign.
- Nothing in this direction relaxes the evidence-handling, redaction, or
  pre-registration discipline the project already enforces.
