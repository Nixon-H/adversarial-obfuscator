# B14: Nonce snapshot/clone/cross-host operational testing

- **Status:** NOT_RESOLVED
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** pending/not assigned
- **Closure commit:** none (not closed)
- **Evidence required:** operational test report and documented guarantees
- **Notes:** Multiprocess/fork/local ledger tests only; snapshots/clones/shared filesystems not tested. Environment check (2026-12-22): CRIU is installed but `criu check` reports it needs CAP_SYS_ADMIN or CAP_CHECKPOINT_RESTORE; `sudo -n` fails (password required, agent cannot supply it), and no accessible VM images exist for snapshot/clone testing. Blocked pending operator capability or a provided snapshot environment.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
