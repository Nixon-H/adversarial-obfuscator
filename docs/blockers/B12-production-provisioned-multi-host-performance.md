# B12: Production-provisioned multi-host performance

- **Status:** PARTIALLY_RESOLVED
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** AI/Devin cloud sandbox runs (three separate hosts); independent operator benchmark pending
- **Closure commit:** none (not closed)
- **Evidence required:** multi-host (>=3) and full production-provisioned performance results
- **Notes:** Single-host production-provisioned spot check (random release pin + operator seal shard; unsigned manifest, no licence/chain/signing): 10/10 rc=0, median 1.171 s, stdev 0.051 s; artifact 1,249,204 bytes. Three separate Devin cloud sandbox hosts (8 vCPU/31 GiB, AWS kernel 6.8) were then provisioned: the pure-Python NXAE2 open primitive (64 KiB) measured median 0.1169/0.1387/0.1341 s with 34.9/52.7/52.9 MB peak RSS (`docs/evidence/crypto_profile_v2/performance_multihost_primitive.json`). The production-provisioned protected artifact could NOT run there: rc=137 `Self-check error: native enforcement failed to apply`, also as root, because of sandbox container restrictions. Therefore multi-host measurements exist only for the cryptographic primitive, not the full production artifact; a full production-provisioned multi-host benchmark remains open.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
