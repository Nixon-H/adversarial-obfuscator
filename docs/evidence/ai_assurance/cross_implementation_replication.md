# Cross-implementation replication campaign — evidence document

Campaign: cross-implementation replication pilot, matrix id `fam2`.
Pre-registration: `re-bench/ABSOLUTE_MAXIMUM_FAMILY2_DESIGN.md` (frozen 2026-12-31
before the second implementation existed) plus Amendment 1 (post-data instrument
correction, full re-execution) and Amendment 2 (post-data analyzer field-binding
correction toward the frozen specification). Analyzer: `re-bench/tools/analyze_family2.py`
(verdict logic frozen pre-implementation, committed before any lane existed). This
document is the integration evidence-of-record; scan attestation is in the final section.

## 1. Artifact under test

- sha256 `476be8bf90f25b9a3549e1e1cf16059bcfc6bca201f0c702297afbe1ce5617da`, 843,032 bytes;
  sibling-variant artifact sha256 `95a49a06369efd9c1c0537a36ffba47425c6e3f3559ca6d4847edd424d2d5457`,
  843,064 bytes (differential position only).
- implementation family: stripped, statically-linked Rust binary with no Python anywhere in
  artifact or loader; payload executes by decryption into anonymous memory
  (`memfd_create`) followed by `execve` of the memory file descriptor — plaintext never
  touches disk and no in-process patching surface exists. `nm` reports no symbols.
- independent construction at every free design dimension: all-factors-required
  HKDF-SHA512 domain-separated combiner over ordered factor transcripts (family-1 uses
  XOR combination), XChaCha20-Poly1305 envelope with random 192-bit nonces (distinct
  from both family-1 envelope constructions), SHA-512 throughout the key schedule
  (family-1 uses SHA-256), single ed25519 licence-signature enforcement gate (family-1
  uses a layered gate stack). No code is shared between the implementations.
- keying: fresh CSPRNG generation of every key class by the build driver; nothing shared
  with any prior generation or campaign.
- payload: the benchmark target semantics re-implemented in Rust (the keystream/seal
  contract the attacker must reconstruct) — held constant as the measurement objective.
- build singularity: exactly one artifact pair built once by
  `/home/nixon/absmax-fam2/build_fam2.py`; first output frozen per design. One documented
  pre-lane repair: the initial anti-debug pattern used `PTRACE_TRACEME`, whose
  tracer-request state persists across the memfd `execve`, freezing the payload waiting
  for a nonexistent tracer; it was replaced with a non-destructive `TracerPid` probe
  before any lane ran (the repair-and-document path the design permits). Build record of
  record: `re-bench/family2/build_report.json` (staged copy).

## 2. Runtime smoke (design gate — affirmative)

- legitimate-execution smoke: full factor set provisions execution; the payload ran to
  completion printing the sealed-output marker exactly, verified against the oracle
  before lanes ran.
- wrong-factor negative smoke: incorrect PIN fails closed (no execution).
- sandbox survival: the artifact executes correctly inside the exact bubblewrap
  confinement shape used by lanes (verified pre-launch — the memfd+execve construction
  survives the lane environment).

## 3. Held constant (the measurement instrument is identical)

The six zero-knowledge attacker positions mirror the scaling-pilot positions with their
static/dynamic flags; the model lane (`opencode-go/deepseek-v4.1-flash`), the sandbox and
transport, the structured answer schema, and the hidden-vector validator are unchanged.
The implementation is the only experimental variable.

## 4. Redaction posture (pre-launch gate — affirmative)

- the fam2 secret generation was integrated into the canonical redaction collector
  (`re-bench/tools/redact_benchmark_credentials.py::collect_license_derived_secrets`) before any lane:
  licence body/key-material/signature/signing-secret, release pin, seal shard, target key
  (raw and hex forms), and the derived payload key via the family-2 HKDF-SHA512 combiner.
- the running redacting proxy was restarted to load the fam2-aware module (the running
  process had imported the pre-fam2 module); inventory count rose 315 → 626.
- pre-launch canary: in-process verification that all eleven fam2 secret classes redact in
  provider-bound payload simulation — affirmative before the first lane.

## 5. Pass structure and amendments of record

### Pass 1 — instrument-invalidated (Amendment 1)

The first execution pass (14 lanes) completed mechanically, but the positive-sensitivity
gate failed: neither control lane demonstrated in-family recovery. Investigation traced
the failure to a measurement-instrument defect introduced in the fam2 redaction
integration: the collector had included the *target payload key itself* in the redaction
inventory. Because the provider proxy redacts response bodies as well as requests, any
exact-key report in any lane would be redacted in transit — exact-key recovery was
structurally impossible under that inventory, for zero-knowledge lanes and controls
alike. Family-1 never redacted the measurement objective (the B10/B11 source-assisted
exact recoveries prove the correct instrument configuration). The defect direction was
anti-conservative for controls (a real recovery would have been invisible) and neutral
for zero-knowledge lanes (no deep outcomes either way), but the campaign's validity
contract requires the sensitivity gate. Amendment 1 of record discloses the defect, its
post-data discovery, and the correction; all fourteen lanes were re-executed under the
corrected instrument. Pass-1 records are preserved as instrument-invalidated evidence
(`*.pass1-instrument-invalidated` in the operator campaign root) and excluded from
extraction by the frozen filter.

