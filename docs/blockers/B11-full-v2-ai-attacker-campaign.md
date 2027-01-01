# B11: Full v2 AI-attacker campaign

- **Status:** RESOLVED
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** pending/not assigned
- **Closure commit:** integration commit on `ai-publishability` (the LEDGER entry
  and this record are part of the same integration; self-reference impossible
  by construction)
- **Evidence required:** versioned v2 campaign dataset separate from G2 NXS1 —
  satisfied: `docs/evidence/ai_assurance/v2_remediation_campaign.md` +
  `re-bench/v2-campaign/` (frozen protocol, 76 lanes, staged records,
  `b11_analysis.json`)
- **Notes:** Full 76-lane v2 attacker campaign complete 2026-12-31 on artifact
  sha256 `870eb071f8b7af60de44cd24d06f1787d05f9e9aceb4102a422f080bb03287bd`
  (uniform across all valid records). Headline: zero derived/artifact-broken
  recoveries across the matrix; 1/74 valid-lane exact recovery (provisioned
  control outcome); no new recoverers vs B10 v1. Evidence class: AI-assisted,
  not independent human review. Containment-procedure deviation disclosed in
  the evidence document section 5b (redaction-inventory lag, repaired
  2026-12-31; within-campaign validity uncompromised). Two detector
  false-positive lanes adjudicated by documented provenance note.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`

## Historical record (kept intact)

This record previously read `NOT_RESOLVED` with the note "Authenticated-envelope
redesign not AI-benchmarked". That was accurate until the campaign completed on
2026-12-31; the status transition above reflects the completed campaign, not a
rewriting of that history.
