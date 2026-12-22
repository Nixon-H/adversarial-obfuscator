# B08: Matched unprotected control

- **Status:** PARTIALLY_RESOLVED (AI-assisted bounded pilot only)
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** AI subagent (independent context) for the bounded pilot; full frozen-protocol campaign pending
- **Closure commit:** none (not closed)
- **Evidence required:** frozen protocol + both-arm results and uncertainty intervals
- **Notes:** AI-only bounded pilot recorded in `docs/evidence/ai_assurance/matched_control_pilot.md`. The unprotected source lane recovered `SECRET` and `hidden(3)`. An unbound protected artifact was also recovered, which is the expected client-side ceiling and is retained as an INVALID comparison. A pin+shard-bound native-only artifact (SHA-256 `501eb75b...7127`) returned `null`/`null` from one AI lane (confidence 0.8): key derivation without the withheld pin/shard failed Poly1305 authentication. This is one synthetic target, one lane, static-only, with no uncertainty intervals -- not the Campaign G2 matched-control protocol. The full campaign remains open.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