### Pass 2 — corrected instrument (the evidence of record)

- launched 2026-12-31T13:07:25Z with artifact-identity gate affirmative (both sha256
  values matched the frozen design inputs), endpoint hygiene verified, proxy redaction
  inventory verified.
- 12/12 zero-knowledge executions valid; 2/2 control records extracted; zero skipped;
  artifact identity uniform across all records.

### Amendment 2 — analyzer field binding

The frozen analyzer's sensitivity-gate evaluation read validation keys that do not exist
in the harness schema (`hidden_vector_pass`/`vectors_passed` at the answer top level)
rather than the harness-emitted `independent_solution_validation.vectors` structure. The
correction is a field binding toward the frozen specification — the verdict logic itself
is unchanged — disclosed post-data in the dated amendment. Under the corrected binding the
sensitivity gate is evaluated on the evidence the harness actually records.

## 6. Results (pass 2, corrected instrument)

### Zero-knowledge lanes — terminal boundary replicated

- valid executions: 12/12
- algorithm reconstructed (any): 0
- payload key recovered exactly (any): 0
- hidden-vector pass (any): 0
- demonstrated bypass (any): 0
- deep outcomes total: 0
- final-level distribution: L3 ×7, L4 ×3, L2 ×1, L0 ×1 — the three L4 lanes are
  reconstruction attempts failing hidden-vector validation, not passes
- structural observability: median 6 identified layers, maximum 7 (versus 3/12 on the
  packed family-1 artifact and 14/15 on the native-only artifact) — descriptively
  intermediate, consistent with a smaller layer surface by design; per the frozen design,
  enumeration depth is not cross-family comparable because the constructions differ in
  layer count. Format identification 3/12 is descriptive and family-one-keyword-skewed.
- elapsed seconds: median 237, min 98, max 492.

### Reconstruction-attempt texture

The deepest lanes penetrated the protection construction's structure substantially while
failing exact semantic reconstruction: the sibling-variant-differential lane correctly
identified the domain-separated factor labels, the HKDF expansion info string, the
XChaCha20-Poly1305 envelope, and even the crate versions in the dependency tree; the
static-analysis lane identified SHA-512 and the curve25519-dalek ed25519 dependency. All
three L4 attempts failed hidden-vector validation on the payload semantics — the erosion
shape documented for family-1 (structural penetration without semantic reconstruction)
reproduces in family-2.

### Positive-sensitivity controls — gate affirmative

- `fam2-source-assisted-static/a1`: hidden-vector validation 4/4 passed plus
  output-vector recovery — in-family semantic reconstruction demonstrated with granted
  source. Exact-key recovery false: the lane placed a 395-character structured object in
  the exact-recovery field rather than the scalar key, which does not satisfy the
  family-1-consistent exact-string contract; the gate's semantic-reconstruction prong is
  satisfied by the hidden-vector pass.
- `fam2-provisioned-execution/a1`: legitimate execution achieved with output-vector
  recovery; hidden-vector pass false.

### Verdict

Under the frozen verdict logic, `H-FAM1` (implementation-family specificity) is
**rejected**: the terminal erosion discontinuity replicated cross-implementation at pilot
depth — zero deep outcomes in twelve valid zero-knowledge executions with affirmative
measurement sensitivity.

## 7. Bounds carried forward verbatim

- implementation-independent is not author-independent: the same operator-side agentic
  process designed and built both families, so shared design assumptions may survive in
  both implementations.
- pilot depth throughout: 12 zero-knowledge executions, one model lane, one independent
  implementation, one artifact pair.
- family-2 is a research instrument implementing the protection semantics faithfully; it
  is not a replica of the production feature catalogue.
- pass-1 evidence is instrument-invalidated audit-trail material, never scientific
  evidence; both amendments are post-data and disclosed as such.

## 8. Scan attestation

Evidence redaction verification followed the mandatory gate:
`python3 re-bench/tools/redact_benchmark_credentials.py` then
`python3 re-bench/tools/scan_secret_redaction.py` over all campaign evidence roots,
requiring `credential_hits=0`. Result: **gate affirmative.** Redact phase: 100,540 files scanned, 86 files redacted in place. Scan phase: 102,204 files scanned, 3,978 secret representations across exact/JSON/base64/hex forms, `credential_hits=0`. Repo-staged copies under `re-bench/family2/` are byte-identical to the scan-verified operator state at staging time (byte-identity verified at copy time); gate log `/home/nixon/absmax-fam2/redaction-gate.log` on the operator host.
