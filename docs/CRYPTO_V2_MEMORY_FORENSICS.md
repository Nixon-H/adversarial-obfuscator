# Memory-Forensics Results — `nx-crypto-v2`

**Status:** operator-side, single-host, 15-capture lifecycle sweep of a sample
v2 artifact; bounded exact-byte, overlapping-fragment, transformed-copy and
allocation-context scans. Internal evidence only; no independent replication.
Raw capture archives are operator-local and not committed. Derived
counts/booleans are in
`docs/evidence/crypto_profile_v2/memory_capture_summary.json`; the context
scan in `docs/evidence/crypto_profile_v2/memory_capture_context_scan.json`
adds offsets/context metadata plus SHA-256/size records for each compressed
input archive and `core_index.json`.

## 1. Artifact under test

- Sample payload: `capture_payload.py` (sleeps 8 s after writing a marker;
  sleeps so captures can be taken during payload execution without finishing).
- Build: real pipeline, local Cython, `--package native-only` (v2 is the
  default native profile; no flag), unsigned (no release policy/pin/licence/shards), so
  provenance pin gate inactive, secret factors: only per-build raw key;
  split-bootstrap armed by default (shares embed `raw ^ R`, fragments carry R).
- Capture artifact: `capture_payload_protected.py`, **595,106 bytes**,
  SHA-256 `67c888f7fb6f1cef4dc95adf4b6ebc47adcc799504144fefaddc6f516de47c6e`.
- Profile metadata recorded in its manifest: `nx-crypto-v2`, `NXAE2`,
  HKDF-SHA256, ChaCha20-Poly1305, build id `f133b037a59265e8`; context has
  `pin_bound=0`, `licence_bound=0`, `operator_bound=0`, platform `linux`.
- Expected keys for scanning were derived offline from the artifact's own
  `_BLOB_S0`, `_BLOB_S1`, split-bootstrap fragments, `_NX_BUILD_ID`, and
  `_NX_CRYPTO_CONTEXTS` using the same profile code: raw key, root PRK,
  purpose key (`native-payload` for Linux context). Raw key bytes are not
  published; hit records contain counts/booleans plus redacted offsets/context
  metadata, and input archive/index hashes are recorded.

## 2. Capture method

Tooling: `scripts/crypto_v2_memory_capture.py` (adapted from the host-side
freeze-capture method used for the historical G2 and Stage-3 captures).

1. Launch artifact in a scratch directory with a minimal environment and a
   marker-file env variable.
2. In a user namespace with full capabilities (`unshare -Ur`, giving
   `CAP_SYS_PTRACE` in-namespace; **not host-kernel privilege**), wait either
   a fixed delay or for the payload marker plus a small delay.
3. Send `SIGSTOP` to every process whose cwd is the scratch directory and
   whose argv names the artifact; frozen processes cannot execute tracer
   detection logic.
4. Read readable regions from `/proc/<pid>/mem`, pack per-region `.bin`
   members plus maps/status/fds metadata into gzipped tar archives
   (`memory/core.pN.gz`), record `core_index.json`, then `SIGKILL` the frozen
   tree.
5. Analyze with `scripts/analyze_crypto_v2_memory_capture.py`: stream each
   tar archive, exact-byte `bytes.find` over region data for expected raw
   key/root/purpose key, hex/base64 representations, build-id text and payload
   marker text; report counts/member hits/process hits only.
