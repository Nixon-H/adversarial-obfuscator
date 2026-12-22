# B13: Expanded memory forensics

- **Status:** PARTIALLY_RESOLVED
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** pending/not assigned
- **Closure commit:** none (not closed)
- **Evidence required:** allocator/transformed-fragment and multi-host production memory sweep
- **Notes:** Expanded 8-byte partial-fragment scan on 15 existing captures (no extra partial-only hits) and 3-point production-provisioned pin+shard spot check (root/purpose present 0.35/0.45 s, absent marker). Allocator/transformed-copy/multi-host scans remain pending.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
