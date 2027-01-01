# B09: Second model/provider attacker lane

- **Status:** RESOLVED (second-lane evidence requirement satisfied at full-matrix
  depth; the weak capability tier remains unavailable and is carried as a
  disclosed limitation, not as part of this blocker's acceptance criterion)
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** AI subagents: Beam Contributor, Iceman Contributor Free, SubQ Savant 1.4 Free (free OpenCode models)
- **Closure commit:** integration commit on `ai-publishability` (self-reference
  impossible by construction)
- **Evidence required:** pinned model/provider metadata + results under same
  protocol — satisfied at full-matrix depth by the pre-registered beam
  replication (`re-bench/matrix-replication-beam/`, claim C21)
- **Notes:** Full second-lane coverage now exists at two depths. (1) The
  pre-registered capability-scaling pilot executed a second architecturally
  distinct frontier-adjacent model lane (`opencode-go/beam-contributor`)
  against the frozen G2 artifact alongside the primary deepseek lane family —
  12 valid lane executions per model (2 attempts × 6 zero-knowledge
  positions), calibration and control passes affirmative in both, terminal
  boundary identical across architectures, architecture-sensitivity hypothesis
  rejected by the pre-registered verdict logic (`re-bench/scaling-pilot/`,
  claim C18). (2) The pre-registered full-matrix replication executed the
  complete 76-position v2 matrix under `beam-contributor` against the
  byte-identical frozen B11 v2 artifact: 76/76 valid positions after one
  disclosed retry, zero deep outcomes outside control-provenance classes,
  erosion funnel replicated in compressed form (`re-bench/matrix-replication-beam/`,
  claim C21). MATERIAL sensitivity caveat carried forward unchanged: deepseek's
  six deep-outcome cells are all control-provenance classes and beam reproduced
  none of them (L3 in all six) — beam's nulls are consistency evidence within
  its capability envelope, not positive sensitivity. Earlier history: three
  free OpenCode model families completed the bounded matched-control pilot
  (`docs/evidence/ai_assurance/matched_control_pilot.md`), all returning
  null/null. REMAINING OPEN TIER EVIDENCE (not this blocker's acceptance
  criterion): the weak capability tier (`iceman-contributor-free`) is absent
  through provider-upstream content filtering — including its controls, so no
  valid observations exist at all; this tier absence is a disclosed limitation
  in the manuscript and must not be read as evidence that weak models cannot
  attack the protection.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`

## Historical record (kept intact)

This record previously read `PARTIALLY_RESOLVED (free-model pilot lanes only;
G2-protocol lane pending)`. That was accurate before the scaling pilot and the
full-matrix beam replication completed; the transition above reflects those
completed experiments, and the sensitivity caveat is preserved rather than
smoothed over.
