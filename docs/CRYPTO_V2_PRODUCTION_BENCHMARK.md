# Production-Provisioned Benchmark Plan — `nx-crypto-v2`

**Status: PARTIAL — single-host production-provisioned spot check performed
(2026-12-22); multi-host/full-production protocol still PENDING.** Baseline
performance/memory evidence used an unsigned, unbound example/capture artifact.
A subsequent single-host spot check used a fresh `--package native-only`
artifact with random release pin + operator seal shard provisioned (unsigned
manifest, no licence/chain/signing): 10/10 startup/run samples succeeded
(median 1.171 s, stdev 0.051 s; artifact 1,249,204 bytes,
SHA-256 `12392fce...02f3`), and three production-provisioned memory captures
(0.35/0.45 s/marker) showed root/purpose key bytes at 0.35/0.45 s and none at
marker. The context-aware scan of those captures examined 331,374,592 bytes,
passed its positive control, found four secret exact full copies pre-wipe,
found 100 overlapping fragments exactly contained in those copies, and found
zero partial-only raw fragments, zero canonical hex16/base64-12 encoded
fragments or independent padded base64/base64url raw-fragment encodings, and
zero scanned transformed secret copies. The scan target set was the raw
combined key, root PRK and purpose keys; pin/shard provisioning-input residue
was not measured. These remain single-host spot checks and must not be
extrapolated to multi-host or fully licence/chain/signing-provisioned
releases.

A follow-up multi-host attempt provisioned three separate Devin cloud sandbox
hosts. The pure-Python NXAE2 open primitive was measured on all three (64 KiB
median 0.1169/0.1387/0.1341 s; peak RSS 34.9/52.7/52.9 MB), but the
production-provisioned protected artifact could not run there: it exits
rc=137 with `Self-check error: native enforcement failed to apply` (also as
root) under the sandbox's restricted container capabilities. The three-host
numbers are therefore primitive-only, and production-artifact multi-host
performance remains open. Evidence:
`docs/evidence/crypto_profile_v2/performance_multihost_primitive.json`.

## What is missing

- A release-bound, signed artifact with licence, operator shard(s), release
  pin and any TOTP/chain gates actually provisioned (secret values kept out of
  evidence).
- Multiple hosts and multiple independent benchmark sessions (process-level
  repetitions, not repeated timings within one process).
- Realistic payload sizes (including large native modules) and complete
  application startup measurement, not only primitive open time.
- Idle and representative CPU-load measurements, with p95/p99 reported only
  when sample size is sufficient.
- Memory lifecycle sweep on the full production configuration across repeat
  runs and independent processes/hosts. Overlapping raw/encoded-fragment,
  scanned transformed-copy, allocation-context spot scans and a bounded local
  CPython allocator-liveness/residue control are done; multi-host replication,
  full production provisioning, remaining encoded/partial representations,
  provisioning-input residue measurement and key-schedule state remain missing.

## Proposed protocol (to be run by an independent operator/reviewer)

1. Build from the immutable review commit in a clean environment; record
   compiler/Python/library versions and build id.
2. Provision fresh operator-local secrets; record only non-sensitive policy
   metadata and artifact hashes. Never publish secret values.
3. Run N independent process sessions per payload size (target 30--50
   sessions), recording per-session medians and raw samples; label p95/p99 as
   descriptive unless enough observations exist.
4. Compare (a) current pure-Python stdlib runtime, (b) a vetted native
   cryptography runtime if deployment allows it, and (c) an alternative
   packaging configuration preserving the same authenticated-encryption
   guarantee. Do not replace ChaCha20-Poly1305 with a weaker construction for
   speed.
5. Measure complete startup (all gates + open + payload) and memory lifecycle
   with production factors; scan both derived-key material and provisioning-input
   residue under an explicit redaction-safe protocol; repeat on at least two
   hosts/configurations.
6. Publish a versioned manifest with commands, hashes, environment and
   discrepancy log separate from the historical G2 bundle.

## Current bounded evidence (for reference only)

- `docs/CRYPTO_V2_PERF_REPORT.md`: one x86-64 host, CPython 3.13.5,
  unsigned/unbound example artifacts; 30 repeats (15 for 1 MiB) within one
  process; Student's t mean-CI half-widths; p95/p99 descriptive.
- `docs/CRYPTO_V2_MEMORY_FORENSICS.md`: 15 unbound captures on one
  host/artifact plus a three-point pin+shard production-provisioned spot
  check; overlapping raw/encoded-fragment, scanned-transform/context analysis
  and a bounded local allocator-liveness control are included, but full
  production provisioning and multi-host replication are not.
