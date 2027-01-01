# Campaign G2 — complete audit release package

Commit: `{COMMIT}` (branch `ai-publishability`)
Public repository: `https://github.com/Nixon-H/adversarial-obfuscator` (this exact
commit; the repository is public, so every file in this package is additionally
fetchable there with full git history).
Assembled: {DATE}, in response to the full-project-ZIP audit of the same date.

## What this package is

The complete, self-contained audit/verification package for the manuscript and
its evidence chain, built from git-tracked content at the commit above — NOT
from a sparse working tree (the packaging defect that produced the previous
incomplete ZIP is documented in REVIEW.md's 2027-01-01 round entry). The
packaging itself is performed by the tracked, deterministic script
`scripts/verify/build_release_package.py` at the commit above: enumeration is
`git ls-tree` at the commit (immune to sparse-checkout state), file content is
read from git objects, zip entries are sorted with fixed timestamps, so
rebuilding the same commit produces a byte-identical archive.

## Contents

- `paper/` — manuscript source (`main.tex`), compiled PDF (72 pages), figures,
  `main.bbl`/`references.bib`, the `paper/artifact/` reproducibility bundle
  (the bundle whose `reproduce.py`/`scoring_verifier.py`/SHA256SUMS the audit
  executed successfully), the machine-readable claim-evidence matrix
  (22 claims, 22 unique identifiers), REVIEW.md, REFERENCE_NOTES.md,
  JOURNAL_SUBMISSION.md.
- `re-bench/` — all later-experiment evidence trees as post-redaction staged
  copies: `v2-campaign/` (B11 v2 generation), `scaling-pilot/`,
  `matrix-replication-beam/` (full-matrix second-lane), `budget-wave/`,
  `cross-artifact/`, `family2/` (cross-implementation), `control-arm/`,
  `remediation-validation/`, `assurance-2026-12/`; the pre-registered design
  documents (`ABSOLUTE_MAXIMUM_*_DESIGN.md`); the measurement/verdict tooling
  under `re-bench/tools/` including the frozen analyzers.
- `docs/` — evidence reports (`docs/evidence/ai_assurance/`, 22 files
  including the per-campaign evidence documents of record) and
  `docs/INDEPENDENT_REPRODUCTION.md`.
- `fam2/` — the second implementation family's Rust sources (payload,
  launcher, protector, licence tooling). Its one-shot build driver and private
  keying material are operator-host-resident by design and are not distributable;
  the build record is `re-bench/family2/build_report.json`.
- `obfuscator/`, `scripts/`, `irgen/`, `llvmgen/`, `encrypt/` — the protection
  implementation under evaluation.
- `tests/` — the test suite (31k+ tests), excluding four degenerate generated
  stego fixture files (561/169/162/158 MB each of repeated content, available
  in the public repository at this commit if needed).
- `.github/`, root configuration — CI definitions and project metadata.

## Deliberate exclusions (available in the public repository at this commit)

- `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/` (1.7 GB, 1934 files) — the
  authoritative raw build/lane archive. The audit-relevant content (per-lane
  records, scoring inputs, analysis outputs) is present in this package in
  post-redaction staged form under the evidence trees above; the raw archive
  additionally contains the large protected-artifact binaries themselves.
- `re-bench/POSTURE2026_RAW_RESULTS/` — earlier posture-campaign raw archive.
- The four stego test fixtures named above.

## Verification entry points

1. Historical campaign bundle: `cd paper/artifact && python3 reproduce.py`,
   `python3 scoring_verifier.py`, `sha256sum -c SHA256SUMS` — the checks the
   2027-01-01 audit executed successfully.
2. Claim traceability: `paper/artifact/claim_evidence_matrix.json` — every
   claim's evidence paths resolve inside this package under the matrix's
   documented rule (paths are relative to `paper/artifact/` unless prefixed
   `tests/` or `obfuscator/`, which are repository paths; the `../../`
   prefixes on some entries resolve repository files relative to
   `paper/artifact/`).
3. Later-experiment verdicts — every verdict-producing analyzer recomputes
   its published output byte-for-byte from the distributed evidence, and
   every one fails loudly (exit 2, no output) when evidence is missing.
   This is regression-pinned in
   `tests/test_paper_artifact_consistency.py::test_frozen_analyzers_recompute_verdicts_portably`
   and was verified byte-identical inside this extracted package on 2027-01-01:
   - `python3 re-bench/v2-campaign/analyze_b11.py --out /tmp/b11.json`
     (provenance from the redacted machine-readable
     `re-bench/v2-campaign/key_provenance_record.json`; same for B10)
   - `python3 re-bench/remediation-validation/analyze_b10.py --out /tmp/b10.json`
   - `python3 integrate_control.py` inside `re-bench/control-arm/` (a copy —
     it writes beside itself) recomputes `control_analysis.json`; the
     generated RESULTS_SECTION.md differs only in its embedded generation
     timestamp
   - `python3 re-bench/tools/analyze_scaling_pilot.py re-bench/scaling-pilot/pilot_depth.json re-bench/scaling-pilot/pilot_control.json`
   - `python3 re-bench/tools/analyze_matrix_replication.py re-bench/matrix-replication-beam/beam_depth.json re-bench/matrix-replication-beam/deepseek_matrix.json re-bench/matrix-replication-beam/beam_meta.json`
   - `python3 re-bench/tools/analyze_budget_wave.py re-bench/budget-wave/bw_depth.json re-bench/budget-wave/bw_meta.json`
   - `python3 re-bench/tools/analyze_cross_artifact.py re-bench/cross-artifact/xart_depth.json re-bench/cross-artifact/xart_meta.json`
   - `python3 re-bench/tools/analyze_family2.py re-bench/family2/fam2_extraction.json re-bench/family2/fam2_controls.json /tmp/fam2.json`
   Live-provider EXECUTION tooling (campaign drivers, watchdogs, proxy
   infrastructure) retains operator paths by design: it is shipped for
   transparency, and independent re-execution of live-provider lanes is a
   reproduction campaign of its own (blocker B06), not a script property.
4. Manuscript rebuild: `cd paper && pdflatex main.tex && bibtex main &&
   pdflatex main.tex && pdflatex main.tex` with `SOURCE_DATE_EPOCH=1767225600`
   — byte-identical reproduction of the shipped 72-page PDF was verified from
   a clean extraction of this package's committed files on 2027-01-01.
{MATRIX_SECTION}
## Evidence-handling attestation

All staged evidence in this package is post-redaction material. A targeted
scan of the evidence-tree files against the full 573-needle redaction
inventory (exact/JSON/base64/hex representations of every campaign secret
class) reported zero hits on 2027-01-01 before packaging. The B11 containment
deviation (derivation-input values transiting the provider unredacted in at
least three lanes before the 2026-12-31 repair) is disclosed in the manuscript
ethics section and applies to provider-side exposure, not to this package:
this package's contents are redacted evidence by construction.

## Known bounds (carried from the manuscript, verbatim in spirit)

- External independent reproduction has not been performed; see
  `docs/INDEPENDENT_REPRODUCTION.md`.
- Independent human cryptographic review of NXS1/NXAE2 is outstanding.
- Lane re-execution requires the operator-private oracle and provider
  endpoints and cannot be performed from this package; verification of the
  evidence records does not require them.
