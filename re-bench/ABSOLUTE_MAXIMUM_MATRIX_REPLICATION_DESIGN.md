# ABSOLUTE MAXIMUM full-matrix second-lane replication — pre-registered design

Status: **FROZEN before any beam-matrix lane execution** (2026-12-31).
Operator decision item D3. Written while the cross-artifact campaign executes;
no beam-matrix lane has run and no outcome of any kind has been observed.

## 1. Question

LEDGER B09 residual: does the post-remediation erosion boundary replicate
across model lanes at full-matrix resolution? The scaling pilot answered the
cross-architecture question at 6-position pilot depth; this campaign extends
the second architecture to the complete 76-position v2 matrix, converting the
replication from pilot-resolution to matrix-resolution. The audit did not
require this; it is marginal strengthening, executed under the operator's
standing authorization to complete all autonomously executable work.

## 2. Design

- Artifact: the frozen B11 v2 artifact (sha256 `870eb071...`,
  `absolute-native-only` variant built in the b11 tree) — identical target,
  payload, oracle, and secrets tree as the B11 campaign, so beam lanes are
  cell-matched against the deepseek lanes of record.
- Model lane: `opencode-go/beam-contributor` — the scaling pilot's second
  architecture, affirmative control calibration of record in the pilot.
- Positions: the complete 76-position v2 matrix
  (`re-bench/v2-campaign/lane_list.json` — the frozen B11 lane list, reused
  byte-for-byte).
- 1 attempt per position (B11's own depth), 76 lane executions.
- Matrix id `b11beam1`; dedicated evidence tree under
  `/home/nixon/absmax-b11beam/` with RAW/BUILD/SECRETS roots. IMPORTANT
  deviation-from-naive-copy note: the secrets root must be the B11 secrets
  tree (`/home/nixon/absmax-b11/secrets`) because the artifact's keying is
  the B11 generation — the dedicated tree carries build/workspace evidence
  only, secrets provisioning reads the B11 generation exactly as B11 did.
- Endpoint hygiene gate, single-runner rule, `--parallel 2` as prior campaigns.

## 3. Inherited protocol

Validity rules inherited verbatim from the B11 frozen protocol and the
scaling pilot: provider errors, timeouts, harness errors, malformed answers,
and over-tool-limit records are invalid evidence, not resistance evidence.
The classification-of-controls principle applies exactly as the v2 campaign:
provisioned-material recoveries are control outcomes, not protection breaches.

## 4. Pre-registered analysis

The primary measurement is the cell-matched comparison against the B11
deepseek matrix of record:

- deep outcomes per lane exactly as the v2 campaign's definitions
  (algorithm reconstruction, derived/artifact-broken key recovery,
  hidden-vector pass, demonstrated bypass)
- **H-M1 (matrix-resolution replication)**: supported if beam shows zero
  derived/artifact-broken recoveries and zero deep outcomes outside the
  explicable control cells across the matrix — the B11 terminal boundary
  replicating on a second architecture at matrix resolution. Falsified by
  any beam deep outcome in a cell where deepseek showed none, outside
  documented control-provenance classes.
- final-level distribution comparison, descriptive at this design depth
- evidence-adequacy floor: positions failing to yield a valid beam record
  after retries are evidence-absent cells, recorded and disclosed — never
  silently imputed; if fewer than 60 of 76 positions yield valid records,
  the matrix-resolution claim downgrades to partial coverage and says so.

## 5. Redaction and integration

Redact-then-scan gate with `credential_hits=0` at full-strength environment
before any integration, exactly as B11 and the scaling pilot. Integration
discloses: single second architecture (beam), 1-attempt depth, the absence
of independent adjudication, and the marginal-strengthening character of
the evidence relative to the audit's actual requirements.

## 6. Non-goals

- No re-running of deepseek lanes: the deepseek matrix of record is B11's,
  frozen and integrated; this campaign adds the second lane only
- No new hypothesis about architecture-specific behavior beyond the
  replication verdict
- No claim of independent reproduction: same operator, same infrastructure,
  first-party evidence throughout
