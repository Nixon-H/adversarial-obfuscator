# Cross-Host VM Migration/Restore Nonce Experiments (AI-assisted)

**Date:** 2026-12-23

**Tooling:** cloud-sandbox QEMU/KVM experiments designed, executed and
analyzed by an AI coding agent. **This is AI-assisted operational evidence,
not independent human review.**

**Machine-readable summary:**
`docs/evidence/ai_assurance/vm_xhost_migration_nonce_summary.json`.

## Result in one paragraph

The earlier live-migration study left cross-host restore explicitly untested.
This experiment migrated a nonce-probe VM's memory/device state to a file on
one cloud host, deliberately continued the source after migration (an
intentional execution fork), transferred the migration file to a **different
physical host**, and restored it there under KVM. Without vmgenid, the
restored clone on the second host emitted **five consecutive byte-identical
32-byte `getrandom(2)` values at the same sequence positions as the continued
source on the first host** (sequences 13–17, 160 bytes of duplicated
randomness), diverging only afterward. With a vmgenid device and an
independently auto-generated fresh restore GUID — identical probe, kernel,
QEMU version, migration mechanics and emission geometry — zero values
overlapped at any position and no restored value appeared anywhere in the
source stream: a complete single-variable controlled comparison.

This is direct cross-host execution-fork nonce-reuse evidence: state captured
on one machine and resumed on another reproduces the same random stream. It
replicates the same-host controlled-fork result across a real host boundary
under a different acceleration path (KVM here versus TCG in the earlier
study).

## Environment

- Source host: Devin cloud sandbox session `d0df6ffce1204f94957fd2ef52e8cfdc`
  (host-1)
- Restore hosts: sessions `d1273f03c82e44068d70a1278864794f` (host-2, plain
  trial) and `1aae6da008c74eedb5f940ab395585a8` (host-3, vmgenid trial);
  independently created cloud sandbox VMs, distinct physical hosts
- Host kernel/QEMU: Linux `6.8.0-1060-aws`, QEMU 6.2.0
  (Debian 1:6.2+dfsg-2ubuntu6.32), Intel Xeon, KVM acceleration (`/dev/kvm`)
- Guest kernel: the hosts' own `/boot/vmlinuz-6.8.0-1060-aws` image, booted
  with `-kernel`/`-initrd` and a static PID-1 probe initramfs
- RAM per VM: 128 MiB; one virtio qcow2 scratch disk (no virtio-rng device)
- Probe behavior: request 32 bytes with `getrandom(2)`; print
  `NONCE <sequence> <64 lowercase hex chars>`; flush; sleep 0.5 s
- Shared probe initramfs: `initramfs.cpio.gz` SHA-256
  `a23bbf04cef02b89819655f289eb67191bd56979bc1a76a878242b9efe27afe6`
  (byte-identical to the earlier same-host studies)

## Method

For each trial:

1. Boot the probe guest on host-1 with a QMP control socket.
2. Wait for eight nonce emissions (sequences 0–7).
3. Issue QMP `migrate` to `exec:gzip -c > migration-state.bin.gz`. The guest
   keeps running during the migration transfer, so the final migrated state
   captures a VM that has advanced several more sequence positions.
4. Verify `query-migrate` = `completed`, then deliberately continue the
   source with QMP `cont` — an intentional execution fork, not normal
   migration practice.
5. Transfer the gzipped migration state (~32.5 MB) and the scratch disk to
   the destination host through an integrity-checked chunked relay
   (per-chunk sizes and final SHA-256 verified; reassembly bit-identical).
6. Boot a fresh QEMU process on the destination with the same machine
   configuration plus `-incoming 'exec:zcat migration-state.bin.gz'`.
7. Compare per-sequence nonce values between the continued source execution
   on host-1 and the restored execution on the destination host.

Machine configuration was identical across source and restore
(`-accel kvm -cpu host -m 128`, same kernel/initramfs images); all three
hosts are the same instance type on one provider, so no cross-platform CPU
compatibility barrier is exercised.

