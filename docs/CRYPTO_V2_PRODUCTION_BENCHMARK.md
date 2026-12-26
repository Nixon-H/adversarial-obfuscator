# Production-Provisioned Benchmark Plan — `nx-crypto-v2`

**Status: PARTIAL — two bounded single-host production spot checks performed
(2026-12-22/2026-12-23); multi-host and complete production-configuration
protocols still PENDING.** Baseline performance/memory evidence used an
unsigned, unbound example/capture artifact. The first spot check used a fresh
`--package native-only` artifact with random release pin + operator seal shard
provisioned (unsigned manifest, no licence/chain/signing): 10/10 startup/run
samples succeeded (median 1.171 s, stdev 0.051 s; artifact 1,249,204 bytes,
SHA-256 `12392fce...02f3`). Its three memory captures (0.35/0.45 s/marker)
showed root/purpose key bytes at 0.35/0.45 s and no key-material hits at
marker. The schema-v2 context-aware scan examined 331,374,592 bytes, passed
its positive control, found four key-material exact full copies pre-wipe and
100 overlapping fragments exactly contained in those copies, and found zero
partial-only raw/encoded key-material fragments and zero scanned transformed
key-material copies. It also measured supplied provisioning inputs: one exact
raw release-pin copy per capture including post-marker, 23 canonical lowercase
pin hex-text copies and 20 canonical lowercase shard hex-text copies across
the three captures, zero exact raw seal-shard copies, and zero partial-only
raw/encoded input fragments; all encoded fragments were exactly contained in
the full hex copies.

A second, fuller-production single-host spot check (2026-12-23) combined a
signed artifact/manifest, native-only packaging, licence token key material,
a local-chain ownership gate, release pin, and both operator seal/table
shards. The chain was a real py-evm/eth-tester EVM over loopback JSON-RPC
with a compiled ERC-721 contract, **not** a public chain or production RPC;
no TOTP gate was armed. The artifact was 599,534 bytes, SHA-256
`e11ac2f09d208a2e61f6d1b14e275fb7631fe9079431c00e26c7a5b69b6d5ea1`; manifest
verification against the out-of-band public key passed. Correct provisioning
succeeded in 10/10 independent startup/run samples (median 0.5779 s, stdev
0.0078 s). Missing/incorrect pin and missing-licence controls failed closed
without the payload marker. Three memory captures (0.359/0.470 s/post-marker)
scanned 345,591,808 bytes. They found the same bounded key-material pattern
(four pre-marker root/purpose exact copies; none post-marker; zero scanned
transformed key-material copies or partial-only key-material fragments), while
licence material, licence-token and release-pin residue persisted post-marker:
nine exact licence-material input copies total (three per capture), one exact
serialized licence-token copy per capture, one exact raw pin copy per capture,
and canonical lowercase pin/seal/table hex text in every capture. The token
target covers exact/transformed full-token copies, not overlapping structural
JSON windows. All raw/encoded input fragments were contained in full copies; no
partial-only input fragments were found. Evidence:
`docs/evidence/crypto_profile_v2/full_production_spot_check.json` and
`docs/evidence/crypto_profile_v2/memory_capture_full_production_context_scan.json`.

A follow-up multi-host attempt provisioned three separate Devin cloud sandbox
hosts. The pure-Python NXAE2 open primitive was measured on all three (64 KiB
median 0.1169/0.1387/0.1341 s; peak RSS 34.9/52.7/52.9 MB). Evidence:
`docs/evidence/crypto_profile_v2/performance_multihost_primitive.json`.

**Correction and completion (2026-12-23).** The initial report attributed the
protected artifact's rc=137 fail-closed in those sandboxes to "restricted
container capabilities". That attribution was wrong: root cause was the
CPython 3.13-vs-3.12 C-API mismatch of the embedded native payload module
(`undefined symbol: PyObject_VisitManagedDict` reproduced offline) plus the
absence of `os.memfd_create` in python-build-standalone 3.13.5. Under
python-build-standalone CPython 3.13.18, the complete production-provisioned
artifact — signed artifact+manifest, licence token, local py-evm/eth-tester
chain gate, release pin, operator seal+table shards, artifact-local TOTP gate,
native-only packaging — was measured on three cloud sandbox hosts: 30/30
successful correct-provisioning runs per host, medians 0.6522/0.6513/0.7183 s
(stdev 0.077-0.090 s); negative controls byte-identical across hosts and all
failing closed; memory zeroization replicating on every host (root PRK and
purpose key present pre-marker, zero exact copies post-marker). Evidence:
`docs/evidence/crypto_profile_v2/MULTIHOST_PRODUCTION_MEASUREMENT.md` and
`performance_multihost_production.json`.

These remain lab-chain spot checks and must not be extrapolated to
heterogeneous-hardware, public-chain/production-RPC, or complete production
lifecycle releases.

## What is missing

- Multi-host protected-artifact performance and memory measurements across
  heterogeneous hardware/independent benchmark sessions. The 2026-12-23
  three-host cloud measurement (same instance type, one provider) is a first
  bounded data point, not heterogeneous-hardware evidence; the artifact
  requires a CPython 3.13.x runtime with memfd support matching the
  build-time interpreter.
- A complete production configuration chosen by the operator/reviewer,
  including any TOTP gate and public-chain or production-RPC policy actually
  intended for release. The local-chain spot check is not public-chain
  evidence.
- Multiple independent benchmark sessions (process-level repetitions, not
  repeated timings within one process), realistic payload sizes (including
  large native modules), complete application startup measurement, idle and
  representative CPU-load measurements, and p95/p99 only when sample size is
  sufficient.
- Memory lifecycle sweeps across repeat runs, independent processes and
  hosts. Overlapping raw/encoded-fragment, scanned transformed-copy,
  allocation-context spot scans, a bounded local CPython
  allocator-liveness/residue control, pin/seal provisioning-input residue
  measurement, and a signed/licence/local-chain/pin+seal+table three-point
  scan (including exact serialized licence-token copies) are done; multi-host
  replication, TOTP-enabled configuration, full production lifecycle,
  remaining encoded/partial representations, non-exact/parsed licence-token
  representations and key-schedule state remain missing.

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
  host/artifact, a three-point pin+shard production-provisioned spot check,
  and a three-point signed/licence/local-chain/pin+seal+table spot check;
  overlapping raw/encoded-fragment, scanned-transform/context analysis and a
  bounded local allocator-liveness control are included, but complete
  production configuration and multi-host replication are not.
