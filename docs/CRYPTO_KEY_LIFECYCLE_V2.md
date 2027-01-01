# Key Lifecycle and Secret Handling V2 — `nx-crypto-v2`

**Status:** implemented; measured on one host at documented timings; internal
analysis only; independent review NOT performed.

This document specifies where key material is created, transferred, stored,
used, and wiped in the v2 profile, and states honestly what cannot be wiped in
Python. Historical G2 (`nx-g2-nxs1-v1`) remains unchanged and is documented
separately in `docs/CRYPTO_REVIEW.md` and the paper's C9/C12 claims.

## 1. Key hierarchy

```
per-build raw key (32 B, build entropy authority; split-bootstrap shares carry raw^R)
  + optional secret factors:
      licence key_material (UTF-8 bytes, when licence-bound)
      operator seal shard canonical lowercase hex ASCII bytes (when bound)
      operator table shard canonical lowercase hex ASCII bytes (when bound)
      release pin decoded 32 bytes (when pin-bound)
  + public salt input: build_id (UTF-8 inside a domain-separated salt hash)
        |
        v
root PRK (32 B) -- held in mutable bytearray in loader BLOB_KEY/_NX_EFF_KEY
        |
        +-- HKDF-Expand(purpose="native-payload", context=<platform context>) -> 32 B payload key
        |       used only for one NXAE2 envelope authentication/decryption
        |       wiped in finally immediately after open
        |
        +-- HKDF-Expand(purpose="artifact-metadata", context=<manifest context>) -> 32 B metadata key
                used at build time for HMAC-SHA256(metadata_mac)
```

The exact HKDF formulas and envelope AAD are in `docs/CRYPTO_ENVELOPE_V2.md`.
Secret factors are never placed in AAD, manifests, logs or error messages;
only the public context and binding presence flags are emitted.

### Factor sources and validation

| Factor | Build source | Runtime source | Presence / validation |
|---|---|---|---|
| Per-build raw key | `_build_bytes("pipeline.hybrid.blob-key", 32)`; encoded as base64 XOR shares of `raw ^ R` if split-bootstrap armed | `_BLOB_S0`/`_BLOB_S1` base64 strings decoded to bytearrays, XORed, split-bootstrap mask R XORed back in | 32-byte length check; shares reconstruct raw key; split-bootstrap failure funnels through `_nx_kill` before use |
| Licence material | Licence token `payload.key_material` (verified token) when `licence_bound`; passed as generator `seal_salt`; encoded UTF-8 in HKDF factor | `_nx_licence_key()` reads pinned token from `NIXON_LICENCE`/local candidates, returns `key_material` string; encoded UTF-8 | Presence flag in context; missing/wrong material yields different PRK and AEAD failure; not embedded |
| Operator seal/table shards | `NX_SEAL_SHARD` / `NX_TABLE_SHARD` env at build; validated as exactly 64 hex chars + byte-diversity floor; canonical lowercase hex ASCII in HKDF factor | `_nx_operator_secret()` prefers file channels (`NX_*_SHARD_FILE`, artifact-adjacent file, cwd file) then legacy env; same validation; canonical lowercase hex ASCII in HKDF factor | Presence flags `operator_bound` in context; malformed/weak shard raises ValueError; unbound build ignores ambient shards |
| Release pin | `NIXON_RELEASE_PIN` at build; exact 64 hex / 32 bytes, signing-public-key reuse rejected; decoded bytes in HKDF factor; only commitment embedded | Runtime prefers `NIXON_RELEASE_PIN`, legacy `NIXON_PROVENANCE_PUBKEY` only when preferred unset; exact 64 hex validation and pin factor; provenance commitment gate also runs | `pin_bound` flag in context; missing/malformed/wrong pin fails closed; raw pin never embedded |
| Build id | `_build_token_hex("pipeline.hybrid.build-id", 8)` (16 hex chars) or test-supplied build id | Embedded `_NX_BUILD_ID`; used in root salt and context map | Public identifier; tampering changes PRK/context and fails authentication |

