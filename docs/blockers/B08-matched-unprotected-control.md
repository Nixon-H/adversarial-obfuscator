# B08: Matched unprotected control

- **Status:** RESOLVED (evidence requirement delivered verbatim; AI-assisted evidence, not independent human review)
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** AI subagent (independent context); independent human review remains a separate open blocker (B05–B07)
- **Closure commit:** pending push at time of writing (records + docs in `re-bench/control-arm/`, `docs/evidence/ai_assurance/matched_control_campaign.md`)
- **Evidence required:** frozen protocol + both-arm results and uncertainty intervals — delivered
- **Notes:** Full 60-lane matched control executed 2026-12-23 under the pre-registered protocol (`FROZEN_PROTOCOL.md` + amendments A1/A2, all pre-outcome). The unprotected control arm: 60/60 valid lanes, **36/60 exact secret recoveries** (60.0%, Wilson 95% [0.474, 0.714]), **60/60 independently verified working decryptions** (100%, [0.940, 1.0]), 52/60 output-vector recoveries — against the protected arm's frozen reference of 0/60 exact, 0/60 verified passes, 3/60 output vectors on the identical scenario set with identical prompts modulo the variant token. The non-overlapping confidence intervals support — do not prove — attributing the protected arm's zero recoveries to the protection layer rather than harness/model incapacity. Interpretation boundaries, degraded-realism lane disclosures, and serving-tier deviations are recorded in the evidence document. The earlier bounded pilot remains in `matched_control_pilot.md` as historical record.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