## Trial matrix

| trial | variant | source host | restore host | migration file SHA-256 (gz) |
|---|---|---|---|---|
| A | no vmgenid | host-1 | host-2 | `443c9e12361d8dad8570a473ed2bb3c12164d80c9605ee36727e12d65a4608ee` |
| B | vmgenid `guid=auto` both sides | host-1 | host-3 | `600ac47058a1e6419599c3f8bb7ebf20bf38ed613665084123a029db430a6ae2` |

## Results

### Trial A — no vmgenid, plain cross-host restore

The source emitted sequences 0–18 (migration initiated after sequence 7; the
migrated state captured the guest at approximately sequence 12). The host-2
restore resumed at sequence 13 and emitted sequences 13–21.

| measurement | value |
|---|---|
| overlapping sequence positions | 6 (seq 13–18) |
| **identical (seq, nonce) pairs across hosts** | **5 (seq 13–17)** |
| consecutive identical 32-byte values | 5 (160 bytes) |
| first divergence | seq 18 |
| within-execution duplicate emissions | none |

The five identical pairs (chance probability ~2^-256 per pair):

```
seq 13  df52173bde43f9862a7d568f8e64a5121f86e80cac6ad09b2000da9d78cebd5c
seq 14  be1906973616d843c1a251ba35b938f96e0dfc6706d1146c8551fbdb65385587
seq 15  a1190612bfe5ef95db0cfa2696dc36ba5eed28c1fbb69d419eba17f8416f5291
seq 16  c0017c0ad2e7e58d7859fbe76b345ce1b8e4aa432c72feb4fad737358349cdc3
seq 17  84f47db3d048fa225fad67f4063800bc4febe0851d83a3a498fe6d599cf24011
```

### Trial B — vmgenid, fresh auto GUID on both sides

The vmgenid variant of the same design was executed as the mitigation
control: source on host-1 with `-device vmgenid,guid=auto`, migration file
transferred to host-3 (SHA-256-verified bit-identical), restore process
launched with its own independent `guid=auto`. The source again emitted
sequences 0–18 (migration initiated after sequence 7) and the host-3 restore
resumed at sequence 13, emitting sequences 13–21 — the identical emission
geometry to trial A, so the two trials differ only in the vmgenid
configuration.

| measurement | value |
|---|---|
| overlapping sequence positions | 6 (seq 13–18) |
| **identical (seq, nonce) pairs across hosts** | **0** |
| restore values appearing anywhere in the source stream | 0 |
| within-execution duplicate emissions | none |

Every overlapping position differs and no restored value appears anywhere in
the source stream. The sequence counter itself continues across the fork
(restore resumes at sequence 13 from migrated memory), so guest execution
state was preserved — but the randomness stream is completely decorrelated.
This is the expected vmgenid mitigation signature measured behaviorally: the
fresh generation ID forces a guest CRNG reseed before userspace resumes, so
the cloned memory no longer determines the random outputs. The cross-host
controlled comparison is therefore complete: same probe, same kernel, same
QEMU version, same migration mechanics, same instance type — with vmgenid
absent, 5 consecutive identical cross-host nonce pairs; with a fresh-auto
GUID, zero overlap of any kind. (The restore serial log was fetched before a
cloud-quota interruption took effect; no re-execution was needed.)

| trial-B artifact | SHA-256 |
|---|---|
| migration file (gz) | `600ac47058a1e6419599c3f8bb7ebf20bf38ed613665084123a029db430a6ae2` |
| source serial | `969b0d791404753557f234b2735e1a64c22103188b925135497e5f93788eb13b` |
| restore serial | `edff022ddce90b216a68b72f067ec590c89feedd56ed6bc2c8f8630b9e1e60b1` |

## Interpretation

