# Extended VM Snapshot/Migration Nonce Experiments (AI-assisted)

**Date:** 2026-12-22

**Tooling:** local QEMU experiments designed, executed and analyzed by an AI
coding agent. **This is AI-assisted operational evidence, not independent
human review.**

**Machine-readable summary:**
`docs/evidence/ai_assurance/vm_snapshot_nonce_extended_summary.json`.

## Result in one paragraph

The earlier single internal-qcow2-snapshot run (`vm_snapshot_nonce_test.md`)
did **not** generalize. In five of five same-host external memory-state
migration-file restore trials, the restored VM and the source VM emitted the
same 32-byte `getrandom(2)` outputs for the first three to four replayed
sequence positions and then diverged. In the long trial, positions 9, 10, 11
and 12 matched exactly while positions 13--18 differed. Because the matches
extend beyond the first replayed emission, they cannot be explained as one
in-flight serial write being completed again; they are direct evidence that,
in this exact QEMU/TCG/Linux configuration, restoring the same VM memory
state can duplicate a short initial slice of the guest kernel random stream.

This is not a universal measurement of every hypervisor/kernel pair, and it
does not show cross-host reuse. It does mean that VM snapshot/restore RNG
duplication is no longer merely a theoretical untested risk for this project:
one realistic local memory-state restore path produced repeated randomness in
every trial performed. A follow-up mitigation measurement is equally
important: when the same migration-file experiment was run with QEMU's
`-device vmgenid,guid=auto`, four of four trials showed no repeated random
values; in the three GUID-logged repetitions QMP confirmed that the restore
instance had a fresh generation ID. That is bounded mitigation evidence, not
a universal guarantee, because the protection depends on correct hypervisor
and guest support/configuration.

## Why the first report appeared negative

The original report accurately described its single run: 23 captured random
values were unique after `savevm snap1`/`loadvm snap1`. That was one sample,
not a guarantee. The extended runs show two different behaviors:

1. **Internal qcow2 snapshot (`savevm`/`loadvm`)**: three additional repeats
   each emitted sequence numbers 11--16 twice. Sequence 11's random value was
   identical across the replay in all three repeats; sequences 12--16
   differed. This is a weaker signal than the migration-file runs because only
   the first replayed position repeated, but it means the original "all
   unique" outcome is not stable enough to rely on as evidence of safety.
2. **External memory-state migration file (`migrate exec:cat` plus
   `-incoming exec:cat`)**: five of five trials repeated three or four
   consecutive random outputs. Repetition at positions after the first
   replayed emission is the decisive evidence: those later outputs are fresh
   post-restore executions of the loop, not one serial line replayed from an
   output buffer.

The correct interpretation is therefore not "internal snapshots are safe" or
"all snapshots always reuse nonces." It is narrower and more useful: **at
least one same-host VM memory-state restore path did duplicate initial
post-restore `getrandom` outputs in this environment, and the single negative
internal-snapshot sample must not be cited as a safety result.**

## Environment

- Host: `Linux nixon 7.3.4+deb13-amd64 #1 SMP PREEMPT_DYNAMIC Debian
  7.3.4-1~bpo13+1 (2026-11-15) x86_64 GNU/Linux`
- Guest kernel image: `/boot/vmlinuz-7.3.4+deb13-amd64`
- QEMU/qemu-img: `10.0.13 (Debian 1:10.0.13+ds-0+deb13u1)`
- Acceleration: TCG; `/dev/kvm` absent
- RAM: 512 MiB
- Guest userland: static PID-1 C probe in a custom initramfs; no virtio-rng
  device was configured
- Probe behavior: loop forever; request 32 bytes with `getrandom(2)`; print
  `NONCE <sequence> <64 lowercase hex chars>`; flush; sleep 0.5 s
- Shared probe inputs across all runs:
  - `probe.c` SHA-256 `8878f605dbb618908daeed82f9c16ab01c74b936ba097c8fa88838fedb886ab4`
  - `initramfs.cpio.gz` SHA-256 `a23bbf04cef02b89819655f289eb67191bd56979bc1a76a878242b9efe27afe6`

## External memory-state migration-file method

The migration experiment used QMP rather than the HMP internal-snapshot
commands:

1. Boot the probe VM with a blank qcow2 virtio disk and serial output directed
   to `serial-primary.log`.