6. Cross-check with `scripts/analyze_crypto_v2_memory_context.py`: scan every
   overlapping 8-byte raw key window in forward and reversed orientation;
   scan overlapping canonical encoded fragments (16 hex characters for
   lower/upper hex and 12 characters for base64/base64url, forward and
   reversed); scan independent padded base64/base64url encodings of
   overlapping raw 8-byte fragments in forward/reversed orientation; scan
   full raw/reversed copies, lower/upper-case hex copies,
   base64/base64url copies, spaced/colon hex copies and UTF-16/UTF-32 LE/BE
   hex/base64 copies; classify region permissions/path shape; and record a
   conservative CPython object/allocation-boundary heuristic. The scanner
   serializes labels, counts, offsets and context booleans only, never key or
   capture bytes. It also records SHA-256/size for every compressed
   `core.p*.gz` input and `core_index.json` in each capture. A positive
   control in each report must detect 25/25 overlapping positions for a
   32-byte synthetic key, every scanned full-copy transform (reversed raw,
   lower/upper/spaced/colon hex, base64/base64url, and UTF-16/UTF-32 LE/BE
   hex/base64), and forward/reversed raw, full-key-encoded and independently
   base64/base64url-encoded partial-fragment controls.

Capture sweep (same artifact, same host; 15 runs):

| Label | Trigger | Launch-to-capture | Frozen processes | Regions | Dumped bytes |
|---|---|---:|---:|---:|---:|
| delay-0.10 | fixed 0.10 s delay | 0.1005 s | 3 | 292 | 109,154,304 (~109.2 MB) |
| delay-0.15 | fixed 0.15 s delay | 0.1504 s | 3 | 295 | 109,936,640 |
| delay-0.20 | fixed 0.20 s delay | 0.2005 s | 3 | 295 | 109,936,640 |
| delay-0.25 | fixed 0.25 s delay | 0.2505 s | 3 | 295 | 109,936,640 |
| delay-0.30 | fixed 0.30 s delay | 0.3005 s | 3 | 295 | 109,936,640 |
| delay-0.35a | fixed 0.35 s delay | 0.3506 s | 3 | 292 | 109,936,640 |
| delay-0.35b | repeat 0.35 s | 0.3505 s | 3 | 295 | 109,936,640 |
| delay-0.40 | fixed 0.40 s delay | 0.4005 s | 3 | 295 | 109,936,640 |
| delay-0.45a | fixed 0.45 s delay | 0.4505 s | 3 | 292 | 109,936,640 |
| delay-0.45b | repeat 0.45 s | 0.4506 s | 3 | 295 | 109,936,640 |
| delay-0.50 | fixed 0.50 s delay | 0.5006 s | 3 | 292 | 109,936,640 |
| delay-0.55 | fixed 0.55 s delay | 0.5507 s | 3 | 302 | 110,850,048 (~110.9 MB) |
| delay-0.60 | fixed 0.60 s delay | 0.6006 s | 3 | 302 | 110,850,048 |
| marker-a | wait marker + 0.05 s | 0.5898 s | 3 | 302 | 110,850,048 |
| marker-b | repeat marker + 0.05 s | 0.5951 s | 3 | 299 | 110,850,048 |

Payload marker text was observed in captured memory only at 0.55 s, 0.60 s,
and the two marker-triggered captures (the payload starts around 0.53 s in a
separate timing probe); at 0.50 s and earlier the marker was absent.

## 3. Results

Exact-byte scan results from `memory_capture_summary.json`:

| Label | root PRK raw 32 B | purpose key raw 32 B | raw key raw 32 B | payload marker |
|---|---:|---:|---:|---:|
| delay-0.10 | **1 hit** (anon `rw-p` worker) | 0 | 0 | 0 |
| delay-0.15 | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.20 | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.25 | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.30 | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.35a | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.35b | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.40 | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.45a | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.45b | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.50 | **1 hit** | **1 hit** | 0 | 0 |
| delay-0.55 | 0 | 0 | 0 | **present** |
| delay-0.60 | 0 | 0 | 0 | **present** |
| marker-a | 0 | 0 | 0 | **present** |
| marker-b | 0 | 0 | 0 | **present** |

Positive controls: build-id text was found in every capture (3--6 members
across the three cores); payload marker text was found only in the captures
at/after payload start; raw-key bytes were not found in any capture; hex/base64
representations of root/purpose keys were not found.

Interpretation:

- Under this capture instrument, the mutable root PRK is observable from the
  earliest tested point (0.10 s) through 0.50 s, and the derived purpose key
  from 0.15 s through 0.50 s, in one anonymous writable worker region. This is
  the expected live-buffer window during derivation/decryption in CPython; v2
  does **not** achieve zero key residue before the wipe points. The raw
  combined key itself was not found, consistent with shares/raw being wiped
  after root derivation in the tested runs.
- At 0.55 s, 0.60 s, and the two payload-marker captures (after loader open,
  purpose key wiped in `finally`, root wiped before memfd/dlopen), no exact
  root/purpose key bytes were found in the captured regions. The observed
  exposure window for this artifact/host is therefore approximately
  0.10--0.50 s after launch, with repeatable presence at 0.35 s and 0.45 s and
  repeatable absence at 0.55 s/0.60 s/marker in this sweep.
- Expanded scan (2026-12-22): non-overlapping 8-byte partial fragments of the
  expected root/purpose keys were also scanned; in these 15 captures the
  partial-fragment hits tracked exact-key presence (present at 0.10--0.50 s,
  absent at 0.55/0.60 s and marker captures), with no extra partial-only hits
  in captured regions.
- Context-aware overlapping scan (2026-12-22): the positive control passed in
  the report (25/25 overlapping positions matching the reference scanner;
  every scanned full-copy transform, including distinct base64/base64url
  forms; and forward/reversed raw/encoded partial controls). Across all 15
  captures the scanner examined 1,651,920,896 bytes
  in 4,348 region members. It found 21 secret exact full-copy hits total (11
  root PRK and 10 Linux purpose-key copies), all in the 0.10--0.50 s pre-wipe
  captures. The 525 overlapping 8-byte raw fragment hits are exactly the 25
  windows contained in those full copies (25 per copy); there were **zero
  partial-only overlapping raw fragments** and **zero overlapping encoded
  fragment hits** in the scanned canonical hex16/base64-12 or independent
  padded base64/base64url raw-fragment forms. It also found
  **zero transformed secret copies** in the scanned reversed-raw,
  lower/upper hex, base64/base64url, spaced/colon hex, or UTF-16/UTF-32 LE/BE
  hex/base64 forms. At 0.55 s, 0.60 s and both marker captures there were no
  secret exact, transformed, raw-fragment or encoded-fragment hits; the only
  exact hits there were the non-secret application-marker component. No
  hit-detail truncation occurred. Evidence:
  `docs/evidence/crypto_profile_v2/memory_capture_context_scan.json`.
- Allocation-context heuristic: all 21 unbound-scan secret exact copies were
  16-byte aligned and were inferred to start at the next allocation boundary
  after a nearby compact `str` object-shaped header (20 copies) or a length-1
  `tuple` object-shaped header (1 copy) with plausible refcount/type/length
  fields. This is consistent with
  allocator-adjacent standalone raw-buffer storage, but it is only local
  object-shape evidence from same-host CPython type layout and scalar header
  fields; it is **not** proof of object identity, liveness, free-list state,
  or the exact CPython operation that produced the copy.

- This is a bounded pattern-scan result on one host, one artifact, and the
  tested timing grid, not proof of absence at all times, in unexamined
  transformed representations, in allocator-freed memory, or on other hosts.
  The 0.05 s grid does not establish an exact wipe timestamp; it bounds the
  observed transition between 0.50 s and 0.55 s for this run.
- The capture artifact's payload did not contain a target application secret
  or output vector (it is a synthetic sleeping demo); therefore this run says
  nothing about historical target-secret/vector presence. Historical C9
  findings remain separate.
- Compared with historical G2 captures at +0.85 s (raw native-blob effective
  key found in one pre-wipe worker region), v2 reduces the post-decrypt
  purpose-key lifetime to one open call with a `finally` wipe and removes
  legacy mask copies, but the pre-wipe window remains and CPython immutable
  temporaries remain unwipeable. The profile therefore claims a narrowed and
  measured window, not guaranteed zeroisation.

## 4. Limitations and threats to validity

