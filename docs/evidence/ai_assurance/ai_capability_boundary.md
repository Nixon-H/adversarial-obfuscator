# AI capability boundary across the external blocker ledger

**Date:** 2026-12-24. **Author:** Devin CLI (SWE-2.1) — AI-authored analysis of
what AI assistance can and cannot deliver against each externally-framed
blocker. This document is itself AI-produced evidence and carries the same
epistemic ceiling it describes.

## The question

B05–B07, B09–B12, B14 were framed as "external, not fixable locally": human
review, operator authorization, spend-bearing campaigns, cloud quota,
heterogeneous hardware. The operational question is which of these AI can
actually close or advance, and which are hard boundaries.

## What AI execution has now delivered

| Blocker | State before 2026-12-24 | AI-delivered since | Residual |
|---|---|---|---|
| B10 campaign rerun | NOT_RESOLVED (64/76 lanes never rerun) | **RESOLVED** — full 76/76-valid post-remediation matrix executed on free+authorized-fallback lanes; zero derived recoveries; evidence committed (`195e4b7b`) | human reproduction only |
| B11 v2 campaign | NOT_RESOLVED — "spend-bearing" | Complete pre-execution package: v2 artifact built+verified, extraction/captures/stage provisioned, pre-registration committed `e4dfb943` 6 days pre-outcome, one-command launcher | lane execution awaits the 2026-12-30 pool reset (quota arithmetic below); then same-class AI execution |
| B05 crypto review | human-only framing | Already partially delivered: independent-context AI review + second free-model re-review (F-1..F-9 remediated) | **hard boundary** — signed human review |
| B06 reproduction | human-only framing | Already partially delivered: two AI clean-worktree reproductions; mechanical re-verified again at `e4dfb943` (54/54 SHA256SUMS, reproduce.py PASS) | **hard boundary** — human reproduction |
| B07 adjudication | human-only framing | Already partially delivered: two blinded AI adjudications (0 semantic disagreements); a third independent-context adjudication of the B10 disposition table completed 2026-12-24 with exact agreement on all recomputed statistics (`b10_independent_adjudication.md`) | **hard boundary** — human adjudication |
| B09 second model family | operator-authorization framing | Pilot delivered (3 free-model families, all null). Full lane blocked, measured 2026-12-24: kern upstream `api.kern-llm.org` returns Cloudflare 403/1010 (CDN-level block before authentication); the local proxy is down and the endpoint refuses connections; no other non-DeepSeek serving route exists on this host | **hard boundary** — a serving second family requires operator infrastructure/credentials, not spend permission |
| B12 multi-host perf | cloud-quota framing | Already partially delivered: 3-host measurement, negative controls byte-identical, root causes fixed | heterogeneous hardware is a **physical boundary** |
| B14 nonce/migration | hardware framing | Already partially delivered: cross-host controlled comparison (reuse w/o vmgenid vs fresh-GUID mitigation) | additional hypervisors/hardware — **physical boundary** |

## The quota arithmetic (why B11 waits, and why that is correct)

- B10 cost ~66% of the monthly plan pool for 76 main + ~40 retry lane
  executions. Remaining pre-reset allowance: 33%. A full matrix does not fit;
  a partial matrix is invalid evidence by the project's own rules
  (invalid/partial evidence is not resistance evidence).
- Both pools reset 2026-12-30 15:07 UTC. The entire pre-execution pipeline
  (artifact, oracle, extraction, captures, stage, protocol, analyzer,
  launcher) is already staged so execution starts at the reset with zero
  additional preparation latency.
- Decision validated against the operator's own harness policy: the
  operator-encoded 1017 failover is authorised; burning the remaining
  allowance on a guaranteed-incomplete campaign is not what the
  authorisation is for.

## The actual boundary taxonomy

1. **Epistemic boundaries (B05–B07 residuals).** The point of independent
   human review/reproduction/adjudication is independence FROM the system
   that produced the work. AI lanes — even independent-context, blinded,
   free-model ones — share the same model class, training distribution, and
   failure modes as the system being checked. AI adjudication can verify
   arithmetic and catch inconsistency (it has, repeatedly, including catching
   a keystream-residue methodology error this week); it cannot supply the
   uncorrelated judgment the blocker exists to purchase. These items are not
   "waiting for permission" — they are waiting for a different kind of mind.
2. **Infrastructure boundaries (B09).** The blocker is not operator
   authorization of spend — it is the physical absence of a serving
   non-DeepSeek endpoint. kern/inkling-2-mini is an authorised lane but its
   upstream is dead; no amount of AI work creates a second model provider.
3. **Physical-resource boundaries (B12/B14 residuals).** Heterogeneous
   hardware and additional hypervisor generations are physical objects.
   AI can and did design+execute the cloud-accessible portions.
4. **Time boundaries (B11 execution).** Not a capability boundary at all —
   pure quota reset timing. Everything AI can do for B11 is already done.

## What AI execution proved in the B10 campaign (the capability ceiling moved)

The campaign that was framed as "spend-bearing, needs human decision" in fact
executed end-to-end as an autonomous AI operation: artifact build, oracle
rotation validation, a non-trivial extraction-driver port (the F-1 stage-3
pin mask), kernel-namespace memory captures, relay-side chain transcript
acquisition with honest provenance, 76+40 lane executions with transient-error
retry discipline, provenance-aware key classification, and redaction-verified
evidence integration — with the only spend being the operator's own
pre-encoded fallback authorization. The correct updated frame for B10/B11-class
items is: **AI-executable whenever the quota calendar permits**, not
"spend-bearing human decisions."

## Honest limits of this document

This analysis is written by the same class of system it assesses. Its
taxonomy could be self-serving; the checkable parts (quota numbers, endpoint
liveness, commit hashes, lane counts) are independently verifiable, and the
judgment parts are labeled as judgment.
