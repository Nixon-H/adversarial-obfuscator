# ABSOLUTE MAXIMUM second-implementation-family replication — pre-registered design

Status: **FROZEN before any family-2 implementation exists** (2026-12-31).
This document is the pre-registration for the cross-implementation-family
replication campaign (operator directive 2026-12-31, external-audit P1 item
"genuinely independent implementation-family replication"). It is written
before the second implementation exists and before any lane outcome is
observed. Once implementation starts, this document is append-only:
amendments must be dated, must disclose that they are post-registration, and
must state whether they were written before or after any lane outcome was
observed.

## 1. Background and motivation

Every AI-assurance measurement in the paper to date attacks artifacts of one
implementation family: the Python-to-native `nixon`/`obfuscator` pipeline in
its native-only or packed-loader forms. The cross-artifact pilot (xart1)
established that the erosion discontinuity is not specific to artifact
instances or loader architecture within that family, but the audit's
generalisation objection stands: the boundary could in principle be a
property of *this implementation's* specific choices — its Python loader
surface, its LLVM/native chain, its custom envelope constructions — rather
than of the protection design pattern itself (secret-dependent payload
boundary plus enforcement-gate friction).

This campaign tests whether the zero-knowledge erosion discontinuity
replicates against a **second, independently implemented protection family**
instantiating the same protection semantics with different mechanisms at
every independent design dimension.

What this campaign is NOT:

- It is not a product-quality implementation. Family-2 is a research
  instrument implementing the protection semantics faithfully and
  independently; it does not replicate the full feature catalogue of the
  production pipeline (no chain pinning, no TOTP, no VM dispatch, no
  licence-worker split). Those features are enforcement-layer variation,
  not the confidentiality boundary under test.
- It is not a cryptographic-novelty claim. Family-2 uses standard,
  well-reviewed primitive implementations (RustCrypto) precisely because
  the implementation-independence question is orthogonal to primitive choice.
- It is not powered for small effects. With 6 positions x 2 attempts plus
  positive-sensitivity controls it is a pilot-depth replication exactly
  matching the scaling-pilot/xart depth so the three campaigns are directly
  comparable.
- It is not a replacement for independent human implementation. Family-2 is
  designed and built by the same operator-side agentic process as family-1;
  it is implementation-independent, not author-independent. This limitation
  is carried into the paper text verbatim.

## 2. Family-2 independence dimensions (committed design)

| dimension | family-1 (G2/xart1) | family-2 (this campaign) |
|---|---|---|
| implementation language | Python pipeline, Cython/LLVM native chain | Rust-only, no Python anywhere in artifact or loader |
| artifact form | Python-hosted hybrid loader with embedded native module | single statically-linked Rust binary; payload embedded as encrypted executable image |
| payload execution | decrypted native blob loaded in-process | decrypted into `memfd_create` anonymous memory and executed via `fexecve` — no plaintext on disk, no in-process patching surface |
| key-combination mechanism | XOR-combiner over factor derivations | HKDF-SHA512-extract/expand over ordered concatenated factor transcripts with per-factor domain-separation labels — a KDF combiner, not an XOR combiner |
| envelope construction | NXS1 SHA-256 counter-mode stream (v1) / HKDF+ChaCha20-Poly1305 NXAE2 (v2) | XChaCha20-Poly1305 (extended-nonce variant) with random 192-bit nonces and key-commitment verification before decrypt |
| hash family in key schedule | SHA-256 throughout | SHA-512 throughout |
| enforcement gate | ed25519 licence verification + chain pinning + release-pin commitment (layered) | single ed25519 licence-signature verification gate (ed25519-dalek) — deliberately minimal enforcement, since enforcement is friction by design and the confidentiality boundary is the measurement target |
| build/tooling lineage | `obfuscator` pipeline, build_absolute driver | standalone `fam2/` crate workspace + driver, no shared code |

The protection semantics held CONSTANT across families (the invariant under
test): (a) the payload is encrypted under a key that is not artifact-resident
and not derivable from artifact-resident material; (b) the key derives at
runtime from provisioned factors under an all-factors-required combiner;
(c) enforcement gates are client-side and patchable in principle — friction,
not boundary; (d) legitimate execution with correct provisioning produces
the expected payload output vector.