2. Wait until eight nonce lines have been emitted.
3. Issue QMP `migrate` with URI `exec:cat > migration-state.bin`.
4. Poll QMP `query-migrate` until status `completed`.
5. Resume the source VM if QEMU leaves it in `postmigrate`, let it continue
   for several seconds, then quit it.
6. Copy the blank qcow2 disk for the restore instance. The probe never mounts
   or writes the disk, so this experiment tests memory/device-state restore,
   not disk-snapshot consistency.
7. Start a second QEMU process with the same machine arguments plus
   `-incoming exec:cat migration-state.bin`, serial output directed to
   `serial-restore.log`.
8. Compare the primary and restored sequence/random pairs.

The exact driver is preserved operator-locally in each trial directory. For
the normal-length trials its SHA-256 is
`5e1af9bfd79de9d05811302889fc674e3df03419edcb8aa48759d34389f47b87`; the long
trial used the same driver with longer post-migration capture windows
(SHA-256 `85c1d3754edebbc1b49a8ca19a2f7f7077e13ef0fc94a1210ccff95f3d6c4078`).

## External migration-file results

| Trial | Primary emissions | Restore emissions | Shared replayed sequences | Identical random values at sequences | Multi-draw reuse? |
|---|---:|---:|---:|---|---|
| initial | 15 | 7 | 9--14 | 9, 10, 11, 12 | yes |
| repeat 1 | 15 | 7 | 9--14 | 9, 10, 11 | yes |
| repeat 2 | 15 | 7 | 9--14 | 9, 10, 11, 12 | yes |
| repeat 3 | 15 | 7 | 9--14 | 9, 10, 11, 12 | yes |
| repeat 4 (long) | 19 | 12 | 9--18 | 9, 10, 11, 12 | yes |

The sequence counter is ordinary guest memory. Its exact replay in both the
primary and restored logs is positive evidence that the restore worked. In
the long trial, the primary and restore values for positions 9--12 were
byte-identical, while positions 13--18 were all different. Thus the reused
slice was about four consecutive 32-byte outputs, approximately the first two
seconds of post-restore probe output in this configuration, after which
kernel entropy/state divergence was observed.

Example from the initial trial:

| sequence | source VM after migration | restored VM | identical? |
|---:|:---|:---|:---:|
| 9 | `a65151b9ab4479166392fea9becca09dc3440d3cad1b7b5b8445a5b82ef2f395` | `a65151b9ab4479166392fea9becca09dc3440d3cad1b7b5b8445a5b82ef2f395` | yes |
| 10 | `8573455f636d5223f1932215c6be2ef7e6298a03e506bd0290a74ebd9373175d` | `8573455f636d5223f1932215c6be2ef7e6298a03e506bd0290a74ebd9373175d` | yes |
| 11 | `5b7cd800c86764d3f85554c05c75cf2a6ab10acd6b025f88d9a0c2328557c84c` | `5b7cd800c86764d3f85554c05c75cf2a6ab10acd6b025f88d9a0c2328557c84c` | yes |
| 12 | `6dd70e4a007acef4f95e71530f6ae0d8e1f5eb9157c0b65184ccf524a87dcee2` | `6dd70e4a007acef4f95e71530f6ae0d8e1f5eb9157c0b65184ccf524a87dcee2` | yes |
| 13 | `383a7fb075a1a5377aed6339d4ede95f72d22a347db464aded952762c90e69d9` | `33ba7dc0965a01bd236bc31f258a0186da0440b930c1671d06ea6335cdec31cb` | no |
| 14 | `b79a8201658aea7464e616cb2fda21b2e36b5d638f40b4999aa73b2e72eaf635` | `c47baebc9b6257ebccdf6bd7547d838e17525ec25475eb6060669f1525bce529` | no |

## VM generation ID mitigation measurement

Linux has VM Generation ID support that reseeds the kernel random driver when
the hypervisor supplies a fresh generation ID after a VM fork/restore. QEMU
exposes this as `-device vmgenid,guid=auto`; the management layer must ensure
that the restored instance receives a fresh ID. The migration-file experiment
was therefore repeated with that device enabled on both source and restore
instances.