- Cross-host restore of migrated memory state is an execution fork of the
  guest's randomness state: identical initial `getrandom` outputs on two
  different physical hosts. The same-host controlled-fork finding replicates
  across a real host boundary under KVM.
- Divergence after several emissions is consistent with the guest CRNG
  reseeding from execution-specific entropy (timing/interrupt noise); it is
  not protection. The first cloned outputs — the ones a cloned application
  would use immediately for keys/nonces — are the ones that repeat.
- NXAE2 production envelopes use fresh random 96-bit nonces and the paper's
  collision analysis already treats cloned state as dangerous; no product
  cryptographic redesign is claimed here. This evidence reinforces why the
  documented collision bound assumes independent uniform draws and why that
  assumption fails across snapshot/migration clones without a fresh
  generation ID.
- The migration file transfer path (chunked relay through the orchestrating
  workstation) is experiment infrastructure, not part of the measured system;
  integrity was verified by SHA-256 at each hop.

## Preserved artifacts

Operator-local under `<operator-local>/evidence-xhost-*/`:

- `xhost-t1-serial-source.log` SHA-256 `9ae431f207865a8b04385357bd4dc6558244bc27b264b268fa62038f9f29c964`
- `xhost-t1-serial-restore.log` SHA-256 `256d7319a2cb411830082715f86d33094b67e248e823c47402c4d44689e45d95`
- `xhost-t1-source-meta.json` SHA-256 `f66c00e14a8f09a6d6546f8d4bb8b2a6523e92b5e1a5ae262875cb75dc7de219`
- `xhost-t1-restore-meta.json` SHA-256 `aac278234a2d945dca29e3e3d06af9ecd788823adad8f7e728dd5a9455a4f2fe`
- `xhost-tb-serial-source.log` SHA-256 `969b0d791404753557f234b2735e1a64c22103188b925135497e5f93788eb13b`
- `xhost-tb-serial-restore.log` SHA-256 `edff022ddce90b216a68b72f067ec590c89feedd56ed6bc2c8f8630b9e1e60b1`
- `xhost-tb-mig.gz` SHA-256 `600ac47058a1e6419599c3f8bb7ebf20bf38ed613665084123a029db430a6ae2`

The migration state files themselves (~32.5 MB gz each) remain operator-local
for size; their SHA-256 values are recorded above.

## Limitations

- One completed trial per direction cross-host (transfer cost); the
  statistical weight still comes from the same-host multi-trial studies.
  Within this bounded design both directions are unambiguous: five
  consecutive 256-bit collisions do not occur by chance, and the vmgenid
  control's zero overlap across all overlapping positions — with identical
  emission geometry — is a clean single-variable contrast.
- Same instance type/provider/kernel on all hosts: this is cross-host but not
  heterogeneous-hardware or cross-hypervisor evidence.
- KVM only in this study; TCG only in the earlier ones. No other hypervisor,
  no older kernel, no virtio-rng device, no disk-writing workload.
- The guest kernel is the hosts' own boot kernel image rather than a managed
  distribution boot chain; vmgenid reseed behavior is measured behaviorally,
  not traced in-kernel.
- QEMU 6.2.0 is older than the workstation study's 10.0.13; results are
  consistent across both versions (same reuse phenomenon) but version-specific
  migration behavior is not excluded.
- The deliberate post-migration source continuation is an intentional fork
  control, not normal migration practice; normal completed migration without
  the fork showed no overlap in the earlier study and was not repeated here.
- Independent human reproduction remains absent.

## Disposition

This report strengthens but does not close B14. It replaces the
"no cross-host restore or migration" limitation with a complete bounded
cross-host controlled comparison under KVM: execution-fork nonce reuse
without vmgenid (five consecutive identical pairs) and full mitigation with a
fresh-auto GUID (zero overlap), matching the same-host multi-trial pattern.
B14 remains **PARTIALLY_RESOLVED** because heterogeneous
hardware/hypervisor/kernel evidence, larger cross-host samples, production
workload conditions, and independent human reproduction are still absent.
