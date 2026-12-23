# Memory-Forensics Results — `nx-crypto-v2`

**Status:** operator-side, single-host, 15-capture lifecycle sweep of a sample
v2 artifact plus two bounded three-point production spot checks (an unsigned
pin+shard build and a signed/licence/local-chain/pin+seal+table build);
bounded exact-byte, overlapping-fragment, transformed-copy,
provisioning-input-residue and allocation-context scans. Internal evidence
only; no independent replication. Raw capture archives are operator-local and
not committed. Derived counts/booleans are in
`docs/evidence/crypto_profile_v2/memory_capture_summary.json`; the context
scans in `docs/evidence/crypto_profile_v2/memory_capture_context_scan.json`,
`memory_capture_production_context_scan.json` and
`memory_capture_full_production_context_scan.json` add offsets/context
metadata plus SHA-256/size records for each compressed input archive and
`core_index.json`.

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
   hex/base64 copies; when licence/shard/pin provisioning arguments are
   supplied, scan their key-derivation byte forms (UTF-8 bytes for licence
   material; raw decoded bytes for hexadecimal pin/shard inputs) and the same
   generic transformed forms as independent secret targets; scan exact and
   transformed full copies of a supplied licence token while excluding its
   overlapping structural JSON windows from fragment scanning; classify region
   permissions/path shape;
   and record a conservative CPython object/allocation-boundary heuristic. The scanner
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
  **zero transformed key-material copies** in the scanned reversed-raw,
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
  captures; no finer than 0.05 s timing sweep. A bounded three-cloud-host
  replication of the zeroisation pattern now exists for the fullest production
  configuration (§10), but it shares one instance type/provider/kernel and is
  not heterogeneous-hardware replication.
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
  in these scans is not proof of absence of all residue. Several of these
  classes were subsequently measured with zero hits by the supplementary
  scans in §11: mixed-case hex full copies, UTF-16LE/BE overlapping hex
  fragments of key material, hex text of overlapping raw key-material
  fragments, zlib/gzip/raw-deflate compressed full copies, base32/base32hex
  full copies, and HMAC ipad/opad pad forms. The classes that remain open
  after §11 are enumerated at the end of that section. The scan target set
  is the raw combined key, root PRK, purpose keys, and any non-empty supplied
  provisioning inputs. In the pin+shard spot check the release pin and seal
  shard were independent scan targets in raw decoded and canonical encoded
  forms; the fuller-production spot check in §8 additionally measured licence
  material, table shard and exact serialized licence-token copies. In those
  two earlier sets TOTP seed/material was absent or not an independent scan
  target; the TOTP-enabled scan in §10 scans raw seed bytes and base32
  enrolment text (zero hits), while the six-digit runtime code remains
  deliberately unscanned as too collision-prone to mean anything. The schema-v3
  rescan also added parsed licence-token representations (payload canonical/
  compact JSON, signature hex/raw, key-material raw bytes); compressed full
  copies of token representations were scanned in §11 with zero hits, while
  nested or otherwise transformed token representations remain unexamined. Allocator-freed
  memory may retain fragments, and the allocation-boundary heuristic does not
  prove whether any particular bytes were live, freed, copied, or merely
  adjacent in an allocator arena. The controlled CPython experiment in §9
  validates that boundary; it does not classify these artifact hits.
- **Production representativeness:** this sweep uses an unsigned, unbound
  native-only capture artifact with only the per-build raw key as a secret
  factor (plus split-bootstrap). The fuller-production spot check in §8 adds
  signing, licence material, a local-chain gate, release pin and both operator
  shards, but remains single-host, omits TOTP, uses a local loopback EVM
  rather than public-chain/production RPC, and is only a three-point memory
  sample. The observed 0.10--0.50 s unbound-sweep window must not be
  extrapolated to every production configuration. A bounded three-cloud-host
  spot-check replication now exists (§10); the full multi-host protocol in
  `docs/CRYPTO_V2_PRODUCTION_BENCHMARK.md` (heterogeneous hardware,
  public-chain/production RPC, full lifecycle) remains pending.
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
For bound captures, the capture tool's `--env KEY=VALUE` option also accepts
`KEY=@<path>` so runtime secrets can be read from local files rather than
placed in the capture process command line. The context scanner accepts
`--release-pin`, `--seal-shard`, `--table-shard`, `--licence-material` and
`--licence-token`; each may be given as `@<path>` for the same reason.
Non-empty supplied key-factor values are used both to derive the expected keys
and as independent secret scan targets; a supplied licence token is scanned
only for exact/transformed copies of the token text because its overlapping
JSON windows are structural text rather than high-value secret fragments.
Reports contain labels, counts, offsets and context metadata only, never the
input values.