| Trial | Shared replayed sequences | Identical random values | Restore GUID fresh? | Reuse observed? |
|---|---|---|---|---|
| preliminary vmgenid run | 9--18 | none | not logged in this first run | no |
| vmgenid repeat a | 9--18 | none | yes (`87101b31...` → `84c83b66...`) | no |
| vmgenid repeat b | 9--18 | none | yes (`71b2fa16...` → `6d801d46...`) | no |
| vmgenid repeat c | 9--18 | none | yes (`ac74fff0...` → `620997c8...`) | no |

In each GUID-logged repeat, the source generation ID was unchanged across the
migration on the source instance, while the independently started restore
instance reported a different auto-generated GUID. Sequence-number replay
still proved that the memory state was restored. No random value repeated
anywhere across the 31 primary+restore probe outputs in any repeat. The
vmgenid driver hash for the three logged repeats is
`9d20392b8f62c95fe3b74984dc3152db8d750873d5f6d6c59d359541b487ee64`; raw
artifact hashes are in the machine-readable summary.

This does not prove that vmgenid makes snapshot cloning universally safe. It
is a positive mitigation signal for this exact kernel/QEMU/configuration and
it identifies an operational requirement: production operators that snapshot
or clone Linux VMs should enable hypervisor generation-ID support and ensure
their management stack actually assigns a fresh ID on restore. If the device
is absent, not exposed to the guest, or the management stack reuses the same
GUID, the unmitigated reuse result above applies.

## Internal qcow2 snapshot repeats

Three fresh repetitions of the original `savevm snap1`/`loadvm snap1`
experiment were run with the same probe and driver. All three replayed
sequence numbers 11--16. In all three, sequence 11's random value repeated
exactly and sequences 12--16 differed:

| Trial | Emissions | Repeated sequences | Identical repeated sequences | Serial log SHA-256 |
|---|---:|---|---|---|
| internal repeat 1 | 23 | 11--16 | 11 | `d93df0640b1274998c07c0fc32294b91e9b48e761dd2662857d68d2f575a6d05` |
| internal repeat 2 | 23 | 11--16 | 11 | `19da2733e7352298ae0baa90cab17b29591b93f7a231d16fd4ca76925963f24e` |
| internal repeat 3 | 23 | 11--16 | 11 | `bd87614477c66cf19497ca218b3eb85b8781962ab8ebecfe7b275dfb7a13b810` |

These repeats neither prove a universal internal-snapshot reuse property nor
restore confidence in the original negative sample. They are consistent with
the broader operational conclusion: early post-restore random outputs may
repeat, and the exact behavior depends on the snapshot/migration mechanism
and timing. The external migration-file trials are the decisive evidence
because they show repetition over multiple sequential draws.

## Preserved operator-local artifacts

Raw artifacts are intentionally outside the repository because they include
complete VM memory-state files. They contain no project secrets, but they are
large and unnecessary for the paper bundle. Derived hashes are in
`vm_snapshot_nonce_extended_summary.json`.

- Initial external trial: `<operator-local>/vm-migration-nonce-20261222`
- External repeats: `<operator-local>/vm-migration-nonce-repeats/trial1`
  through `trial3`, plus `trial4-long`
- vmgenid runs: `<operator-local>/vm-migration-nonce-repeats/trial5-vmgenid`
  and `<operator-local>/vm-migration-nonce-repeats/vmgenid-a` through
  `vmgenid-c`
- Internal repeats: `<operator-local>/vm-internal-snapshot-repeats/trial1`
  through `trial3`

Representative evidence hashes:

| Artifact | SHA-256 |
|---|---|
| external initial `migration-state.bin` (106,846,538 bytes) | `9aa73b4cca647d9e99099903dd734bebd616a15ddd58defb504b118857b4413f` |
| external initial `serial-primary.log` | `b7f47a112242172c2faf89ef06c05cfaa985b7cc669186963902f66efb74d35a` |
| external initial `serial-restore.log` | `8486138970f0238b3e7146d7af9ad5cef88f1dbfef8ea936f5b2d247126b79e4` |
| external long `migration-state.bin` (106,871,288 bytes) | `bdb48b7b1a5aef8d471d0e2e789a0fa0b2685c539bebef85162f5d9a08567242` |
| external long `serial-primary.log` | `25eaef597ac06d4d9e4d5c8c6f81d3f9c9e2b36fcd28e26581a4739c23ff9c7d` |
| external long `serial-restore.log` | `3e8a93c1aac3a57106943136a1cc60e22fe171c342c9118e80c2d0a2d2a2575b` |
| internal repeat 1 `state.qcow2` | `8c6c2cb57bbe81220907bf2c2828e78a27fc5667e8f2edc83e5cbd63bec8624b` |
| internal repeat 2 `state.qcow2` | `69532267d9ef5a25f79fbe0ff4a4252ba77b733dd1e202987999559ecc22c5c3` |
| internal repeat 3 `state.qcow2` | `f149a3c9630901b67f4d37f2dc68494b5f1c70060aa46c2cdb0fe063bcf0a96e` |

