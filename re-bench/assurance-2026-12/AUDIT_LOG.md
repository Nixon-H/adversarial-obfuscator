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

## Round 2 continuation (same day, operator-directed)

- py-spy installed by operator; F1 root-caused from live evidence: recursive LZMA in
  recursive_package, not deadlock. Report updated, pushed de10152f.
- F2 resolved as measurement artifact: 3/3 wrong-shard runs fail closed rc=137 in
  5.2-6.5s. Matrix timeout had been concurrent-build CPU contention. Pushed 95222359.
- F3 remediated: licensing.verify() names wrong-type keys precisely; regression test
  in tests/test_licensing.py (21/21 pass). Pushed 43c95ab0.
- External lanes opened per operator direction: openkodo.dev direct, user-owned key at
  ~/.config/openkodo/key (0600, never printed/committed). Endpoint verified live:
  29 models; deepseek-v4.1-flash-economy + deepseek-v4.1-flash-1017 confirmed present.
  Harness notes: WAF blocks urllib default UA (opencode-benchmark/1.0 accepted);
  gateway intermittently 502s large payloads (retry-with-backoff added); flash models
  are reasoning-first and need large token budgets to reach final content.
- GitHub reachable again; CI matrices in the rapid-push supersession cycle, latest
  queued at 43c95ab0.
