# B05: Independent cryptographic review

- **Status:** PARTIALLY_RESOLVED (AI-assisted review only; human review still blocked)
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** AI subagent (independent context) for the AI-assisted pass; human external reviewer pending/not assigned
- **Closure commit:** none (not closed)
- **Evidence required:** signed attributable review report covering listed questions
- **Notes:** Review package prepared (tarball b3bc8c2b...). An independent-context AI subagent reviewed the frozen baseline and produced `docs/evidence/ai_assurance/crypto_review_ai.md` (AI-assisted, explicitly not a human independent review). It found no Critical/High defect in the NXAE2 core and filed F-1..F-9; all were remediated with regression tests except F-4, withdrawn after the RFC 7539 Poly1305 known-answer vector showed the original encoding is correct. A second free OpenCode model lane (Iceman Contributor Free) re-reviewed the remediation diff and found one F-2 opt-in inconsistency for missing-version legacy packs, which was fixed with a cross-path regression test (`docs/evidence/ai_assurance/crypto_fix_review_free_ai.md`). These are AI-assisted reviews only and do not satisfy the external blocker: no human reviewer has been commissioned or signed a report.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