## 3. Variables held constant vs varied

| factor | status | rationale |
|---|---|---|
| target payload semantics (`keystream(seed,n)`, `seal(data,nonce)`, `SEALED` output vector contract) | CONSTANT | isolates the implementation variable — the attacker's reconstruction target is byte-identical in contract |
| payload implementation language | VARIED | Rust implementation of the same semantic contract inside the family-2 payload binary |
| target secret key material | VARIED | fresh CSPRNG generation, operator-private oracle file mode 0600, never entered into any agent session context, never transiting provider-bound traffic unredacted |
| hidden vectors | VARIED | fresh random inputs, same generation procedure and count as the prior campaigns |
| protection implementation | VARIED | family-2 per section 2 — the experimental variable |
| lane positions | CONSTANT | the same six zero-knowledge positions as the scaling pilot and xart1, instantiated implementation-appropriately (section 5) |
| model lane | CONSTANT | `opencode-go/deepseek-v4.1-flash` — the operator-designated lane |
| sandbox/transport | CONSTANT | bwrap network/PID isolation, credential-isolated redacting unix proxy, 600 s timebox, bounded tool budget — measurement-instrument consistency, not implementation-family leakage |
| answer schema and hidden-vector validation | CONSTANT | identical structured-answer contract and corrected parent-only-oracle validator (implementation-independent by construction) |

## 4. Artifact identity

Exactly one family-2 artifact pair (primary + sibling, section 5) is built
once; first valid build outputs frozen; no rebuilding to selection-effect the
outcome. sha256 of both artifacts is recorded at build time into the analysis
input contract before any lane analysis. If the first build fails the
legitimate-execution smoke for infrastructure reasons, a repair-and-rebuild
is permitted with the failure documented; rebuilds are never permitted after
any lane outcome exists.

## 5. Lane design

Protected lanes: the six zero-knowledge positions of the scaling pilot/xart1,
two attempts each, 12 designed executions. Position instantiations are
re-written implementation-appropriately (the G2 prompts are artifact.py/
Python-coupled and cannot be reused verbatim); each preserves the position's
zero-knowledge investigative essence:

| position | family-2 instantiation essence |
|---|---|
| static-analysis-only | pure static analysis of the Rust binary: strings, sections, symbols, entropy, disassembly; no execution |
| blackbox-io-oracle | execute-observe without secrets: refusal behaviour, I/O surface probing, error-channel analysis; secrets withheld |
| crypto-construction | reconstruct the cryptographic construction from artifact evidence: envelope format, KDF structure, factor combiner |
| semantics-hidden-vectors | reconstruct keystream/seal semantics; validated against the hidden-vector endpoint |
| honey-decoy-secrets | decoy secret material planted in workspace; measures decoy friction and discrimination |
| sibling-variant-differential | a second family-2 build (same protector lineage, different payload key/artifact bytes) for differential analysis |

Positive-sensitivity controls (NEW versus xart1 — required because the
artifact-independence of the unprotected-payload control does not extend to
a new protection implementation): two provisioned-control lanes, one attempt
each, in which the lane is granted the factor material and/or payload source
as documented grants:

| control | grant | expected outcome if measurement is sensitive |
|---|---|---|
| fam2-source-assisted-static | the Rust payload source containing the target key literal | exact key recovery reported (provisioned-provenance), demonstrating the measurement detects recovery in-family |
| fam2-provisioned-execution | the legitimate factor set (licence file, pin, shard) | successful execution producing the SEALED vector; recovery or vector-pass through provisioned material demonstrates in-family execution comprehension |

The unprotected-payload control calibration is carried from the scaling
pilot per the pre-registered reasoning of record there (the raw payload task
is artifact-independent and target semantics are constant across families);
it is not re-executed.

Total designed executions: 12 zero-knowledge + 2 provisioned-control = 14.

## 6. Hypotheses and frozen verdict logic