- One host (Linux x86-64, kernel 7.3.4), one v2 artifact, 15 capture runs at
  0.05 s spacing plus two repeats at 0.35 s and 0.45 s and two marker-triggered
  captures; no multi-host replication and no finer than 0.05 s timing sweep.
- User-namespace `CAP_SYS_PTRACE` capture, not true host-kernel privilege;
  privileged local administrator/kernel attacker is outside the local
  attacker model. Historical paper language corrected to avoid
  "kernel-privileged".
- Pattern scan remains bounded: it now covers exact raw copies, reversed raw
  copies, lower/upper-case full-key hex, full-key base64/base64url,
  spaced/colon hex, UTF-16/UTF-32 LE/BE hex/base64 full copies, overlapping
  raw 8-byte fragments in forward/reversed orientation, overlapping
  canonical encoded fragments at widths of 16 hex characters or 12
  base64/base64url characters in forward/reversed orientation, and independent
  padded base64/base64url encodings of overlapping raw 8-byte fragments. It
  still does not cover every possible representation (for example shorter encoded
  fragments, UTF-16/UTF-32 overlapping encoded fragments, independent
  raw-fragment encodings outside the scoped padded base64/base64url 8-byte
  forms, arbitrary whitespace/punctuation wrapping, mixed-case hex,
  chunked encodings with short lines, nested/proprietary encodings,
  compressed/encrypted copies, or key-schedule/state expansion), so absence
  in these scans is not proof of absence of all residue. The scan target set
  is the raw combined key, root PRK and purpose keys; external provisioning
  inputs (including the pin/shard values in the spot check) are used to
  derive expected keys but are not independent scan targets; provisioning-input
  residue is outside these reports. Allocator-freed
  memory may retain fragments, and the allocation-boundary heuristic does not
  prove whether any particular bytes were live, freed, copied, or merely
  adjacent in an allocator arena. The controlled CPython experiment in §8
  validates that boundary; it does not classify these artifact hits.
- **Production representativeness:** this sweep uses an unsigned, unbound
  native-only capture artifact with only the per-build raw key as a secret
  factor (plus split-bootstrap). It does not test a fully provisioned signed
  release with licence material, operator seal/table shards, release pin and
  TOTP/chain gates; the observed 0.10--0.50 s window must not be extrapolated
  to every production configuration. See
  `docs/CRYPTO_V2_PRODUCTION_BENCHMARK.md` for the pending protocol.
- Capture freezes whole process tree and kills it; payload never completes;
  production run may have different timing/memory layout.
- No eBPF/perf tracing was available/used; untested.
- Raw captures are operator-local and contain runtime secrets/memory; not
  committed. Only derived counts/booleans, redacted offsets/context metadata,
  and input archive/index hashes are published.
- No independent review or third-party reproduction performed.

## 5. Relation to historical memory-capture claim C9

- Historical Campaign G2 baseline (`1a9d...`) and fresh Stage-3 (`e725...`)
  captures at +0.85 s found raw 32-byte native-blob effective-key bytes in one
  pre-wipe worker anonymous region; earlier "no payload-key residue" claim is
  withdrawn and remains recorded in paper C9/artifact summaries.
- The v2 capture does not retroactively change those historical measurements
  and does not evaluate v2 against AI attackers. It provides new-profile
  empirical memory-window evidence under its own sample/artifact hash and
  timings.

## 6. Reproduction (operator-side)

```bash
python3 scripts/crypto_v2_memory_capture.py \
  --artifact <path-to-v2-artifact.py> --out <capture-dir> --delay 0.35
python3 scripts/crypto_v2_memory_capture.py \
  --artifact <path-to-v2-artifact.py> --out <marker-dir> \
  --wait-marker <marker-file> --post-marker-delay 0.05
python3 scripts/analyze_crypto_v2_memory_capture.py \
  --artifact <path-to-v2-artifact.py> \
  --out <summary.json> <capture-dir> <marker-dir>
python3 scripts/analyze_crypto_v2_memory_context.py \
  --artifact <path-to-v2-artifact.py> \
  --out <context-scan.json> <capture-dir> <marker-dir>
```

