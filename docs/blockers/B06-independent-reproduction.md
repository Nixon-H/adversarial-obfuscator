# B06: Independent reproduction

- **Status:** PARTIALLY_RESOLVED
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** AI subagents (independent context, including a free OpenCode model lane); human external reviewer pending
- **Closure commit:** none (not closed)
- **Evidence required:** AI-assisted clean-worktree report plus independent human/third-party report and discrepancy log
- **Notes:** AI-assisted independent-context clean-worktree reproduction completed at the baseline: `reproduce.py` PASS, `scoring_verifier.py` PASS, hidden-vector demo PASS, 164 focused tests passed (`docs/evidence/ai_assurance/independent_reproduction_ai.md`). A second free-model AI lane reproduced HEAD `98ae0199` in a clean detached worktree: SHA256SUMS 54/54, `reproduce.py` PASS, `scoring_verifier.py` PASS, hidden-vector demo PASS (10/10), 170 focused tests passed (`docs/evidence/ai_assurance/independent_reproduction_free_ai.md`). Human external reproduction remains pending.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