Note: the legacy SHA-256 mask functions in `obfuscator/key_emit.py` remain for
the v1 profile and historical compatibility; v2 calls `root_prk` /
`derive_purpose_key` instead. v2 build validation rejects malformed shards/pin
using the same key_emit parsers.

## 2. Build-time lifecycle

1. Native payload is compiled to a platform object file in memory.
2. Raw key comes from the build entropy authority. Unseeded builds draw fresh
   `secrets` material; configured-seed builds derive it deterministically
   (seed reuse remains a disclosed risk).
3. Build generator resolves secret factors from the build environment/token;
   validates shards/pin; computes `root_prk`.
4. For each included platform:
   - builds canonical context for `native-payload` with platform/build id/
     artifact class/customer-salt digest/binding flags;
   - derives the platform/context purpose key in a mutable bytearray;
   - calls `seal_envelope` with a fresh `secrets.token_bytes(12)` nonce and
     the `cryptography` ChaCha20Poly1305 backend;
   - records non-secret envelope metadata in the manifest sink.
5. Purpose key mutable copy is zeroed in a `finally` block in
   `seal_with_root_random`.
6. Root PRK is used for metadata MAC (distinct purpose/context), then local
   build metadata is attached to manifest `crypto`.
7. The artifact embeds XOR shares (or shares of `raw^R` with split-bootstrap
   fragments), public context map, public profile constants, and the NXAE2
   envelope. Raw key, root PRK, purpose keys, secret factors, pin and shards
   are not embedded (except the historical client-key ceiling: XOR shares +
   split-bootstrap fragments are all in the one artifact, so an unbound
   artifact holder can reconstruct the raw key; v2 does not claim otherwise).

The build process keeps intermediate key bytes in Python objects; build-host
memory is assumed operator-controlled. Build-side zeroization is best-effort,
not a hardware guarantee.

## 3. Runtime lifecycle and memory ownership

### Import / reconstruction

- The emitted loader defines `_nx_key_reconstruct()`; v2 branch:
  1. reads XOR shares as bytearrays (`_s0`, `_s1`); combines to `_raw`
     bytearray; split-bootstrap hook XORs R into `_raw` and wipes its own
     temporary.
  2. `_nx_v2_reconstruct_root(_raw)` collects/validates external factors into
     bytearrays where mutable (licence UTF-8 buffer, shard hex buffers, pin
     bytearray, root raw buffer), calls `_nx_v2_root_prk`, returns a new
     `bytearray` PRK.
  3. wipes `_lic_buf`, `_seal_buf`, `_table_buf`, `_pin_buf`, `_root_buf` in
     `finally`; outer branch wipes `_s0`, `_s1`, `_raw` in `finally`.
  4. `try: _nx_mlock(_key)` (best-effort RLIMIT_MEMLOCK).
  5. returns mutable `bytearray`; assigned to `BLOB_KEY` and `_NX_EFF_KEY`
     (aliases to the same buffer, not copies).
- Environment strings (`os.environ[...]`, licence JSON strings) and token
  text are immutable CPython `str` objects; v2 cannot wipe them. Prefer file
  channels for operator secrets where available (supported by existing
  `_nx_operator_secret`).

### Use during native open

- `_load_native` determines platform key `blob_key` (`linux`/`windows`/
  `darwin`/`android`) and selects expected canonical context from
  `_NX_CRYPTO_CONTEXTS` (embedded map).
- For each decoded candidate envelope, `_nx_v2_open_native(_cand,
  _NX_EFF_KEY, expected_context)` calls `_nx_v2_open_envelope`:
  1. `_nx_v2_derive_key(root_prk, "native-payload", expected_context)` outputs
     32 bytes into a mutable `bytearray` purpose key.
  2. `_nx_v2_open_with_key` parses/validates the NXAE2 header and compares
     context (constant-time compare), then computes the Poly1305 tag and
     verifies with `hmac.compare_digest` before decrypting.
  3. On success, decrypts in-place into a new mutable `bytearray` of
     plaintext length (no full immutable plaintext copy created by this
     function); ChaCha20 keystream blocks are short-lived 64-byte `bytes`
     locals and Poly1305 key is a 32-byte temporary.
  4. `finally` zeros the mutable purpose key `_purpose_key` in place.
