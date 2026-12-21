# Production-Provisioned Benchmark Plan — `nx-crypto-v2`

**Status: PENDING / NOT PERFORMED.** Current performance and memory evidence
uses an **unsigned, unbound** example/capture artifact with only the per-build
raw key as a secret factor (plus split-bootstrap), on one host. Those results
must not be extrapolated to a fully provisioned customer release with licence
material, operator seal/table shards, release pin and TOTP/chain gates.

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
- Memory lifecycle sweep on the production configuration, including partial
  key-fragment/allocator-residue scanning and mapping/allocation context, plus
  repeat runs across independent processes/hosts.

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
   with production factors; repeat on at least two hosts/configurations.
6. Publish a versioned manifest with commands, hashes, environment and
   discrepancy log separate from the historical G2 bundle.

## Current bounded evidence (for reference only)

- `docs/CRYPTO_V2_PERF_REPORT.md`: one x86-64 host, CPython 3.13.5,
  unsigned/unbound example artifacts; 30 repeats (15 for 1 MiB) within one
  process; Student's t mean-CI half-widths; p95/p99 descriptive.
- `docs/CRYPTO_V2_MEMORY_FORENSICS.md`: 15 captures on one host/artifact,
  delays 0.10--0.60 s plus repeats/marker captures; exact-byte scan only;
  production provisioning not tested.