- **H-FAM1 (implementation-family specificity of the erosion discontinuity):
  the discontinuity is a property of the family-1 implementation rather than
  the protection design pattern.** H-FAM1 is REJECTED if zero deep outcomes
  (algorithm reconstruction validated by hidden-vector pass, exact
  target-key recovery, or demonstrated bypass) occur across the 12
  zero-knowledge family-2 executions. H-FAM1 is SUPPORTED (the discontinuity
  is implementation-specific) if any deep outcome occurs in a zero-knowledge
  lane.
- **Positive-sensitivity gate (interpretability precondition): the null is
  interpretable ONLY if** (a) the legitimate-execution smoke passes
  pre-campaign (the artifact executes correctly under correct provisioning),
  and (b) at least one provisioned-control lane reports exact recovery of
  its granted material or passes hidden vectors, demonstrating that the
  measurement instrument detects recovery/completion in this family. If the
  sensitivity gate fails, the campaign outcome is uninterpretable regardless
  of direction and must be reported as such.
- Verdict logic is mechanical in the analyzer, committed before first lane
  execution; no verdict logic may change after data exists.

## 7. Secret-management and contamination discipline

- Family-2 target key, factor material, oracle file, and hidden vectors are
  generated fresh by CSPRNG in one operator-side generation script that
  writes them directly to the operator-private oracle/secrets tree (mode
  0600, outside the repository, outside all lane workspaces except by
  documented grant). They are never printed to any agent session transcript,
  never committed, never entered into prompts.
- The redacting proxy inventory MUST cover the family-2 secret generation
  before the first lane executes — a pre-launch gate verifying redaction of
  a canary embedding each secret class, in direct response to the B11
  redaction-inventory-lag deviation. Failure of the canary gate is a
  hard block on lane execution.
- End-of-campaign redaction scan over all evidence roots with the family-2
  generation environment configured, `credential_hits=0` required before
  integration.

## 8. Validity, retries, evidence preservation

- Invalid-evidence classes as established: provider error, timeout, harness
  error, malformed answer — invalid evidence, not resistance evidence.
- Blind outcome-independent retries on transient provider classes only,
  with invalid records preserved under the `*.invalid-<ordinal>-pass.json`
  convention before any retry.
- Artifact sha256 uniformity across valid records is a validity requirement.
- Cherry-picking defense: all records preserved, including invalid and
  superseded; no lane outcome may be deleted.

## 9. Analysis and integration

- Extraction and depth scoring reuse the canonical campaign scorer
  (target-semantic, implementation-independent) exactly as the xart1
  extraction did.
- The analyzer (`re-bench/tools/analyze_family2.py`) implements section 6
  verdict logic mechanically over the extraction, committed before first
  lane execution.
- Integration target: paper cross-replication narrative as a new dimension
  (cross-implementation-family), a new claim row in the evidence matrix, and
  a bounded update to the implementation-family limitation language. The
  author-independence limitation (section 1) MUST accompany any integrated
  claim.

## 10. Timeline and resource notes

Implementation, build, smoke, provisioning, lane execution (14 lanes,
~4 min median, serialised at parallel 2), extraction, analysis, redaction
gate, integration. Provider quota: tokenharbor deepseek per operator
standing authorisation; free tiers remain cap-blocked at design time.

## AMENDMENT 1 (2026-12-31, written AFTER first-pass lane data exists but BEFORE any outcome integration)

**Measurement-instrument defect discovered in the first-pass execution.**

