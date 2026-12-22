# B07: Independent lane/validity adjudication

- **Status:** PARTIALLY_RESOLVED
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** AI subagents (blinded independent context, including a free OpenCode model lane); human external adjudicator pending
- **Closure commit:** none (not closed)
- **Evidence required:** AI-assisted adjudication JSON/report plus independent human adjudication and disagreement table
- **Notes:** AI-assisted blinded adjudication completed: Policy A/B aggregate counts and 14 per-lane fields matched with 0 disagreements; 3 timeout `exclusion_reasons` wording differences and 2 depth override differences documented; Policy C `observed_execution_attempt` not independently computable from the blinded bundle. A second free-model adjudicator (Iceman Contributor Free) independently re-derived A/B from the same four blinded inputs: all aggregate counts matched (A 48 scorable/33 source-free; B 65/45), 0 semantic per-lane disagreements across the compared validity/scoring fields, 62 null-vs-empty-string representation differences, and 2 documented depth overrides plus 1 ambiguous contaminated-secret case; Policy C again not computable. Reports: `docs/evidence/ai_assurance/independent_adjudication_ai.{md,json}` and `independent_adjudication_free_ai.{md,json}`. Human external adjudication remains pending.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