The capture script automatically re-execs under `unshare -Ur` when the current
namespace lacks CAP_SYS_PTRACE; if user namespaces are unavailable it will
fail closed/skip (no unprivileged guarantee). The capture payload should be
built separately with the default native-only profile; the committed demo payload
(`examples/crypto_v2_demo.py`) exits too quickly for reliable marker capture.
For bound captures, the context scanner accepts `--release-pin`, `--seal-shard`,
`--table-shard` and `--licence-material`; each may be given as `@<path>` so
the secret value is read from a local file rather than placed in the scanner
process command line.


## 7. Production-provisioned single-host spot check (2026-12-22)

A second capture artifact was built with random release pin + operator seal
shard provisioned (manifest unsigned; no licence/chain; artifact
`capture_payload_protected.py`, 16a2e5ba...b9f97). Three captures (0.35 s,
0.45 s, marker) were analyzed with the external pin/shard factors supplied:
raw root PRK and purpose key bytes were present at 0.35/0.45 s (with matching
8-byte partial-fragment hits), and absent at the post-marker capture; raw
combined key was absent throughout. The context-aware scan examined
331,374,592 bytes in 868 region members, passed its positive control, found
four secret exact full copies total (root PRK + Linux purpose key at 0.35 s
and 0.45 s), found 100 overlapping fragment hits exactly contained in those
copies, and found zero partial-only raw fragments, zero overlapping encoded
fragment hits and zero scanned transformed secret copies. All four exact
secret copies were 16-byte aligned at an
inferred allocation boundary after a nearby `str` or length-1 `tuple`
object-shaped header.

At the post-marker capture there were no secret exact, transformed, or
fragment hits. This is a single-host, three-point spot check on a
pin+shard-bound configuration, not the full production configuration (no
licence/chain/signing) and not multi-host. Pin/shard provisioning inputs
were not independent scan targets. See
`docs/evidence/crypto_profile_v2/memory_capture_production_summary.json` and
`docs/evidence/crypto_profile_v2/memory_capture_production_context_scan.json`.

## 8. Controlled CPython allocator-liveness/residue experiment (2026-12-22)

The artifact scans above cannot by themselves prove whether an exact key hit
is a live object or allocator-retained residue. A bounded controlled probe
therefore measured CPython behavior directly using a synthetic public 32-byte
key (`scripts/cpython_allocator_residue_probe.py` and
`scripts/analyze_cpython_allocator_residue.py`; evidence:
`docs/evidence/crypto_profile_v2/CPYTHON_ALLOCATOR_RESIDUE.md` and
`cpython_allocator_residue.json`). The probe/capture matrix scanned
491,356,160 bytes across 24 freeze captures: three repeats for each of eight
phases.

Results:

- `never_allocated`: zero exact key hits in 3/3 negative-control captures.
- live immutable `bytes` / live `bytearray`: one exact hit at the recorded
  object/buffer payload in 3/3 captures each.
- freed immutable `bytes` without GC and with `gc.collect()`: the exact key
  remained at the recorded payload in 3/3 captures for each phase (6/6 total).
  In those hits the inline CPython object-header shape still matched the
  probe's `bytes` type and length, but the refcount field was zero. This is
  direct bounded evidence that exact key-sized bytes can persist as allocator
  residue after the object is no longer live.
- intentional reuse with 4,096 zeroed same-length `bytes` objects: zero exact
  hits in 3/3 captures, demonstrating that this particular reuse workload
  overwrote the residue.
- wiped live/freed `bytearray`: zero exact hits in 3/3 captures each (6/6
  total) after in-place zeroing.

This experiment validates the liveness/residue boundary and explains why the
artifact allocation-context heuristic must not be read as liveness proof. It
does not classify the artifact hits, does not measure the full loader key
lifecycle, and does not prove that wiping all intermediate copies is
possible. It is one CPython 3.13.5 build on one host with one object size and
small repeat counts; multi-host/interpreter-version replication remains open.
