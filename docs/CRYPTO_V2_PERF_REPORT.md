# Performance and Engineering Evaluation — `nx-crypto-v2`

**Scope:** local engineering microbenchmarks plus two actual example builds.
This is not an AI-attacker evaluation and not a hardware-independent claim.
Machine-readable results: `docs/evidence/crypto_profile_v2/performance.json`.

## 1. Environment

| Item | Value |
|---|---|
| Host OS/kernel | Linux 7.3.4+deb13-amd64, Debian 13 userland, x86_64 |
| CPU | 11th Gen Intel(R) Core(TM) i5-11260H @ 2.60 GHz |
| Python | CPython 3.13.5 |
| cryptography | 50.0.2 |
| Cython | 3.3.2 |
| gcc | gcc (Debian 14.2.0-19) 14.2.0 |
| clang | Debian clang version 19.1.7 (3+b1) |
| Benchmark date | 2026-12-21T22:05:48Z |

Measurements use `time.perf_counter` with one unrecorded warm-up call per
timed cell followed by recorded samples: **30 repeats** for payloads up to
256 KiB, **15 repeats** for the 1 MiB pure-Python open/comparison, 600 HKDF
samples, and 5 subprocess runs per example artifact. Repeated timings are
within one process and are **not independent benchmark sessions**; no
idle-vs-load or multi-host comparison is claimed. Tables report median,
nearest-rank p95/p99, sample standard deviation, and two-sided 95% Student's
t confidence interval **for the sample mean** (`ci95_estimand=mean`,
`ci95_mean_halfwidth_s`; `t` critical value for `df=n-1`, exact lookup for
df<=30 and Cornish-Fisher approximation for df>30; normal approximation
retained in JSON only for comparison). This interval is not an uncertainty
interval for the reported median; separate percentile-bootstrap 95% median
intervals (2000 deterministic resamples) are recorded in JSON. With n=15--30,
p95/p99 are **descriptive sample statistics** that approach the maximum, not
reliable tail-latency estimates; within-process repeated timings may be
correlated, so conventional intervals should be interpreted cautiously. Build-time sealing
uses `cryptography` ChaCha20Poly1305; runtime opening uses the emitted
stdlib-only pure-Python RFC 8439 source. **NXS1 numbers are the historical
unauthenticated Campaign G2 stream envelope, included only as an
implementation-cost comparison, not as an equivalent security mechanism.**

**Process-level sessions (separate from within-process repeats):** three
independent Python process invocations of the same benchmark (`--repeats 10`)
were also recorded in `docs/evidence/crypto_profile_v2/performance_sessions.json`.
Median-of-session-medians were 80.3 ms (range 77.8--85.0 ms) for 64 KiB pure
open, 1.274 s (range 1.228--1.287 s) for 1 MiB pure open, and 1.175 s
(range 1.167--1.177 s) for v2 example startup; three sessions is still a
small sample and does not establish tail latency or cross-host behavior.

## 2. Cryptographic operation timings

### HKDF-SHA256 key schedule

- Combined `root_prk` + `derive_purpose_key` on a fixed synthetic test key
  (600 samples): median **13.41 µs**, p95 **13.94 µs**, stdev **0.84 µs**,
  mean 95% t-CI half-width **0.067 µs**, bootstrap median 95% interval
  13.37--13.42 µs, approximately **74,592 samples/s**.
- This is negligible compared with payload decryption at realistic sizes.

### Envelope sealing (build side, cryptography backend, fresh nonce)

| Payload | v2 seal median | v2 seal p95 | NXS1 seal median (comparison) |
|---|---:|---:|---:|
| 0 B | 0.013 ms | 0.016 ms | 0.002 ms |
| 1 KiB | 0.014 ms | 0.015 ms | 0.054 ms |
| 64 KiB | 0.028 ms | 0.030 ms | 3.234 ms |
| 256 KiB | 0.074 ms | 0.077 ms | 13.300 ms |
| 1 MiB | 0.278 ms | 0.583 ms | 54.060 ms |