## 7. Production-provisioned single-host spot check (2026-12-22, provisioning-input rescan 2026-12-23)

A second capture artifact was built with random release pin + operator seal
shard provisioned (manifest unsigned; no licence/chain; artifact
`capture_payload_protected.py`, 16a2e5ba...b9f97). Three captures (0.35 s,
0.45 s, marker) were analyzed with the external pin/shard factors supplied.
The schema-v2 context scanner treats non-empty provisioning inputs as
independent secret scan targets in addition to the derived key material. It
scans their raw decoded byte forms plus the generic transformed forms; for
hexadecimal pin/shard inputs, the canonical lowercase text supplied through
the process environment is a `hex_lower` encoded copy of the raw decoded
bytes. Values are never serialized in the report.

Derived-key results are unchanged in substance: raw root PRK and purpose key
bytes were present at 0.35/0.45 s and absent at the post-marker capture; the
raw combined key was absent throughout. Across 331,374,592 scanned bytes in
868 region members, the scan found four key-material exact full copies total
(root PRK + Linux purpose key at 0.35 s and 0.45 s), 100 overlapping raw
fragments exactly contained in those copies, zero partial-only raw/encoded
fragments, and zero scanned transformed key-material copies. All four exact
key copies were 16-byte aligned at an inferred allocation boundary after a
nearby `str` or length-1 `tuple` object-shaped header.

The expanded provisioning-input scan found:

| Capture | release pin raw 32 B | release pin lowercase hex text | seal shard raw 32 B | seal shard lowercase hex text | root/purpose exact key copies |
|---|---:|---:|---:|---:|---:|
| 0.35 s | 1 | 8 | 0 | 7 | 2 |
| 0.45 s | 1 | 8 | 0 | 7 | 2 |
| post-marker | 1 | 7 | 0 | 6 | 0 |

Across the three captures this is 23 pin hex-text copies and 20 shard
hex-text copies. They occur across the three process archives in stack,
heap, and anonymous writable mappings; the detailed per-mapping breakdown is
in the JSON evidence. The pin hex copies produce 1,127 canonical hex16
sliding-fragment hits (23 copies x 49 windows each) and the shard hex copies
produce 980 (20 x 49); all are exactly contained in those full hex copies.
The three exact raw pin copies produce 75 overlapping raw fragments (3 x 25),
also exactly contained in the full copies. There were zero partial-only raw
or encoded provisioning-input fragments, zero exact raw seal-shard copies,
and no scanned uppercase/base64/base64url/spaced/colon/UTF-16/UTF-32 copies
of either input.

The post-marker result therefore has two separate parts: no root/purpose key
material was found, but release-pin residue remained. One exact raw pin copy
was present in an anonymous writable worker region in a bytes-object-shaped
allocation, and canonical pin/shard hex text remained in environment/stack
and Python-copy-like regions. The object shape is not liveness proof: the
controlled allocator experiment in §9 shows that freed immutable `bytes` can
persist, while a positive-looking object shape can also be allocator/frame
residue rather than a live reference. This measurement does not imply a new
privilege boundary for environment provisioning — a same-host attacker with
ptrace-like access can already inspect process memory and often the process
environment — but it does mean post-start erasure of environment-supplied
pin/shard inputs is not claimed.

This is a single-host, three-point spot check on a pin+shard-bound
configuration, not the full production configuration (no licence/chain/signing)
and not multi-host. It did not measure licence material or table shard; those
classes are measured only in the separate fuller-production scan in §8. TOTP
seed representations are measured in the TOTP-enabled scan in §10 (zero hits
in the scanned forms). Exact serialized
licence-token copies are measured in the fuller-production scan in §8, and
the schema-v3 parsed token representations (payload canonical/compact JSON,
signature hex/raw, key-material raw bytes) are measured in the v3 scans;
overlapping structural JSON windows and other non-exact token fragments
remain unmeasured. See
`docs/evidence/crypto_profile_v2/memory_capture_production_summary.json` and
`docs/evidence/crypto_profile_v2/memory_capture_production_context_scan.json`.

## 8. Fuller-production signed/licence/local-chain spot check (2026-12-23)

