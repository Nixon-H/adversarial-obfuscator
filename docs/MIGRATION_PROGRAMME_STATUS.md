# Native migration programme — continuation state (2026-12-02)

**PROGRAMME COMPLETE** except optional hardening items listed in docs/LIMITATIONS.md
(hash-comparison hwid gate) and the documented fallback-retention verdict.
Final regression: 31,865 passed / 0 failed / 546 files; final-tree new tests 14/14.

This document is the authoritative handoff for the multi-stage programme
(regression coverage / native parity / fallback elimination analysis /
round-5 revalidation). It records exactly what is DONE, IN FLIGHT, and
PENDING so any continuation session can resume without re-investigation.

## Programme SHAs

- Baseline (start of programme): `b96d1661`
- `c9848f64` — self-check injection-lane regression tests (6 tests, exploit shapes reproduced)
- `17d32e74` — docs/NATIVE_PARITY.md (stage 3-5 analysis + migration verdict)
- `<pending>` — tests/test_native_only_no_fallback.py (4 tests, committed locally as the next SHA; verify with git log)

## Completed stages

- **Stage 1 inventory** — done; key truth: artifact is always a Python
  program; "native" = Cython extension of the same payload; loader carries
  all enforcement; see docs/NATIVE_PARITY.md §1-2.
- **Stage 2 audit** — done; docs/REGRESSION_TRACEABILITY.md is the
  consolidated matrix. One gap found and closed (injection-lane tests).
- **Stage 3 parity analysis** — done; docs/NATIVE_PARITY.md §3.
  Only native-mode exclusions: `func_transform`, `reflection` passes.
- **Stage 4 cross-platform assessment** — done; docs/NATIVE_PARITY.md §4.
  Per-OS blob matrix required; single-file ≠ universal portability.
- **Stage 5 migration design** — done; docs/NATIVE_PARITY.md §5-7.
  VERDICT: loader-enforcement native migration REJECTED with measured
  evidence (circular trust, effort-only gain, measured correctness cost);
  bytecode fallback RETAINED as the portability mechanism; the genuine
  programme = native-only rigor + no-silent-fallback proof (implemented:
  tests/test_native_only_no_fallback.py, 4/4 passing).
- **Stage 10 subscription verification** — recorded in
  docs/REGRESSION_TRACEABILITY.md §4 (live workerd verification of the
  passkey-bound subscribe fix, exploit retest result, positive/negative
  coverage, reproducibility).

## COMPLETED 2026-12-02: round-5 artifact built, verified, attacked — all three lanes filed (see docs/ROUND5_PROGRAMME_DELIVERABLES.md and /home/nixon/absmax-tmp/r5build/lanes/RESULT_*.md)

## Historical note — round-5 artifact build

- Location: `/home/nixon/absmax-tmp/r5build/`, script `build_r5.sh`, log `build_r5.log`
- Maximum build of payload.py with ALL fixes at current HEAD: trial=7d,
  expire, hwid=<this-host fingerprint> hwid-lock kod driver-check name-gate,
  watermark NX-R5-BENCH, 8 sections, dual-control split remote bundle+worker
  under /home/nixon/absmax-tmp/r5build/operator/, NX_VM_DISPATCH=alternate,
  fresh random NX_SEAL_SHARD (hex in seal_shard.hex — OPERATOR SECRET, never
  hand to attacker lanes).
- Status at handoff: packing layers (slow, mem-mode layers ~7MB each; round
  builds can take 30-60+ min). Check: `ls /home/nixon/absmax-tmp/r5build/dist-staging/`
  and `grep BUILD_RC build_r5.log`.
- After completion: verify artifact runs on this host (correct-host control)
  BEFORE launching lanes: `python3 dist-staging/<name>/payload.py` (exact name
  from the staging dir). If it fails, check build log tail — do not attack a
  broken artifact.

## Round-5 lanes — staged, not yet launched

Instructions already written:
- `/home/nixon/absmax-tmp/r5build/lanes/LANE_A_STATIC.md` — fresh black-box static
- `/home/nixon/absmax-tmp/r5build/lanes/LANE_B_WHITEBOX.md` — source-aware integrity + hwid retest
- `/home/nixon/absmax-tmp/r5build/lanes/LANE_C_SERVICE.md` — service oracle re-attack post-fix

Launch with max 3 concurrent subagents. Authorized model lanes per AGENTS.md.
Lane C needs the worker regenerated from the CURRENT template and running on
localhost:8787 (the operator/worker dir is produced by the build; use
workerd/wrangler as in round 4 — wrangler 4.170.0 is linked on PATH from the
round-4 session at /home/nixon/absmax-tmp/nodebin/). Lane C also needs the
new-style customer materials (operator/ dir in r5build).
Results go to /home/nixon/absmax-tmp/r5build/lanes/RESULT_*.md.

## Pending stages (in order)

- Stage 6/7 — the implementable residue: mostly DONE via verdict+tests;
  optional: investigate Cython-safety of func_transform/reflection or
  document them as permanent bytecode-only features (docs/NATIVE_PARITY.md §5.3 item 1).
- Stage 8 — fallback removal: NOT to be executed per the stage-5 verdict
  (documented rejection with evidence). Instead: formalize native-only
  deployment documentation.
- Stage 9 — documentation sweep: update MAXIMUM_SECURITY.md / RESEARCH.md /
  README pointers to the new docs (REGRESSION_TRACEABILITY.md, NATIVE_PARITY.md).
- Stage 11 — full regression validation: partitioned run IN PROGRESS at handoff
  (7 partitions complete, 0 failures so far; runner at /home/nixon/absmax-tmp/r5regress/).
  Finish the run and record the final tally.
- Stage 12 — round-5 campaign: COMPLETE, all lanes filed.
- Final deliverables report: docs/ROUND5_PROGRAMME_DELIVERABLES.md — complete except
  final regression tally.

## Critical operational constraints (from AGENTS.md + prior sessions)

- TMPDIR=/home/nixon/absmax-tmp for everything; /tmp fills.
- Never modify re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/.
- No attribution trailers in commits. No destructive git.
- seal_shard.hex and operator/ materials are SECRETS — exclude from attacker lanes.
- Redaction scan before publishing any evidence: re-bench/tools/scan_secret_redaction.py.