Build-side v2 sealing is far faster than the stdlib NXS1 stream at large
sizes because ChaCha20-Poly1305 runs in the native `cryptography` backend.
This does not reflect runtime client cost.

### Runtime opening (emitted stdlib-only pure-Python)

| Payload | v2 open median | v2 open p95 | v2 stdev | 95% t CI for mean (half-width) | bootstrap median 95% interval | repeats | NXS1 open median | Ratio (v2/NXS1) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 B | 0.093 ms | 0.104 ms | 0.004 ms | 0.002 ms | 0.092--0.094 ms | 30 | 0.001 ms | ~92.3x |
| 1 KiB | 1.322 ms | 1.597 ms | 0.091 ms | 0.034 ms | 1.287--1.362 ms | 30 | 0.052 ms | ~25.2x |
| 64 KiB | 77.466 ms | 83.684 ms | 2.193 ms | 0.819 ms | 77.113--78.532 ms | 30 | 3.217 ms | ~24.1x |
| 256 KiB | 306.239 ms | 309.092 ms | 1.639 ms | 0.612 ms | 305.635--306.691 ms | 30 | 12.957 ms | ~23.6x |
| 1 MiB | 1,227.391 ms | 1,305.014 ms | 21.775 ms | 12.060 ms | 1,224.886--1,231.321 ms | 15 | 53.939 ms | ~22.8x |

The pure-Python Poly1305/ChaCha implementation is intentionally conservative
and interpreted; it is approximately one order of magnitude slower (about
23--25x for non-empty payloads in these samples) than the already-pure-Python
unauthenticated NXS1 SHA-256 streaming open, and is the dominant runtime cost for larger
native blobs. NXS1 is unauthenticated, so this measures implementation cost,
not two equivalent security mechanisms. The profile prioritizes authentication
and stdlib-only deployability over speed; this is an honest tradeoff and a
candidate for future optimization (e.g., vetted native crypto runtime when
packaging permits) subject to external review.

### Envelope size overhead

Canonical context in the benchmark is 243 bytes for an unbound Linux
`native-only` payload.

| Payload | NXS1 envelope overhead | NXAE2 envelope overhead | NXAE2 bytes | NXS1 bytes |
|---|---:|---:|---:|---:|
| 0 B | 20 B | 289 B | 289 | 20 |
| 1 KiB | 20 B | 289 B | 1,313 | 1,044 |
| 64 KiB | 20 B | 289 B | 65,825 | 65,556 |
| 256 KiB | 20 B | 289 B | 262,433 | 262,164 |
| 1 MiB | 20 B | 289 B | 1,048,865 | 1,048,596 |

Overhead is fixed at `30 + len(context) + 16` bytes (`289 B` here) vs NXS1's
20 bytes; the additional 269 bytes is negligible for native object images
(roughly 0.04--0.06% of a several-hundred-KiB native blob) but noticeable for tiny
payloads. Longer bound contexts (pin/operator/licence flags and digest) add
a few bytes only; max context is 1024 bytes.

## 3. Memory overhead