A third single-host experiment combined more production gates than the earlier
pin+shard spot check. The artifact was built through the real pipeline as a
native-only v2 artifact with a signed artifact/manifest, a licence token
carrying secret key material and chain metadata, a local-chain ownership gate,
a random release pin, and both operator seal/table shards. The chain backend
was a real py-evm/eth-tester EVM exposed through loopback JSON-RPC, with a
compiled ERC-721 contract and token id 1 owned by the licensed address; it was
**not** a public chain or production RPC. No TOTP gate was armed. The artifact
was `fullprod_payload_protected.py`, 599,534 bytes, SHA-256
`e11ac2f09d208a2e61f6d1b14e275fb7631fe9079431c00e26c7a5b69b6d5ea1`.
Manifest verification against the out-of-band build-manifest public key
reported hash/signature OK.

With correct provisioning, 10/10 independent startup/run samples succeeded
(median 0.5779 s, stdev 0.0078 s, min 0.5631 s, max 0.5896 s; payload marker
present). Negative controls failed closed without the payload marker: missing
release pin rc=137, incorrect release pin rc=137, and missing licence rc=78.
These are fail-closed controls for this build, not a complete gate matrix;
unit/integration tests cover the broader matrix.

Three captures were then frozen at 0.3594 s, 0.4697 s and after the payload
marker (0.621 s launch-to-capture). The schema-v2 scanner used the release
pin, seal shard, table shard, licence key material and the full serialized
licence token as independent secret scan targets. The token target covers
exact/transformed full-token copies only, not overlapping structural JSON
windows. The scanner examined 345,591,808 bytes across 902 region members
and its positive control passed. Derived-key results matched the earlier bounded
pattern: root PRK and Linux purpose-key exact copies were present at the two
pre-marker points (four key-material exact copies total, with 100 overlapping
raw fragments exactly contained in them), no scanned transformed key-material
copies or partial-only key-material fragments were found, and no key-material
hits remained post-marker.

Provisioning-input results were:

| Capture | licence material exact UTF-8 copies | full licence-token exact copies | release pin raw 32 B | pin lowercase hex text | seal shard lowercase hex text | table shard lowercase hex text | root/purpose exact key copies |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.3594 s | 3 | 1 | 1 | 7 | 6 | 6 | 2 |
| 0.4697 s | 3 | 1 | 1 | 7 | 6 | 6 | 2 |
| post-marker | 3 | 1 | 1 | 7 | 6 | 6 | 0 |

Here licence material is the UTF-8 hex text actually consumed by key
derivation, not decoded raw bytes. Across the three captures, the nine exact
licence-material copies generated 513 overlapping raw windows (9 x 57 for the
64-byte ASCII input), the three raw pin copies generated 75 (3 x 25), the 21
pin lowercase hex copies generated 1,029 canonical hex16 windows (21 x 49),
and the 18 seal-shard plus 18 table-shard lowercase hex copies generated 882
windows each (18 x 49). All raw/encoded fragments were exactly contained in
full copies; there were zero partial-only raw/encoded input fragments. No
exact raw seal/table-shard copies and no scanned uppercase/base64/base64url/
spaced/colon/UTF-16/UTF-32 copies of any provisioning input were found. One
exact serialized licence-token copy was present per capture, including the
post-marker capture, in the worker heap; no scanned transformed full-token
copy was found. Because the token target is full-copy-only, it contributes no
overlapping-fragment counts. One licence-material exact copy per capture was
contained inside that full-token copy at the token's key-material field; the
other licence-material copies were outside the full-token span.

The post-marker split is therefore sharper in this configuration: no
root/purpose key material was found, but exact licence-material, full
licence-token and raw-pin copies persisted, together with canonical
pin/seal/table hex text. Exact licence-material copies occurred in heap and
anonymous writable worker mappings, including one string-shaped allocation;
the raw pin copy was in an
anonymous writable worker region in a bytes-object-shaped allocation. Those
object shapes are heuristic and are not liveness proof. Detail serialization
was capped at 1,024 hits per capture and truncated part of the redundant
overlapping-fragment tail in all three captures; aggregate/per-label counts
are complete and unaffected.

