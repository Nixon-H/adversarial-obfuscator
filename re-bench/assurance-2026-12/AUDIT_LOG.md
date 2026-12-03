# Security Assurance Programme — Audit Log (2026-12 round)

## Phase 1: Establishment

- Starting SHA: `8cf98632f9574e702708c840b4e1439a49475e15` (master)
- Worktree: `/home/nixon/absmax-scratch/master-wt` (authoritative edit tree, clean at start)
- Remote: gitlab.com/tempt5249/adversarial-obfuscator.git
- Prior state: exhaustive audit remediation already pushed through `8cf98632` in preceding sessions
  (archive quarantine, vocabulary purge, dependency/build correctness, signing-order, exclusion machinery)
- Scratch worktrees present: depsval-wt, cifix/wt, cifix/wt-ci (prunable detached); Projects/ checkout diverged, untouched
- Evidence preservation: no destructive git ops; benchmark artifacts under re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/ immutable

## Programme scope this round

Fresh blackbox + whitebox + TOTP/contract/DLL scenario-matrix campaign against maximum-security
artifacts built from this SHA, per operator directive. External model lanes per AGENTS.md
authorization (opencode-go/deepseek-v4.1-flash primary; tokenharbor fallbacks).
