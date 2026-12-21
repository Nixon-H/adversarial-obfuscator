# Memory-Forensics Results — `nx-crypto-v2`

**Status:** operator-side, single-host, three-timing-point freeze capture of a
sample v2 artifact; bounded exact-byte scan. Internal evidence only; no
independent replication. Raw capture archives are operator-local and not
committed; only derived counts/booleans are in
`docs/evidence/crypto_profile_v2/memory_capture_summary.json`.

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
  published; only counts/booleans are recorded.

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

Captures:

| Label | Trigger | Launch-to-capture | Frozen processes | Regions | Dumped bytes | Archive files |
|---|---|---:|---:|---:|---:|---|
| pre-wipe-0.35 | fixed 0.35 s delay | 0.3505 s | 3 | 295 | 109,936,640 (~109.9 MB) | core.p0/p1/p2.gz |
| pre-wipe-0.45 | fixed 0.45 s delay | 0.4505 s | 3 | 295 | 109,936,640 (~109.9 MB) | core.p0/p1/p2.gz |
| payload-marker | wait marker + 0.05 s | 0.5688 s | 3 | 302 | 110,850,048 (~110.9 MB) | core.p0/p1/p2.gz |

Payload marker appeared around 0.53 s after launch in a separate timing
probe; the payload-marker capture is after the loader finished decrypting and
started the payload (`V2_CAPTURE_PAYLOAD_RUNNING` marker text observed in
captured memory).

## 3. Results

Exact-byte scan results from `memory_capture_summary.json`:

| Needle | pre-wipe-0.35 | pre-wipe-0.45 | payload-marker |
|---|---:|---:|---:|
| root PRK raw 32 B | **1 hit, 1 member, anon `rw-p` worker** | **1 hit, 1 member, anon `rw-p` worker** | **0** |
| purpose key raw 32 B | **1 hit, 1 member, anon `rw-p` worker** | **1 hit, 1 member, anon `rw-p` worker** | **0** |
| raw key raw 32 B | 0 | 0 | 0 |
| root/purpose key hex/base64 | 0 | 0 | 0 |
| build id text (positive control) | 6 members across 3 cores | 6 members | 5 members |
| payload marker text | 0 (payload not started) | 0 | **present in 2 members** (text/encoded representation) |

Interpretation:

- At both pre-wipe timing points the mutable root PRK and derived purpose key
  byte sequences exist raw in one anonymous writable worker region. This is
  the expected live-buffer window during derivation/decryption in CPython;
  v2 does **not** achieve zero key residue before the wipe points. The raw
  combined key itself was not found, consistent with shares/raw being wiped
  after root derivation in the tested run.
- At the payload-marker capture (loader finished open, purpose key wiped in
  `finally`, root wiped before memfd/dlopen), no exact root/purpose key bytes
  were found in the captured regions. This is a bounded negative result on
  one host/time, not proof of absence at all timings or on all hosts.
- Positive controls: build id text was found across all cores; payload marker
  text was found only in the post-marker capture; the scanner detects known
  byte patterns and distinguishes pre/post payload execution.
- The capture artifact's payload did not contain a target application secret
  or output vector (it is a synthetic sleeping demo); therefore this run
  says nothing about historical target-secret/vector presence. Historical
  C9 findings remain separate.
- Compared with historical G2 captures at +0.85 s (raw native-blob effective
  key found in one pre-wipe worker region), v2 reduces the post-decrypt
  purpose-key lifetime to one open call with a `finally` wipe and removes
  legacy mask copies, but the pre-wipe window remains and CPython immutable
  temporaries remain unwipeable. The profile therefore claims a narrowed and
  measured window, not guaranteed zeroisation.

## 4. Limitations and threats to validity

- One host (Linux x86-64, kernel 7.3.4), one v2 artifact, three capture
  timings; no timing sweep at fine granularity and no multi-host replication.
- User-namespace CAP_SYS_PTRACE capture, not true host-kernel privilege;
  privileged local administrator/kernel attacker is outside the local
  attacker model. Historical paper language corrected to avoid
  "kernel-privileged".
- Exact-byte scan only: cannot detect transformed/encoded/partial copies or
  infer absence of all residue; allocator freed memory may contain fragments.
- Capture freezes whole process tree and kills it; payload never completes;
  production run may have different timing/memory layout.
- No eBPF/perf tracing was available/used; untested.
- Raw captures are operator-local and contain runtime secrets/memory; not
  committed. Only derived counts/booleans published.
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
```

The capture script automatically re-execs under `unshare -Ur` when the current
namespace lacks CAP_SYS_PTRACE; if user namespaces are unavailable it will
fail closed/skip (no unprivileged guarantee). The capture payload should be
built separately with the default native-only profile; the committed demo payload
(`examples/crypto_v2_demo.py`) exits too quickly for reliable marker capture.
