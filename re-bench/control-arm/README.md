# ABSOLUTE MAXIMUM matched control arm — pre-registered tooling

This directory contains the complete tooling for the unprotected-control arm
of the ABSOLUTE MAXIMUM benchmark, committed **before any matrix outcomes
exist** as a pre-registration of the execution and analysis pipeline.

- `FROZEN_PROTOCOL.md` — the frozen methodology protocol (sha-256 pinned in
  the blocker ledger before execution).
- `lane_list.json` — the frozen 60-lane matrix (source-free wave-1 scenarios,
  identical scenario set to the protected arm).
- `protected_arm_reference.json` — per-lane protected-arm outcome statistics
  derived from the completed G2 campaign (the frozen comparison baseline:
  0/60 exact recoveries, 0/60 hidden-vector passes, 3 output-vector
  recoveries; median 215.0s / 9 tool events).
- `control_driver.py` — per-lane driver: workspace provisioning identical to
  the protected-arm harness, bwrap isolation, two-turn invocation shape
  verbatim, validation chain identical.
- `run_matrix.py` — resumable 60-lane orchestrator: family-round-robin
  truncation-resilient ordering, bounded parallelism, free-route failover,
  quota-exhaustion pauses with periodic re-probing.
- `analyze_control.py` / `integrate_control.py` — analysis/integration
  pipeline: validity classification per the frozen protocol, Wilson
  confidence intervals, family stratification, protected-arm comparison.

Paths inside the scripts are operator-local absolute paths, consistent with
the benchmark harness tradition in `re-bench/tools/`; the artifacts they
operate on are external evidence, copied into the repository when outcomes
exist. End-to-end validation state before execution is documented in
`PREP_VERIFICATION.md`: full-pipeline mock lanes, attacker-mock validation in
both directions, a complete 60-lane orchestration dress rehearsal with a
stubbed model binary, and byte-identical prompt-template verification
against the protected arm's recorded prompt hashes (only the variant token
differs).