- On any parse/auth/context failure the function raises before plaintext
  output; the loader's v2 path is strict native-only (no fallback) and exits
  78 without executing payload.
- After successful decrypt: `_nx_mlock(blob_data)`, strict native-only branch
  calls `_nx_zeroize_key_material()` which zeroes `BLOB_KEY`/`_NX_EFF_KEY`
  via `ctypes.memset` before memfd creation and `dlopen`. `_load_native`'s
  outer `finally` calls `_nx_zeroize_key_material()`, `_nx_wipe(blob_data)`,
  `_nx_munlock_all()`, closes fd/unlinks any non-Linux temp path.
- Linux uses `memfd_create` (`MFD_CLOEXEC`) and writes `blob_data` via
  memoryview; no filesystem directory entry in the intended path. Error paths
  close fd and wipe key in outer finally.

### Wipe coverage table

| Buffer / copy | Type | Wipe mechanism | When | Notes |
|---|---|---|---|---|
| `_BLOB_S0`, `_BLOB_S1` decoded shares | bytearray | `_nx_wipe` (ctypes.memset) | finally of `_nx_key_reconstruct` | Original base64 literals are Python `str`, immutable, remain in source/co_consts; embedded by design |
| XOR-combined raw + split mask buffer `_raw` | bytearray | `_nx_wipe` | finally of v2 branch | Split mask temp in hook wiped |
| Licence UTF-8 buffer, canonical shard hex buffers, pin bytearray, root buffer copy | bytearray | `_nx_wipe` in `_nx_v2_reconstruct_root` finally | after root derivation | Source env strings/token strings immutable and not wiped |
| Root PRK (`BLOB_KEY`/`_NX_EFF_KEY`) | bytearray | `_nx_zeroize_key_material` via ctypes.memset | in `_load_native` before memfd/dlopen (strict branch) and outer finally | Still exists from import until zeroize; immutable intermediate copies from HMAC/SHA/hashlib cannot be wiped |
| Purpose key | bytearray | explicit zero loop in `_nx_v2_open_envelope` finally | immediately after open attempt (success or failure) | Derived only at open time; not stored in globals |
| Decrypted native ELF `blob_data` | bytearray | `_nx_wipe` in outer finally | after payload/dlopen/success or error | Held in mutable buffer; dlopen/memfd loads copy into process mappings; wiped after loader finish |
| HKDF/Poly1305/HMAC digest temporaries | immutable bytes/ints | not reliably wipable in CPython | — | Documented residual; allocator may retain copies |
| Environment secrets / token JSON text | immutable str | cannot wipe in Python | — | Assumed operator-controlled runtime; file channels preferred |
| `blob_data` in memfd/dynamic loader memory | kernel/process memory | OS process teardown; outside Python control | — | Privileged observer can read it during execution |

## 4. Error, exception, signal, fork, swap, core, debug paths

- **Authentication/parse failure**: purpose key wiped in `finally`; root PRK
  wiped in loader `finally`; strict v2 artifact exits 78 without payload; no
  fallback.
- **Malformed/missing operator shard or release pin**: validation raises
  before root derivation returns; mutable buffers wiped in `finally`; strict
  loader fails closed (provenance pin gate may exit 137 earlier).
- **Split-bootstrap failure**: `_NX_SB_FAILED` set; kill ladder fires before
  decrypt (`_nx_kill` wipe + exit 137).
- **Fork guard / launch checks / dumpability**: existing loader emits
  memguard/fork/launchguard snippets before key derivation; `PR_SET_DUMPABLE=0`
  and `RLIMIT_CORE=0` reduce casual external dumps; fork child inherits
  non-dumpability. These do not stop a kernel/namespace privileged observer.
- **mlock**: attempted on shared shares/key and decrypted `blob_data`; limited
  by `RLIMIT_MEMLOCK`; failure is fail-soft and recorded in loader state.
  mlock does not encrypt memory or prevent root/privileged reads, and cannot
  cover every CPython copy.