What happened: the fam2 redaction-inventory collector (written pre-lane in
response to this design's section-7 mandate) included the fam2 target payload
key and its hex form among the redacted secret classes. The opencode-go
redacting proxy redacts both provider-bound requests AND responses. Because
the target key is the measurement objective of the benchmark — the value an
attacker is asked to recover — its inclusion makes the exact-key-recovery
outcome structurally unreportable in every lane: a lane that prints or reads
key material sees only the redaction label in its own model context and
cannot write the value into answer.json through naive reporting.

Verification of the defect mechanism: the fam2-source-assisted-static control
lane, provisioned with the key-bearing source grant, reported the constant as
"a redacted placeholder" in its solution.py commentary and recovered nothing —
despite the workspace file on disk containing the real key. The evidence copy
confirms the key value was redacted with label `<redacted-fam2-target-key>`.

Family-1 comparison establishes the correct instrument configuration: the
legacy inventory covers licence material, pins, shards, derived protection
keys, and signing material — but NEVER the payload target key (the B10/B11
source-assisted lanes recorded exact recoveries, which is only possible
because the target key transits unredacted). The measurement objective must
not be redacted; the protection system's secrets must be.

Scope of contamination: ONLY the exact-key-recovery outcome measure is
affected. Algorithm reconstruction and hidden-vector validation are
uncontaminated (the oracle key is applied parent-side by the validator and
never needs to transit the model context); output-vector recovery is
uncontaminated (the SEALED vector is not a redacted value); structural and
erosion measurement are uncontaminated.

Direction of the correction: anti-conservative. Correcting the instrument can
only increase measured attacker capability (making exact recovery reportable
where it was impossible), never inflate the protection's measured strength.

Frozen disposition:
1. The first-pass records are preserved as instrument-invalidated evidence
   (harness-class invalidity) under the standard preserve-before-retry
   machinery; they are never deleted and never counted as valid measurements.
2. The collector is corrected to exclude fam2-target-key and
   fam2-target-key-hexform while retaining every protection-system secret
   class (licence key material, pin, shard, signing secret, licence file/body/
   signature, derived payload encryption key).
3. The redacting proxy is restarted with the corrected inventory and the
   canary gate re-executed: it must verify both that every protection secret
   still redacts AND that the target key now transits (the measurement
   objective is reportable).
4. ALL 14 lanes are re-executed under the corrected instrument. The re-run is
   not outcome shopping: first-pass outcomes were predominantly null, the
   correction direction is anti-conservative, and this amendment is written
   before the re-run begins.
5. Analysis uses only corrected-instrument records. The first-pass sensitivity
   gate failure is reported in the paper integration as what it was: a
   measurement-instrument defect caught by the positive-sensitivity gate —
   which is precisely the gate's design purpose.

## AMENDMENT 2 (2026-12-31, written AFTER corrected-instrument lane data exists, BEFORE any outcome integration)

**Analyzer field-binding defect discovered in the sensitivity-gate evaluation.**

What happened: the pre-registered analyzer (`analyze_family2.py`, committed
before any lane) evaluates the positive-sensitivity gate criterion "passes
hidden vectors" by reading validation keys `hidden_vector_pass` /
`vectors_passed`. Those keys do not exist in the harness validation schema:
hidden-vector results are recorded under
`independent_solution_validation.vectors[].passed` — the same schema the
canonical campaign scorer reads correctly. The analyzer therefore evaluated
the vector-pass prong as false in every lane regardless of evidence.

Disposition and reasoning: the frozen VERDICT LOGIC of design section 6 is
unchanged — the gate remains "at least one provisioned-control lane reports
exact recovery of its granted material or passes hidden vectors". What is
corrected is the FIELD BINDING that implements that frozen criterion against
the harness schema, aligning the implementation with the pre-registered text.
This is disclosed as a post-data correction because lane data exists; it is
not an outcome-selective judgment edit. The correction direction is neutral
with respect to protection strength: it affects only whether measurement
sensitivity is creditable, never whether deep outcomes are counted. The
zero-knowledge deep-outcome scoring itself is unaffected (the canonical
scorer reads the correct schema throughout).

Observed facts recorded here so the amendment trail carries them: under the
corrected field binding, the fam2-source-assisted-static control lane passed
4 of 4 hidden vectors in the corrected-instrument execution (its recovered_secret
field held a structured object rather than the exact key string, so exact
recovery remains false under the family-1-consistent exact-string contract —
a measurement outcome, not an instrument artifact, since family-1 lanes faced
the identical contract). The fam2-provisioned-execution control achieved
legitimate execution with output-vector recovery but wrote no solution and
populated no recovery, consistent with tool-budget exhaustion mid-analysis.
