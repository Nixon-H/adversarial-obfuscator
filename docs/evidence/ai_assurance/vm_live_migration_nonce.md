# Live-network VM Migration Nonce Experiments (AI-assisted)

**Date:** 2026-12-22

**Tooling:** local QEMU experiments designed, executed and analyzed by an AI
coding agent. **This is AI-assisted operational evidence, not independent
human review.**

**Machine-readable summary:**
`docs/evidence/ai_assurance/vm_live_migration_nonce_summary.json`.

## Result in one paragraph

This experiment closes part of the gap left by the earlier migration-file
study: the migration destination was a real, concurrently running QEMU process
and the source was live-migrated over loopback TCP. Normal live migration
behaved as exact-state migration in all nine trials: after migration there
were no overlapping sequence positions and no duplicated random values while
the source remained in QEMU's paused `postmigrate` state. That normal result
is expected and is **not** clone-safety evidence.

The decisive measurement is the deliberate control performed afterward: the
paused source was explicitly resumed with QMP `cont`, intentionally turning
the migration into an execution fork. Under that controlled fork:

- **no vmgenid device:** 3/3 trials repeated three or four consecutive
  32-byte `getrandom(2)` outputs;
- **vmgenid present but the same fixed GUID on source and destination:**
  3/3 trials repeated three or four consecutive outputs;
- **vmgenid with an independently auto-generated fresh destination GUID:**
  0/3 trials repeated any output in any of the nine forked source emissions
  per trial.

The fixed-GUID condition is the causal control: merely attaching a vmgenid
device did not help when the generation ID itself was not fresh. Conversely,
a fresh destination GUID was associated with complete divergence in these
three bounded trials. This is behavioral/QMP evidence only; the in-kernel
reseed path was not traced.

## Environment and probe

- Host/guest kernel image: `/boot/vmlinuz-7.3.4+deb13-amd64`
- QEMU: `10.0.13 (Debian 1:10.0.13+ds-0+deb13u1)`
- Acceleration: TCG; `/dev/kvm` absent
- RAM per VM: 512 MiB
- Guest userland: static PID-1 C probe in a custom initramfs; no virtio-rng
  device and no disk device
- Probe behavior: request 32 bytes with `getrandom(2)`; print
  `NONCE <sequence> <64 lowercase hex chars>`; flush; sleep 0.5 s
- Shared probe inputs:
  - `probe.c` SHA-256 `8878f605dbb618908daeed82f9c16ab01c74b936ba097c8fa88838fedb886ab4`
  - `initramfs.cpio.gz` SHA-256 `a23bbf04cef02b89819655f289eb67191bd56979bc1a76a878242b9efe27afe6`

## Method

For each trial:

1. Start a destination QEMU process with `-incoming tcp:127.0.0.1:<port>`.
   It remains in `inmigrate` while waiting.
2. Start a source QEMU process and wait for eight nonce emissions.
3. Issue QMP `migrate` on the source to the destination TCP URI.
4. Poll QMP `query-migrate` until `completed`.
5. Keep the source paused in `postmigrate` and collect several destination
   emissions. This is the normal live-migration phase.
6. Deliberately send QMP `cont` to the paused source. This is an intentional
   execution-fork/clone control, not normal migration operation.
7. Compare all source/destination sequence/random pairs.

The migration stream was live TCP and was not written to a migration-state
file. The source and destination were separate QEMU processes on the same
host. Loopback TCP exercises QEMU's live migration path but does **not**
test cross-host kernel, storage, clock, or network behavior.

In the fixed-GUID trials both processes were launched with the same explicit
GUID (a distinct test GUID per trial). In the auto-GUID trials both commands
used `guid=auto`; because QEMU generates the value when each process starts,
the waiting destination already had a GUID different from the source before
migration. Therefore these trials do not show that QEMU re-randomizes a GUID
at migration time. They show the effect of activating a destination that was
launched with a fresh GUID. QEMU's vmgenid documentation states that the
GUID is a command-line property and intentionally cannot be changed through
QMP/HMP once QEMU is running, so correct management-layer configuration is
essential.

## Results

### Normal post-migration phase (source remains paused)