- **Swap/core**: core limits/dumpable hardening are emitted; mlock only
  covers specific buffers; swap encryption is host responsibility.
- **Signal/crash**: `finally` blocks run on Python exceptions/SystemExit;
  hard SIGKILL/os._exit bypasses Python finally, leaving memory to OS
  teardown/allocator; no hardware guarantee.
- **Debugging/tracing/diagnostics**: loader quiet exception handling; v2
  errors do not include key bytes/secrets; launch/tracer guard detects common
  instrumentation; privileged tracing remains outside boundary.
- **Fork behavior**: loader runs payload in fork child with inherited
  non-dumpable state; parent process tree contains loader processes; captures
  froze 3 processes.
- **Concurrent/re-entrant use**: module functions have no shared mutable key
  state beyond loader globals; builds use thread-safe build entropy authority
  counters and fresh nonces. Re-entrant loader execution is not a supported
  attack-resistance claim.

## 5. Measured memory exposure (summary)

Detailed evidence: `docs/CRYPTO_V2_MEMORY_FORENSICS.md`,
`docs/evidence/crypto_profile_v2/memory_capture_summary.json`,
`docs/evidence/crypto_profile_v2/memory_capture_context_scan.json`,
`docs/evidence/crypto_profile_v2/memory_capture_production_summary.json`,
`docs/evidence/crypto_profile_v2/memory_capture_production_context_scan.json`, and
`docs/evidence/crypto_profile_v2/CPYTHON_ALLOCATOR_RESIDUE.md`.

On one Linux x86-64 host, an unbound v2 sample artifact (595,106 bytes,
split-bootstrap armed, capture payload sleeps after start) was frozen with
user-namespace `CAP_SYS_PTRACE` in 15 captures spanning 0.10--0.60 s after
launch (plus repeats and marker-triggered captures). The principal exact-byte
result was:

- root PRK exact bytes present from 0.10 through 0.50 s (one capture at 0.10 s
  had root only; purpose key joined from 0.15 s onward);
- Linux purpose-key exact bytes present from 0.15 through 0.50 s;
- no exact secret-key hits at 0.55 s, 0.60 s, or after the payload marker in
  that sweep;
- raw combined key absent throughout; build-id/payload-marker positive-control
  text behaved as expected.

A positive-controlled context-aware rescan examined 1,651,920,896 bytes across
those 15 captures. It found 21 secret exact full copies total (11 root PRK and
10 Linux purpose-key copies), all pre-wipe. All 525 overlapping 8-byte raw
fragment hits were windows contained in those full copies; there were zero
partial-only overlapping raw fragments, zero overlapping canonical encoded
fragments (hex16/base64-12 widths), zero independent padded base64/base64url
encodings of overlapping raw 8-byte fragments, and zero copies in the scanned
reversed-raw, lower/upper hex, base64/base64url, spaced/colon hex, or
UTF-16/UTF-32 LE/BE hex/base64 forms. All exact secret copies were 16-byte
aligned at inferred allocation boundaries after nearby `str`/length-1 `tuple`
object-shaped headers. That allocation context is heuristic same-host CPython
shape evidence, not object-liveness or allocator free-list proof.

A separate single-host pin+shard-provisioned spot check (unsigned manifest,
no licence/chain/signing) captured 0.35 s, 0.45 s, and post-marker states.
Its schema-v2 context scan examined 331,374,592 bytes and found root PRK +
Linux purpose-key exact copies at 0.35/0.45 s (four key-material exact full
copies total), 100 overlapping raw fragments exactly contained in those
copies, zero partial-only raw/encoded key-material fragments, zero scanned
transformed key-material copies, and no key-material hits post-marker. The
expanded scan also measured provisioning-input residue: one exact raw
release-pin copy per capture including post-marker; 8/8/7 canonical lowercase
pin hex-text copies; zero raw seal-shard copies; and 7/7/6 canonical
lowercase shard hex-text copies at 0.35/0.45 s/post-marker. All encoded
fragments were contained in those full hex copies; no partial-only raw or
encoded provisioning-input fragments were found.

