# Multi-host production-provisioned measurement (AI-assisted)

**Date:** 2026-12-23
**Machine-readable evidence:** `performance_multihost_production.json` (same directory)
**Status class:** AI-assisted operational evidence. Not independent human review, not third-party validation, not the full production benchmark.

## What this is

The first successful **multi-host execution measurement of the complete
production-provisioned protected artifact**. Earlier multi-host evidence
covered only the pure-Python cryptographic primitive because the protected
artifact failed closed in the cloud sandboxes. On 2026-12-23 that failure was
root-caused to a Python-runtime mismatch — **not** a sandbox capability
restriction (see the correction section below) — and the full artifact now
runs in the sandboxes.

Configuration under measurement (all gates simultaneously active):

- signed artifact + signed build manifest (hash/signature verification passed)
- licence token with key material, `key_version`, nonce
- ERC-721 chain gate over loopback JSON-RPC against a deterministic local
  py-evm/eth-tester EVM (chain id 131277322940537; same contract and customer
  addresses reproduced on every host; no public-chain or production RPC)
- release pin (64-hex, out-of-band anchor)
- operator seal shard + operator table shard
- artifact-local TOTP gate (fresh code generated per run)
- `--package native-only` — no Python fallback path exists

Artifact: 593,763 bytes, SHA-256
`ff7965b1a9d08697ea946abbeeedd517458a92f4aba0366988a06bdd7538cebe`.
Licence validity window 12 h from build; all measurements completed inside
the window. Secrets are synthetic throwaway measurement values.

## Hosts

Three separately created Devin cloud sandbox sessions (distinct hosts;
8 vCPU Intel Xeon, ~32 GiB, AWS kernel 6.8.0-1060-aws, Ubuntu 22.04 lineage).
The artifact executes under python-build-standalone CPython 3.13.18
(sha256-pinned download, verified on each host).

## Timing results (correct provisioning, 30 runs per host)

| host | successes | median | stdev | min | max |
|------|-----------|--------|-------|-----|-----|
| host-1 | 30/30 | 0.6522 s | 0.081 s | 0.575 s | 0.932 s |
| host-2 | 30/30 | 0.6513 s | 0.077 s | 0.560 s | 0.929 s |
| host-3 | 30/30 | 0.7183 s | 0.090 s | 0.614 s | 1.013 s |

Operator-workstation build-time smoke baseline for the same artifact:
median 0.579 s over 5 samples. Cloud medians are 12-24% above the workstation
baseline, plausible for shared vCPU hosts with a loopback RPC in the critical
path. Every correct-provisioning run exited rc=0 and printed the payload
marker.

## Negative controls (per host; bit-identical results across all three hosts)

| control | rc | payload executed |
|---|---|---|
| correct provisioning (harness self-check) | 0 | yes |
| missing licence | 78 | no |
| missing release pin | 137 | no |
| wrong release pin | 137 | no |
| missing seal shard | 78 | no |
| missing table shard | 78 | no |
| missing TOTP code | 137 | no |
| wrong TOTP code | 137 | no |

The controls file is byte-identical across hosts (same SHA-256): every gate
fails closed on every host. (Measurement-harness note: an initial version of
the per-host driver re-merged the base environment over the mutated one and
silently re-added popped secrets, producing invalid `missing_*` rows. The
driver was corrected to pass the exact mutated environment, the controls were
re-measured, and only the corrected rows are evidence. This harness bug never
affected the artifact, the timing runs, or the memory captures.)

## Memory-forensics replication across hosts

Three freeze captures per host (pre-execution ≈0.35 s, pre-execution ≈0.45 s,
post-payload marker +0.05 s), scanned remotely with a byte-identical mirror of
the repository-validated context scanner (12/12 files sha256-identical;
positive control passed on every host; ~445 MB scanned per host):

| capture point | root PRK exact copies | linux purpose key exact copies |
|---|---|---|
| pre1 (0.35 s) | 1 | 1 |
| pre2 (0.45 s) | 1 | 1 |
| post-payload | **0** | **0** |

The single-host zeroization pattern replicates on every cloud host: the
derived root PRK and purpose key are present during cryptographic use and
absent after payload execution. Documented provisioning-input residue (licence
token text/material forms, pin raw+hex forms, shard hex forms) persists
post-marker, matching the single-host analysis; those are process inputs, not
derived keys. Captures were scanned in place and then deleted on the sandbox
hosts; scan outputs are counts/booleans only.

## Correction to earlier evidence — the sandbox was never the blocker

`performance_multihost_primitive.json` interpreted the artifact's rc=137
`Self-check error: native enforcement failed to apply` as "restricted
container capabilities". That interpretation was **wrong**, and is corrected
here:

1. The sandboxes' default Python is 3.12.16. The artifact embeds a native
   payload module compiled against the CPython 3.13 C API. Offline
   reproduction: `python3.12 -c "ctypes.CDLL('payload.so')"` →
   `OSError: undefined symbol: PyObject_VisitManagedDict`; python3.13 loads
   the same file cleanly. The module links only `libc.so.6` (no libpython
   dependency), so the failure is purely the missing 3.13-era C-API symbols
   in the 3.12 interpreter — native enforcement correctly failed closed.
2. The first remediation attempt used python-build-standalone CPython 3.13.5,
   in which `os.memfd_create` does not exist at all. That is a PBS build-time
   feature-detection artifact (PBS targets an old glibc baseline; upstream
   issue astral-sh/python-build-standalone#193, fixed in 2026 by the
   weak-linking/syscall-fallback work in PBS #1163/#1164 and CPython
   gh-153400). The loader again correctly failed closed (exit 78,
   `memfd_create unavailable`).
3. python-build-standalone CPython 3.13.18 (release 20261215,
   sha256 `ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7`)
   provides both the correct ABI and `os.memfd_create`; the artifact then
   executes correctly — empirically, 30/30 runs per host.

The sandbox itself provides user namespaces, in-namespace CAP_SYS_PTRACE,
`/dev/kvm`, and a working `memfd_create` — none of the hypothesized container
restrictions exist. **Operational consequence: the protected artifact requires
a CPython 3.13.x runtime with memfd support; the interpreter major.minor
version must match the build-time interpreter.** This requirement is now
documented as a deployment constraint rather than mislabeled as a sandbox
defect.

## Limitations

- Bounded spot check: 30 timed runs per host on one artifact build; no
  cross-rebuild uncertainty interval.
- All three hosts are same-instance-type VMs on one provider/kernel: distinct
  hosts, not heterogeneous hardware or hypervisor diversity.
- The chain gate is a deterministic local py-evm/eth-tester EVM over loopback;
  no public-chain or production-RPC latency is included.
- AI-assisted operational evidence only. Not independent human review.
