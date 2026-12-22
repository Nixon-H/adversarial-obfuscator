# B12: Production-provisioned multi-host performance

- **Status:** PARTIALLY_RESOLVED
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** pending/not assigned
- **Closure commit:** none (not closed)
- **Evidence required:** multi-host (>=3) and full production-provisioned performance results
- **Notes:** Environment check (2026-12-22): only one physical host is available in this session; docker/podman/qemu exist but containers or VMs on one host are not multi-host evidence, and no >=3 host access is provisioned. Single-host production-provisioned (random release pin + operator seal shard; unsigned manifest, no licence/chain/signing) spot check: 10/10 rc=0, median 1.171 s, stdev 0.051 s; artifact 1,249,204 bytes. Multi-host/full-production protocol remains pending.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