`tracemalloc` peak around one 64 KiB seal/open (Python allocations only; does
not include the cryptography backend's C allocations or loader process RSS):

| Operation | Peak traced Python bytes |
|---|---:|
| v2 build seal 64 KiB (including envelope) | 132,070 B (~2.0x payload) |
| v2 pure-Python open 64 KiB | 198,209 B (~3.0x payload) |

The pure-Python open builds a mutable plaintext `bytearray` plus small
temporary block/tag/key objects; it avoids a full immutable plaintext copy in
the emitted runtime, though the module-level test helper and intermediary
slices still allocate. Full loader process RSS was not isolated from Python
runtime/artifact overhead; no claim is made that memory overhead is constant
or tiny in absolute terms.

## 4. Parallel build and nonce behavior

- 128 seal jobs across 8 threads with one root PRK: `elapsed_s = 0.0091 s`,
  `unique_nonces = 128/128`, all envelopes non-empty. The build entropy
  authority uses locks for deterministic counters; nonce generation is
  per-call OS randomness. This microbenchmark covers sealing API concurrency,
  not full multi-process Cython pipeline parallel builds.
- Production helpers call `secrets.token_bytes` per envelope; no shared
  counter or mutable nonce state exists in the profile.
- Additional multiprocess and fork nonce tests are in
  `tests/test_crypto_profile_v2.py`; they demonstrate uniqueness over the
  tested process/fork workload only, not a global cross-host nonce ledger or
  guarantee across VM snapshots/cloned environments. Extended same-host
  QEMU/TCG memory-state migration-file experiments observed repeated initial
  post-restore random outputs without VM generation ID (5/5 trials) and no
  repetition in vmgenid-enabled controls (4/4 trials, 3 with fresh restore
  GUIDs confirmed). Same-host live-network migration/fork controls repeated
  randomness in 3/3 no-vmgenid and 3/3 fixed-same-GUID trials, but 0/3
  fresh-auto-GUID trials; these bounded results are documented in
  `docs/evidence/ai_assurance/vm_snapshot_nonce_extended.md` and
  `docs/evidence/ai_assurance/vm_live_migration_nonce.md`. See
  `docs/CRYPTO_ARCHITECTURE_V2.md` §7 for the quantitative q(q-1)/2^97 bound
  and operational boundaries.

## 5. Actual example artifacts (size and startup/run wall time)

Two example artifacts were built from the same trivial payload and profile
settings (`native-only`, local Cython compile, unsigned manifest). These
startup numbers are **unsigned, unbound example artifacts**, not fully
provisioned licence/operator/release-pin production configurations.

| Artifact | Profile | Bytes | SHA-256 (recorded build) | Startup+run median (5 runs; p95 / stdev) |
|---|---|---:|---|---:|
| v1 legacy control | `nx-g2-nxs1-v1` | 1,218,609 | `629fdda0...c537cc` | 0.2917 s (p95 0.3001 s / 0.0062 s) |
| v2 default (no flag) | `nx-crypto-v2` | 1,254,964 | `59c36fcc...3e91f1` | 1.1692 s (p95 1.2136 s / 0.0220 s) |
| v2 capture sample | `nx-crypto-v2` | 595,106 | `67c888f7...de47c6e` | not timed here (sleeping capture payload) |

- v2 artifact is about 36.4 KB (~2.99%) larger than the legacy control artifact for this trivial
  payload (extra runtime source/contexts and tag/header plus different
  randomized embedded/native material; not solely envelope overhead).
- v2 startup+run is about 4.0x slower on this payload due mostly to
  interpreted ChaCha20-Poly1305/Poly1305 over the native blob (~0.8 s extra);
  this is a visible client-side cost for large native blobs.
- The v2 example build ran via `scripts/build_crypto_v2_example.py` in
  **23.504 s** (single recorded run from `example_build.json`, includes
  Cython/gcc compile, loader assembly, verification suite, manifest); build
  time is dominated by existing compilation/AST transforms, not the v2 HKDF
  or seal (microbenchmarked above).
- Small payload (0 B / 1 KiB) overhead is dominated by parser/Python call
  overhead (0.1–1.4 ms pure open) rather than AES/ChaCha block work.
- Large payload behavior scales approximately linearly (~1.23 s/MiB in pure
  Python open), with temporary peak roughly 3x payload in `tracemalloc`.

## 6. Trade-offs and recommendations

1. **Correctness/authentication over startup speed**: v2 replaces a fast
   unauthenticated stream with authenticated encryption; the pure-Python
   runtime cost is the main price. Acceptable for many native payloads in the
   hundreds of KiB (hundreds of ms), but potentially noticeable for very
   large modules; optimize/investigate vetted native runtime later.
2. **No benchmark-driven weakening**: nonce randomness, tag verification
   order, fail-closed parsing and context binding are not traded for speed.
3. **Reproducibility**: random nonces mean builds are not bit-identical;
   fixed vectors test correctness deterministically.
4. **Measure on target hardware**: the numbers above are one x86_64 host
   with CPython 3.13; other CPUs/Python versions, production-provisioned
   artifacts and independent benchmark sessions require separate measurement.

## 7. Reproduction

```bash
python3 scripts/benchmark/bench_crypto_profile_v2.py --repeats 30 \
  --out docs/evidence/crypto_profile_v2/performance.json
```

The benchmark script also records environment identity and example artifact
hashes when `crypto-v2-example-default`/`crypto-v1-example` operator directories are
present; it does not require network access. Process-level session medians are
in `docs/evidence/crypto_profile_v2/performance_sessions.json` (3 independent
processes; small sample, same host, unsigned/unbound example artifacts).


## 8. Production-provisioned single-host check (2026-12-22)

A fresh `--package native-only` artifact was built with a random 32-byte
release pin and operator seal shard provisioned (manifest unsigned; no
licence/chain or signing key; demo payload). Artifact: 1,249,204 bytes,
SHA-256 `12392fce55c66fa8dd3235f2a28dacc455ab473b09217f122b5f021e92bb02f3`.
Ten local startup+run samples with the pin/shard supplied all returned rc=0
and `CRYPTO_V2_DEMO_OK` (median 1.171 s, min 1.125 s, max 1.297 s, stdev
0.051 s). This is a single-host production-provisioned spot check, not a
multi-host benchmark; full protocol remains in
`docs/CRYPTO_V2_PRODUCTION_BENCHMARK.md`. Evidence:
`docs/evidence/crypto_profile_v2/performance_production.json`.


## 9. Multi-host primitive spot check (2026-12-22)

Three separate Devin cloud sandbox hosts (distinct sessions; 8 vCPU, 31 GiB,
AWS kernel 6.8, CPython 3.12.16) were provisioned through the Devin CLI. On each,
the pure-Python NXAE2 open primitive for a 64 KiB payload (HKDF-SHA256
purpose-key derivation plus ChaCha20-Poly1305 verification/decryption) was run
for 30 repeats:

| Host | Median (s) | Stdev (s) | Min (s) | Max (s) | Peak RSS (KB) |
|---|---:|---:|---:|---:|---:|
| cloud-1 | 0.1169 | 0.0026 | 0.1128 | 0.1249 | 34,904 |
| cloud-2 | 0.1387 | 0.0286 | 0.1252 | 0.2318 | 52,744 |
| cloud-3 | 0.1341 | 0.0221 | 0.1174 | 0.2127 | 52,876 |

This is a primitive-only cross-host measurement, not a full production-artifact
benchmark. Evidence:
`docs/evidence/crypto_profile_v2/performance_multihost_primitive.json`.

**Correction and completion (2026-12-23).** This section originally reported
that the production-provisioned artifact could not run in the cloud sandboxes
"because the sandbox container does not provide the required
native-enforcement capabilities". That root-cause attribution was wrong. The
rc=137 fail-closed was caused by (1) the native payload module being compiled
against CPython 3.13 C-API symbols (e.g. `PyObject_VisitManagedDict`) that do
not exist in the sandbox-default Python 3.12 — reproduced offline as an
`OSError: undefined symbol` at `ctypes.CDLL` time — and (2)
python-build-standalone CPython 3.13.5 lacking `os.memfd_create` entirely (a
PBS build-time feature-detection artifact fixed upstream in 2026). Under
python-build-standalone CPython 3.13.18 the **complete production-provisioned
artifact was measured on three cloud sandbox hosts** with the fullest
configuration to date (signed artifact+manifest, licence token, deterministic
local py-evm/eth-tester chain gate, release pin, operator seal+table shards,
artifact-local TOTP gate, native-only packaging): 30/30 successful runs per
host, medians 0.6522/0.6513/0.7183 s (stdev 0.077-0.090 s) versus an
operator-workstation smoke median of 0.579 s; negative controls byte-identical
across hosts and all failing closed. Evidence:
`docs/evidence/crypto_profile_v2/MULTIHOST_PRODUCTION_MEASUREMENT.md` and
`performance_multihost_production.json`. The deployment constraint is a
CPython 3.13.x runtime with memfd support matching the build-time
interpreter. The measurement remains a bounded spot check (one build,
same-instance-type cloud hosts, local-chain rather than public-chain RPC);
it is not the full production benchmark.