## Security interpretation for NXAE2/nonces

- NXAE2 production envelopes use fresh random 96-bit nonces. Random generation
  was already documented as a collision-bound mechanism, not a uniqueness
  guarantee. This experiment adds an operational failure mode: two executions
  resumed from the same memory-state image can initially draw the same OS
  random bytes.
- The measured risk is especially relevant when a VM is snapshotted/cloned
  and then performs the same key encapsulation/build operation under a key
  that is also duplicated or deterministic. If both key and nonce inputs are
  duplicated, ChaCha20-Poly1305 key+nonce reuse becomes possible.
- Fresh unseeded per-build keys still limit the impact because key reuse is
  not automatic merely from nonce-source duplication. Deterministic seeds,
  cloned key material, or stateful build operators are the dangerous
  combinations.
- Time/hostname/process jitter can be mixed into nonces only as
  defense-in-depth; it is not a proof of uniqueness across simultaneous
  clones. A cross-host/stateful nonce ledger or a reviewed deterministic
  nonce construction remains the robust design direction. No such product
  change is claimed here.
- The measured vmgenid improvement is operational, not a cryptographic
  redesign: it depends on hypervisor support, guest kernel support, and the
  management layer assigning a fresh generation ID on every restore/clone.
  The project artifact cannot force those host-level settings. Operators that
  permit snapshotting should treat generation-ID configuration as part of
  deployment hardening.

## Evidence-integrity check

After the event logs were finalized, every file hash/size recorded in the
machine-readable summary was rechecked against the operator-local trial trees:
108 artifact files across the five unmitigated external trials, four vmgenid
trials and three internal repeats matched with zero hash/size errors, and the
trial-level reuse/GUID counts matched the summary. The raw migration-state
files remain operator-local and are not committed.

## Limitations

- This migration-file study is same host only and used save/restore through
  a migration-state file rather than a concurrently running network
  destination. It does not provide cross-host restore, live network
  migration, KVM, external disk-writing workload, older-kernel, virtio-rng,
  or non-QEMU/TCG evidence. The same-host loopback live-network
  migration/fork gap is addressed separately in
  `vm_live_migration_nonce.md`; cross-host and heterogeneous coverage remains
  open.
- Five unmitigated external trials, four vmgenid-enabled external trials, and
  three internal repeats are still small samples.
- The vmgenid trials did not trace the in-kernel reseed path; they establish
  behavioral non-repetition together with QMP evidence that the restore GUID
  differed. They do not prove correct behavior for other management stacks,
  hypervisors, older kernels, or configurations that reuse a GUID.
- The disk was blank and unused. The experiment evaluates memory/device-state
  restore and the guest kernel random stream, not consistent external disk
  snapshots.
- The exact Linux random driver reseed path was not traced in the unmitigated
  runs either. The measurement is behavioral: identical emitted outputs, not
  kernel-internal proof of why divergence occurred after several draws.
- No claim is made that every snapshot mechanism reuses randomness. The
  correct bounded claim is that this memory-state migration-file restore path
  did so in every trial run here.
- AI-assisted experiment; no independent human operator has reproduced it.

## Disposition

B14 remains **PARTIALLY_RESOLVED**, not closed: cross-host migration and
broader configuration coverage are still missing. A separate same-host
loopback live-network migration/fork study (`vm_live_migration_nonce.md`)
adds concurrent-destination evidence but does not close the cross-host gap.
However, the ledger and
paper must no longer describe the evidence as a single negative snapshot
result. The current operational evidence is positive for bounded same-host
memory-state restore reuse when generation-ID support is absent, and positive
for the bounded effectiveness of vmgenid-style reseeding when a fresh
generation ID is actually supplied.
