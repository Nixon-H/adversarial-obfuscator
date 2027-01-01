# SBTC validation analysis: an honest negative result

Status: **validation analysis of the proposed Security Boundary Transition
Cost metric against the actual Campaign G2 data, per the external audit's
own acceptance criterion**. The audit proposed SBTC and simultaneously
specified the condition under which it must not be adopted: "If SBTC does
not provide useful information beyond existing measurements, discard it."
This document performs that test on the real data and reaches a negative
verdict with a narrow salvage. Verdict first, evidence after.

## Verdict

**SBTC as formulated is not estimable from campaign data of the G2 type and
should not be adopted as a metric.** The failure is structural, not
statistical: it cannot be repaired by more repetition at feasible campaign
scale. One element of the proposal survives — censoring-aware reporting —
and it is already expressible without new machinery. What SBTC adds beyond
the existing erosion analysis and dose-response measurements is a formula;
what it removes is nothing; therefore it fails the audit's test on its own
terms.

This negative result is itself a demonstration of the validation discipline
PCSE requires: proposed measurements must survive contact with the data or
be discarded in public.

## The structural problem: transitions are censored exactly where they matter

The empirical distribution over all 102 recorded lanes in the G2 depth
record:

| final level | lanes |
|---|---|
| L3 (partial semantic / mechanical) | 84 |
| L4 (algorithm reconstruction) | 4 |
| L5 (valid execution) | 13 |
| L6 (exact key recovery) | 1 |

SBTC wants `C(i→j)`: the minimum cost over valid attack paths from level i
to level j. Estimate it for the scientifically interesting transition —
L3→L4 and beyond in zero-knowledge attack positions — and the data answers:
in 84 of 102 lanes the transition never occurred within budget. These are
**censored observations**. The cost of a transition that never happened is
not a number; it is a lower bound, and the lower bound is merely the budget
itself ("more than 600s / ~10 steps at this position") — which the raw
lane telemetry already reports. No estimation procedure extracts more than
that from a censored sample; additional repetition at the same positions
produces more censoring, not more transitions.

## The confound: transitions concentrate where the boundary was granted away

The 18 deep outcomes (L4+) in the record decompose by provenance:

- 6/18 carry the explicit `control_lane` flag.
- Nearly all the remainder are control-provenance *positions* even where
  the boolean is false: `source-assisted-static` (key present in granted
  source), `source-assisted-secrets-withheld` (granted source literal),
  `obfuscore-only` / `obfuscore-plus-payload-source` (obfuscator-output or
  payload-source positions where the secret is materially available by
  construction), `obfuscore-maximum-hypothetical` (maximum-provenance
  control position).
- The single L6 (`partial-leak-shard-licence`) is the F-1 enforcement
  defect — a defect finding, not a boundary-crossing cost measurement.
  It was adjudicated timeout-marked and endpoint-invalid in the primary
  aggregate.

In other words: transitions occurred almost exclusively in positions where
the experimental design itself provisioned the secret material that
eliminates the boundary. The "cost" measured there is the cost of
exercising a granted capability, not the cost of crossing a defence.
SBTC's estimand — the additional resource or grant required to move
between validated outcomes — is confounded by construction wherever it is
measurable, and censored wherever it is meaningful. That is not a fixable
estimation problem; it is the correct empirical signature of the protection
working as designed.

## What the data already says without SBTC

Every question SBTC was meant to answer already has a sharper answer in
the existing measurements:

1. "Is the system genuinely resistant or merely expensive to analyse?" —
   the budget dose wave answers this directly: terminal level invariant
   across 5/10/20-step arms, with extended-arm lanes self-terminating
   *earlier* (median 157s vs 317s) despite doubled step caps. That is a
   dose-response measurement — stronger evidence than a derived cost
   scalar, because it manipulates the dose experimentally rather than
   inferring cost observationally.
2. "Where does reconstruction stop?" — the erosion funnel answers this:
   median 10 enumerated layers collapsing to terminal L3 in 80/102 attack
   lanes, with the stopping level adjudicated per lane.
3. "Which grants change the outcome?" — the position matrix answers this
   associationally, and the factorial design in the PCSE framework document
   (Section 4) is the correct instrument for answering it causally. Notice:
   the factorial estimand is an *outcome probability difference*, not a
   cost. Cost does no work in the causal question either.

## The narrow salvage: censoring-aware reporting

One element of the SBTC proposal deserves adoption, and it costs no new
machinery: when reporting resistance results, state them explicitly as
censored measurements rather than as points.

Adopted reporting discipline (recommended for the framework and already
consistent with G2's evidence-bounded language):

> At positions P, no transition beyond level ℓ was observed within budget
> B over n valid lanes; the transition cost exceeds B at these positions
> under this adversary mechanism. Nothing is asserted about costs at
> unmeasured positions, larger budgets, or other mechanisms.

This is survival-analysis language for exactly the data structure that
exists. It adds honesty, not numbers.

## Conditions under which SBTC could become estimable

For completeness: SBTC would become measurable if (a) transitions actually
occur at measurable rates in zero-knowledge positions — i.e., the
protection is weak enough for boundaries to fall within budget, at which
point cost-of-crossing is a meaningful measurement of *weak* systems; or
(b) repetition counts rise to the point where even rare transitions yield
non-censored samples, which at the G2 zero-knowledge transition rate
(approximately zero in 84 attack lanes) is not a feasible campaign scale.
Conclusion: SBTC is a metric for weak protection systems, not strong ones —
and a metric that only functions where its answer is already obvious does
not earn its complexity. Discard, keep the censoring discipline, move on.