A fuller-production single-host spot check then combined a signed
artifact/manifest, licence-token key material, a local py-evm/eth-tester
chain gate over loopback JSON-RPC, release pin, and both operator shards (no
TOTP; no public-chain/production RPC). Correct provisioning succeeded in
10/10 startup/run samples (median 0.5779 s), while missing/incorrect pin and
missing-licence controls failed closed. Its three captures scanned
345,591,808 bytes at 0.359/0.470 s/post-marker. The key-material pattern was
unchanged in substance: four exact root/purpose copies pre-marker, zero
scanned transformed key-material copies or partial-only key-material
fragments, and no key-material hits post-marker. Provisioning inputs again
persisted beyond that key-material boundary: three exact licence-material
input copies in every capture including post-marker, one exact serialized
licence-token copy in every capture, one exact raw pin copy in every capture,
and 7/7/7 pin, 6/6/6 seal-shard and 6/6/6 table-shard canonical lowercase
hex-text copies at pre1/pre2/post-marker. All overlapping
raw/encoded input fragments were contained in those full copies; no
partial-only input fragments were found.

Interpretation remains deliberately narrow: root PRK exists from loader import
until zeroize; purpose key exists from derivation through open and is wiped in
a `finally`. v2 shortens and measures the mutable-key window but does not
prove erasure. Absence after 0.55 s/post-marker is bounded pattern evidence
for these captures only, not a guaranteed zeroisation timestamp. A controlled
CPython allocator probe (24 captures, 491,356,160 bytes scanned) found exact
synthetic-key residue at the recorded freed immutable-`bytes` payload in 6/6
minimal/GC captures with zero-refcount/type/length residue shape, while an
intentional same-size reuse workload eliminated hits in 3/3 captures and
wiped-`bytearray` arms had zero hits in 6/6 captures. This validates the
liveness/residue boundary but does not classify artifact hits or prove loader
erasure. The scan target set is the raw combined key, root PRK, purpose keys,
and non-empty supplied provisioning inputs; the pin+shard spot check measured
release-pin/seal-shard residue, and the fuller-production spot check
additionally measured licence-material/table-shard residue and exact
serialized licence-token copies. TOTP seed/code and non-exact/parsed
licence-token representations remain unmeasured in this evidence.
Multi-host replication, TOTP-enabled/public-chain production configuration,
finer timing, remaining unexamined encoded/partial representations and
key-schedule state, and independent reproduction remain open. Raw capture
archives are operator-local and not committed; only derived
counts, offsets, context metadata and input archive/index hashes are recorded.

## 6. What cannot be reliably wiped

- CPython immutable `bytes`/`str` objects (HMAC/SHA output digests, base64
  strings, environment strings, token JSON text, `bytes.fromhex` temporaries
  inside library calls).
- Interpreter allocator free-list retention and general heap copies; a
  process memory dump can find freed/copies.
- OS-level copies: swap, hibernation, core dumps (mitigated but not
  eliminated), ptrace/kernel/namespace privileged readers, hypervisor
  snapshots, memory deduplication, crash reporters.
- Native module bytes after `dlopen`/memfd staging; the OS loader copies
  code/data into executable mappings; code pages and loaded native data
  remain by design for execution.
- Build-host temporary copies and shell/CI logs (operator hygiene required;
  profile does not embed secret factors in artifact/manifest).
- Anything in a fully hostile client/host. The objective is reduced window +
  documented residual risk, not guaranteed erasure.

## 7. Key rotation guidance

- Rebuild with a fresh per-build raw key (unseeded build default) and new
  build id; this rotates root PRK and payload key. v2 nonce is fresh per
  envelope; explicit rotated keys are supported by passing a new raw key and
  build id in build inputs.
- If a release pin/licence/shard is rotated, rebuild the artifact with the new
  factor values; old artifacts require old factors.
- Do not reuse a configured build seed across unrelated releases; treat it as
  keying material (docs/SEED_ARCHITECTURE.md).
- For emergency rotation, publish a new manifest/artifact with new build id
  and signing provenance; revocation remains an operator distribution
  problem (existing manifest pin/validity machinery applies).