This is evidence that environment/token provisioning inputs can persist after
the measured key-material wipe points under a fuller production-like
configuration. It is not a new privilege boundary, not proof that every token
or input copy persists, and not evidence about TOTP seeds/codes or
non-exact/parsed licence-token representations. No complete pure-Python erasure
claim is made: initial environment strings exist before the loader runs and
immutable interpreter copies cannot be reliably overwritten, so a partial
wipe patch must not be represented as erasure. Secret-manager/file-based
provisioning or copy-count reduction would be separate hardening work
requiring its own measurement. It remains single-host,
local-chain, three-point evidence; public-chain/production-RPC, full production
lifecycle, heterogeneous-hardware replication, remaining representations and
key-schedule-state scans are still open. TOTP-enabled single-host and
multi-host replications are in §10. Evidence:
`docs/evidence/crypto_profile_v2/full_production_spot_check.json` and
`docs/evidence/crypto_profile_v2/memory_capture_full_production_context_scan.json`
(schema v3: the same captures re-analysed with parsed licence-token
representations and key-schedule intermediates as additional scan targets —
the parsed payload/signature copies it found are documented input residue of
the same class; zero exact decoded key-material-raw copies and zero
intermediate-PRK hits were found in any capture).

## 10. TOTP-enabled seven-point scan and three-cloud-host replication (2026-12-23)

Two further AI-assisted evidence sets extended the fullest production
configuration with the artifact-local TOTP gate.

**TOTP-enabled single-host scan.** A native-only artifact (599,591 bytes,
SHA-256 `09382df727204de0e9c4446ac83041bac034dcde001356b2446efa20ad852dc7`)
combined signed artifact/manifest, licence-token key material, the local
py-evm/eth-tester chain gate, release pin, both operator shards and the TOTP
gate. Seven capture points were taken along one execution lifecycle — 0.0205,
0.0408, 0.0607, 0.1007, 0.3783, 0.4945 s and post-marker +0.05 s (0.6371 s) —
scanning 617,213,952 bytes. The earliest captures (0.0205/0.0408 s) precede
provisioning-input exposure entirely (zero exact hits of any target). Root PRK
and linux purpose key exact copies appear only in the 0.3783/0.4945 s
pre-marker captures (one each); every later capture, including post-marker,
has zero key-material exact copies. Zero TOTP-seed hits in the scanned raw and
base32 enrolment representations in every capture; zero intermediate-PRK hits;
zero partial-only overlapping fragments. Provisioning-input residue again
persists post-marker (pin raw copy, licence-material copies, canonical hex
text), consistent with the documented environment-provisioning boundary.
Correct provisioning succeeded in 10/10 timed runs; negative controls failed
closed (missing/wrong pin or TOTP rc=137, missing licence rc=78). Evidence:
`docs/evidence/crypto_profile_v2/full_production_totp_spot_check.json` and
`docs/evidence/crypto_profile_v2/memory_capture_full_production_totp_context_scan.json`.

**Three-cloud-host replication.** The same fullest configuration (TOTP
included; artifact 593,763 bytes, SHA-256
`ff7965b1a9d08697ea946abbeeedd517458a92f4aba0366988a06bdd7538cebe`) was
measured on three separately created cloud sandbox hosts: 30/30
correct-provisioning runs per host (medians 0.6522/0.6513/0.7183 s) and
byte-identical negative-control outcomes across hosts. Per host, three freeze
captures (0.35 s, 0.45 s, post-marker +0.05 s; ~445 MB scanned per host with a
byte-identical mirror of the repository scanner, positive control passing on
each host) replicated the zeroisation pattern: root PRK and purpose key exact
copies present pre-marker, completely absent post-marker, with zero
TOTP-seed residue in the scanned representations and zero partial-only
fragments. Remote captures were scanned in place and then deleted for
hygiene; scan outputs are counts/booleans only. Full details, including the
corrected native-enforcement root cause (CPython 3.13 ABI/runtime
requirement, not sandbox restrictions), are in
`docs/evidence/crypto_profile_v2/MULTIHOST_PRODUCTION_MEASUREMENT.md` and
`performance_multihost_production.json`.

These remain bounded spot checks: one artifact build each, same-instance-type
single-provider hosts, local chain, AI-assisted analysis. Heterogeneous
hardware, public-chain/production-RPC, full lifecycle, nested
representations, compression codecs beyond zlib/gzip/raw-deflate,
key-schedule internals beyond the scanned intermediates and HMAC pad forms
(§11), and independent human reproduction remain open.

## 11. Extended-representation, base32, and HMAC-pad supplementary scans (2026-12-23)

