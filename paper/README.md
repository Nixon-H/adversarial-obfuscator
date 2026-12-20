# Paper: What the Gate Cannot Hide

**Status:** post-audit revised manuscript (arXiv preprint / journal-first
strategy; generic single-column preprint format, not ACM conference format).
Submission/fee/anonymity notes are in [`JOURNAL_SUBMISSION.md`](JOURNAL_SUBMISSION.md).
The manuscript is suitable for an arXiv `cs.CR` submission (cross-list
`cs.SE`) and subsequent journal submission (primary target IEEE TDSC;
zero-fee fallback Journal of Computer Security); no conference attendance is
planned. Replace the anonymous author block with real names/affiliations and
apply the target journal's template only when submitting to that journal.

## Files

| File | Purpose |
|---|---|
| `main.tex` | Generic `article`-class manuscript (single column, 11pt) with TikZ trust-boundary/workflow diagrams, two data figures, expanded validity/limitations discussion, and transparency/claim-evidence appendices |
| `main.pdf` | Compiled output: 36 pages, 4 figures, 7 numbered tables (including formal depth criteria table), 36 bibliography entries, no undefined references or overfull boxes |
| `references.bib` | 36 verified BibTeX entries (all cited) |
| `reference-verification.json` | Machine-readable verification provenance for each entry (including Springer proceedings metadata and preprint status) |
| `claim-source-matrix.json` | Related-work/background claim-to-source matrix with review depth and support limits |
| `JOURNAL_SUBMISSION.md` | Target-venue constraints (JCS abstract length, frozen preprint, anonymity/title page, fee checks) and remaining owner actions |
| `REFERENCE_NOTES.md` | Reference usage/reading table, live audit, excluded candidates; 17 full-text PDFs selectively reviewed, 19 metadata/abstract-only references |
| `figures/make_figures.py` | Regenerates data figures from the committed artifact bundle by default (override with `G2_EVIDENCE_ROOT` for an operator tree) |
| `figures/depth_distribution.pdf/.png` | Depth distribution for all 102 primary records, attack positions, and the strict 48-lane scorable subset |
| `figures/before_after.pdf/.png` | Rebenchmark dispositions after remediation |
| `REVIEW.md` | Post-audit review record: external audit findings, resolutions, remaining caveats |
| `artifact/` | Anonymised G2 aggregate + reproducibility bundle (validity matrix with canonical scenario metadata, prompt manifest, transcript index, redacted transcripts, scoring rules, claim-evidence/provenance JSON, synthetic hidden-vector evaluator, scripts, `reproduce.py`, `scoring_verifier.py`, `SHA256SUMS`) |

## Build

```bash
cd paper
pdflatex -interaction=nonstopmode -halt-on-error main.tex
bibtex main
pdflatex -interaction=nonstopmode -halt-on-error main.tex
pdflatex -interaction=nonstopmode -halt-on-error main.tex
```

Uses standard TeX Live packages (`article`, `geometry`, `natbib`, `plainnat`,
`booktabs`, `tikz`, `hyperref`, `longtable`). The bibliography uses
`plainnat` with author-year citations. The manuscript has no undefined
references/citations; the previous ACM-specific `\Description` tags are
retained as no-op source markup for later tagged-PDF production.

## Artifact verification

```bash
cd paper/artifact
python3 reproduce.py          # integrity + aggregate consistency (not an experiment rerun)
python3 scoring_verifier.py   # independent validity/scoring recomputation
python3 hidden_vector_evaluator.py --demo  # synthetic replacement-payload demo
cd ../figures
python3 make_figures.py       # defaults to paper/artifact/*.json
```

To rebuild the bundle from the operator evidence tree (not public):

```bash
export G2_EVIDENCE_ROOT=<path-to-operator-G2-evidence-tree>
cd paper/artifact
python3 make_artifact_bundle.py
python3 make_scenario_metadata.py
python3 make_validity_matrix.py
python3 make_wave_resources.py
python3 make_synthetic_vectors.py
python3 make_repro_package.py
python3 make_evidence_metadata.py
python3 update_sha256sums.py
python3 reproduce.py
```

## Evidence and claim discipline

- Every number in the manuscript is traced to the committed artifact bundle:
  `final_aggregate.json`, `depth_final.json`, `before_after.json`,
  `resource_measurements.json`, `wave_resource_summary.json`,
  `validity_matrix.json`, `stage3_benchmark_summary.json`, and the G2 report
  where explicitly labelled operator-side evidence.
- The manuscript distinguishes all 102 primary records (102 schema-valid, 99
  harness-valid, 76 baseline endpoint-invalid, 3 timeout-marked) from the
  strict 48-lane scorable subset (54 excluded: 51 endpoint-required-missing +
  3 timeout). The 33 scorable source-free attack lanes have zero exact-secret
  recoveries and zero hidden-vector passes; all exact recoveries/passes in the
  primary aggregate are source-granted/full-disclosure controls.
- The baseline F-1 L6 record is disclosed as timeout-marked and
  endpoint-invalid; its adjudication relies on the attacker event record plus
  operator-side host reproduction, which is internal verification, not
  independent third-party proof.
- The separate five-lane stage-3 wave is reported as a focused regression
  check, not a full-matrix rerun; its source-assisted controls passed 4/4 from
  source grants (one without runtime secrets).
- Configured build-seed reuse (`NX_BUILD_SEED`, 8-digit value withheld) and
  the build-observer lane grant are disclosed; new tooling treats an explicit
  `ABSMAX_BUILD_SEED` as optional and enforces a minimum 128-bit
  value-width/diversity policy (rejecting low-entropy values) while recording
  only non-sensitive metadata. The source-plus-seed position remains
  unmeasured; full new AI matrix runs require credentials/operator
  authorization and were not performed.
- All 36 references are cited and metadata verified (24 DOI, 9 arXiv preprints,
  3 USENIX entries; 17 full-text PDFs selectively reviewed, 19
  metadata/abstract-only references). Springer proceedings volumes/editors and
  DEBRA details are verified; 2026 arXiv works are marked preprints. See
  `REFERENCE_NOTES.md` and `claim-source-matrix.json`.
- Reproducibility checks distinguish bundle integrity/aggregate consistency
  (`reproduce.py`), independent validity/scoring recomputation
  (`scoring_verifier.py`), and a public synthetic hidden-vector evaluator demo;
  `model_runtime_provenance.json` records that no immutable provider model
  snapshot exists. A full new AI experiment was not run.
