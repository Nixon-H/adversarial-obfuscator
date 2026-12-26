# External / Research Blocker Ledger

Baseline: `9a94091688616cdcf9b2198febc31a20c2d82e33` (tag `audit-baseline-2026-12-22`).

This ledger is maintained separately from the frozen baseline (carried on the
audit/publishability branches) so the baseline commit and review package remain
immutable. Status values:

- `RESOLVED` — required evidence exists and acceptance criteria pass.
- `PARTIALLY_RESOLVED` — some criteria pass, others remain.
- `BLOCKED_EXTERNAL` — waiting for a reviewer, provider, or infrastructure.
- `NOT_RESOLVED` — work not completed or evidence insufficient.

`BLOCKED_EXTERNAL` is never converted to `RESOLVED` merely because a limitation
is disclosed in the paper. Each entry records owner, evidence required, status,
reviewer, notes, and closure commit in `LEDGER.json`. Individual blocker records
are in the `B*.md` files.

Baseline verification: tag resolves to `9a940916`; `master` and
`crypto-profile-v2` remain at `9a940916`; package tarball SHA-256
`b3bc8c2b0c747af96cba751e3079bac07259d56b0341bb5bf9ba8233bc65932b`
(22 manifest files verified; runtime snapshot matches frozen implementation).