Three supplementary AI-assisted scans re-examined the same seven TOTP-enabled
captures (617,213,952 bytes uncompressed across 1,557 region members,
artifact SHA-256 `09382df727204de0e9c4446ac83041bac034dcde001356b2446efa20ad852dc7`)
for representation classes the committed schema-v3 scanner does not cover.
All three positive controls passed, and all three scans found **zero hits in
every class**:

**Extended-representation scan** (`scripts/analyze_crypto_v2_memory_extended_repr.py`,
schema `nx-crypto-v2-memory-extended-repr-scan/v1`, evidence
`docs/evidence/crypto_profile_v2/memory_capture_extended_repr_scan.json`,
regression tests `tests/test_memory_extended_repr_scanner.py`). Full-copy
classes covering all 20 secret targets (key material plus provisioning
inputs): zlib levels 0--9, gzip, and raw-deflate compressed byte forms;
mixed-case hex full copies (case-insensitive windowed comparison excluding
the all-lowercase/all-uppercase forms the v3 scan already covers);
canonical/lowercase base32 and base32hex full copies. Overlapping-fragment
classes scoped to key material only (raw combined key, root PRK, purpose
keys, intermediate PRKs): UTF-16LE/BE encodings of overlapping 16-hex-character
windows, and lower/uppercase hex text of overlapping 8-byte raw fragments.
Zero hits in every class across all captures. The zero fragment-class hits
are consistent with the established pattern that key material never appears
in hex or other text-encoded form at all (only raw pre-wipe copies), so no
containing copy exists for any encoded fragment to be part of.
Scoped out by definition: arbitrary whitespace/punctuation wrapping and
nested/proprietary encodings (unbounded representation space), and encrypted
copies (correctly encrypted key bytes are computationally indistinguishable
from random, so no byte-pattern scan can find them).

**Base32 scan** (`scripts/scan_memory_base32.py`, schema
`nx-crypto-v2-memory-base32-scan/v1`, evidence
`memory_capture_base32_scan.json`). Canonical RFC4648 uppercase-with-padding,
lowercase, and base32hex upper/lowercase full copies of every scan target:
zero hits. Whitespace-grouped base32, otpauth URIs, and enrolment JSON
wrappers are scoped out (TOTP seed enrolment forms are covered separately in
the committed v3 scan). This independently corroborates the extended scan's
base32 class, which ran later in the same capture set.

**HMAC ipad/opad pad scan** (`scripts/scan_memory_hmac_pads.py`, schema
`nx-crypto-v2-memory-hmac-pad-scan/v1`, evidence
`memory_capture_hmac_pad_scan.json`). CPython `hmac` XOR ipad/opad forms
(byte-wise XOR of each secret target of length <= 64 with the repeated
0x36/0x5c SHA-256 blocksize pads) of every scan target: zero hits. These pad
copies arise transiently inside HKDF extract/expand HMAC initialization, so
this is a first bounded measurement of key-schedule-adjacent state. Bounded:
hash-state-internal forms after pad absorption are SHA-256 compression
state, not byte-recognizable, and other digest/blocksize constructions are
out of scope.

After these scans the remaining unexamined representation classes are:
shorter encoded fragments below the configured widths; UTF-32 overlapping
encoded fragments; compression codecs or archive containers beyond
zlib/gzip/raw-deflate; chunked encodings with short lines; independent
raw-fragment encodings outside the scoped base64/base64url/hex forms;
hash-internal compression state beyond the HMAC pad forms; and the
principled/unbounded exclusions above. Independent human reproduction
remains open.

## 12. Key-schedule-state and derived-material scan, ciphertext-coincidence correction, and remediation (2026-12-23)

A fourth supplementary AI-assisted scan
(`scripts/scan_memory_keystream_state.py`, schema
`nx-crypto-v2-memory-keystream-state-scan/v1`, evidence
`docs/evidence/crypto_profile_v2/memory_capture_keystream_state_scan.json`,
post-remediation verification
`docs/evidence/crypto_profile_v2/memory_capture_keystream_state_scan_verify.json`,
regression tests `tests/test_memory_keystream_state_scanner.py`) examined
the same seven TOTP-enabled captures (617,213,952 bytes across 1,557
region members, same artifact SHA-256) for **derived decryption
material**, the class not reachable by any secret-value scan: ChaCha20
keystream itself, the Poly1305 one-time MAC key, the 64-byte RFC 8439
initial-state block layout (constants||key||counter||nonce, which embeds
the key verbatim), artifact-local TOTP gate intermediates (RFC 6238
HMAC-SHA1 digests for the counters in effect at each capture, +-4 steps),
and provisioning-input fragments in the extended classes (UTF-16LE/BE
windows of canonical hex/text forms and lower/uppercase hex of
overlapping 8-byte raw windows, for secret inputs <= 1,024 bytes).
Keystream needles were recomputed from the artifact's embedded NXAE2
envelope (nonce `eb2239487f72a329d9d838ed`, ciphertext 309,480 bytes =
4,836 blocks); the payload purpose key was derived through the emitted
HKDF schedule and **proven correct by verifying the envelope's Poly1305
tag before scanning** — zero-hit results on these needles are not
vacuous. Positive control passed.

