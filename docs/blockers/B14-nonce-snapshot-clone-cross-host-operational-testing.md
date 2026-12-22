# B14: Nonce snapshot/clone/cross-host operational testing

- **Status:** PARTIALLY_RESOLVED (local VM snapshot/restore tested; cross-host/live migration open)
- **Owner:** external/research owner (pending assignment)
- **Reviewer:** Devin CLI (`swe-2-1` free model) autonomous QEMU experiment; operator workstation snapshot
- **Closure commit:** none (not closed)
- **Evidence required:** operational test report and documented guarantees
- **Notes:** A real QEMU VM snapshot/restore experiment was run locally with a custom initramfs probe: `savevm snap1` then `loadvm snap1` replayed the probe's in-memory sequence numbers 11--16, proving the restore, while all 23 captured `getrandom(2)` values were unique. **No nonce reuse was observed in this run.** Report: `docs/evidence/ai_assurance/vm_snapshot_nonce_test.md`. Limitations: one run, TCG only (no KVM), modern host kernel, immediate in-process restore; live migration, external snapshots, cross-host restore and older/differently configured kernels remain untested. A CRIU attempt on a cloud host installed CRIU and dumped a process successfully, but restore segfaulted; CRIU also does not snapshot kernel RNG state, so it is not a substitute for VM snapshots. Cross-host nonce testing remains open.
- **Baseline:** `9a94091688616cdcf9b2198febc31a20c2d82e33` / tag `audit-baseline-2026-12-22`