| Condition | Trials | Trials with overlapping sequence positions | Trials with any random-value overlap |
|---|---:|---:|---:|
| no vmgenid | 3 | 0 | 0 |
| vmgenid, same fixed GUID | 3 | 0 | 0 |
| vmgenid, fresh auto destination GUID | 3 | 0 | 0 |

This is the expected exact-state behavior of completed live migration: the
destination continued after the final migrated state rather than replaying
sequence numbers already emitted by the source. It should not be cited as
evidence that cloning is safe.

### Deliberate post-migration execution fork

| Condition | Trials | Forked source emissions per trial | Trials with reuse | Identical replayed values |
|---|---:|---:|---:|---|
| no vmgenid | 3 | 9 | 3/3 | 4, 3, 4 |
| vmgenid, same fixed GUID | 3 | 9 | 3/3 | 3, 4, 4 |
| vmgenid, fresh auto destination GUID | 3 | 9 | 0/3 | 0, 0, 0 |

In every unmitigated or fixed-GUID trial the forked source resumed at
sequence 9 and repeated the destination's values for sequences 9--11 or
9--12 before diverging. In every fresh-auto-GUID trial the same sequence
numbers were emitted by the forked source, but every random value differed
from the destination's value at that sequence.

## Interpretation and operational guidance

- The normal live-migration phase is not the dangerous case in this bounded
  setup. The danger appears when a migration/restore operation is turned
  into two executions of the same memory state, whether by snapshot restore,
  cloning, or an erroneous/adversarial post-migration resume.
- A fresh VM generation ID was sufficient to prevent the measured initial
  random-stream duplication in all three auto-GUID fork trials. This is
  bounded mitigation evidence only.
- Device presence alone is not enough. When source and destination were
  launched with the same fixed GUID, all three fork trials reused random
  values even though vmgenid was present.
- Operators that permit snapshotting, cloning, or migration-to-clone
  workflows should ensure their management stack assigns a fresh generation
  ID to the destination/restore instance before guest execution resumes.
  Merely copying a VM definition with the same GUID is not protection.
- NXAE2 production envelopes use fresh random 96-bit nonces. These results
  reinforce why random nonce generation is documented as collision-bounded
  and why cloned key material or deterministic seeds are dangerous in clone
  scenarios. No product cryptographic redesign is claimed here.

## Preserved operator-local artifacts

Raw artifacts are operator-local under
`<operator-local>/vm-live-migration-nonce/`. They are small compared with the
earlier memory-state migration files because the live TCP stream was not
stored. Preserved artifacts include the driver, event log, QMP transcript,
source/destination serial logs, analysis JSON and hash manifest for each
trial. Full per-file SHA-256/size records are in
`vm_live_migration_nonce_summary.json`.

Driver caveat: the first auto/no-vmgenid trials used driver SHA-256
`8c88207bfef5ccda077ddfb2d7f038a8d94e46d99e7ff7bc748ffa508db3c835`; the
remaining trials used a minor instrumentation extension that records the
GUID mode and permits a fixed GUID, SHA-256
`5161f4d7bedb399824e15cc67d87838a1fc657a370fe29c0f3a74ccfe2eec20c`.
The migration/comparison logic is the same. After finalization, the hash
manifests were corrected because the driver initially hashed
`experiment_events.log` before appending its final analysis line; all
recorded hashes/sizes now match the preserved files.

## Limitations

- Same host only. This is real live-network migration over loopback TCP, but
  it is not cross-host restore or migration evidence.
- TCG only; no KVM, no other hypervisor, no older kernel, no virtio-rng
  device, and no disk-writing workload.
- Small sample: three trials per condition.
- The auto-GUID trials do not prove migration-time re-randomization by QEMU;
  the destination process was already launched with a fresh independent GUID.
- The in-kernel vmgenid reseed path was not traced. Non-repetition plus QMP
  GUID state is behavioral evidence.
- The controlled post-`postmigrate` fork is intentional stress evidence, not
  normal migration practice.
- Cross-host restore/live migration, external disk state, production workload
  noise, other hypervisors, older kernels and independent human reproduction
  remain open.

## Disposition

This report strengthens but does not close B14. It replaces the earlier
"no concurrent migration destination/no live network migration" limitation
with bounded same-host live-network evidence and a causal fixed-GUID control.
B14 remains **PARTIALLY_RESOLVED** because cross-host and heterogeneous
hypervisor/kernel evidence and independent human reproduction are still
absent.