**Methodology correction — ciphertext/keystream coincidence.** The
first version of this scan reported 9 keystream-block and 108
keystream-fragment hits. Post-review analysis identified a coincidence
class: the payload plaintext contains large zero regions, and where
plaintext is all-zero the ciphertext equals the keystream byte-for-byte
(ct = pt XOR ks). A memory pattern matching such a keystream span is
indistinguishable from a copy of the envelope's own ciphertext, which
legitimately resides in memory. 80 of the 4,836 ciphertext blocks are
ciphertext-identical to keystream blocks. The scanner now drops any
keystream needle whose bytes appear in the envelope ciphertext (13
needles excluded for this artifact; recorded as
`envelope.ciphertext_coincident_needles_excluded`) so a remaining hit
can only be genuine derived-material residue. Re-scanning the original
captures with corrected needles (a pure-function re-analysis of
preserved evidence) yielded **zero keystream hits in every class** —
the earlier numbers were ciphertext copies, not keystream residue.
The Poly1305 one-time key can never coincide this way (counter-0
output is consumed as the MAC key, never XORed into ciphertext), so
the OTK findings below are unaffected by the correction.

**Results — corrected:**

- **Poly1305 one-time key (genuine residue, since remediated)**: the
  0.38 s and 0.49 s pre captures each held one copy of the 32-byte
  Poly1305 one-time key (ChaCha20 block-0 output first half) — a real
  decryption-equivalent temporary surviving the open routine. The
  marker capture held zero.
- **Keystream**: zero hits in every capture after ciphertext-coincident
  needles are excluded.
- **Full 64-byte state blocks**: zero hits in every capture — no
  surviving constants||key||counter||nonce layout copy.
- **TOTP intermediates**: zero HOTP digest hits across all captures;
  zero TOTP-seed raw/base32 hits.
- **Provisioning-input fragments in extended classes**: hex-of-raw
  overlapping-window fragments of release-pin, seal/table shard,
  licence material, and licence key-material were found in every
  capture (counts unchanged by the correction) — but every hit is a
  substring of the canonical hex-text input copies the committed v3
  scan already documents as positive residue; **zero UTF-16LE/BE
  fragments of any input**.

**Remediation and verification.** The OTK residue traced to
`_nx_v2_open_with_key` and the emitted `_nx_aead_*` helpers
(`obfuscator/core/crypto_profile_v2.py`,
`obfuscator/core/artifact_aead.py`), which materialised each 64-byte
keystream block — including block 0, whose first 32 bytes are the
Poly1305 key — as immutable `bytes` temporaries that CPython cannot
wipe. The emitted source now packs blocks into a caller-owned 64-byte
`bytearray` (`_nx_aead_block_into`), reused for both the block-0/Poly1305
key derivation and the XOR pass and wiped in a `finally` block, so no
immutable keystream object is ever created (the Rust runtime already
scrubs via `ScrubOnDrop`; only the pure-Python path leaked). A fresh
seven-capture run against the rebuilt artifact
(SHA-256 `684a8817…`, 687,181,824 bytes) scanned with the corrected
needles found **zero Poly1305-OTK copies, zero keystream, zero state
blocks, zero HOTP digests** — every derived-material class eliminated —
while the provisioning-input hex-text residue class reproduced
unchanged (expected; that residue is the documented input-copy
persistence, not decryption temporaries).

**Bounded limitation.** The ChaCha `initial`/`state` word lists inside
the emitted block function remain Python `int`s, which are
unwipeable; a 64-byte state-block layout (the only form scanned that
embeds the key) is never materialised contiguously by the fixed code
and remained zero in all captures, so the residual risk is confined to
scattered 4-byte word objects with no demonstrated contiguous-form
recovery path.


## 9. Controlled CPython allocator-liveness/residue experiment (2026-12-22)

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
