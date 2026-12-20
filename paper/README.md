# Paper: What the Gate Cannot Hide

**Status:** post-audit revised manuscript (arXiv preprint / journal-first
strategy; generic single-column preprint format, not ACM conference format).
The manuscript is suitable for an arXiv `cs.CR` submission (cross-list
`cs.SE`) and subsequent journal submission (primary target IEEE TDSC;
zero-fee fallback Journal of Computer Security); no conference attendance is
planned. Replace the anonymous author block with real names/affiliations and
apply the target journal's template only when submitting to that journal.

## Files

| File | Purpose |
|---|---|
| `main.tex` | Generic `article`-class manuscript (single column, 11pt) with TikZ trust-boundary/workflow diagrams, two data figures, expanded validity/limitations discussion, and transparency/claim-evidence appendices |
| `main.pdf` | Compiled output (~32 pages including references/appendices; 4 figures, 6 tables) |
| `references.bib` | 36 verified BibTeX entries (all cited) |
| `reference-verification.json` | Machine-readable verification provenance for each entry |
| `REFERENCE_NOTES.md` | Reference usage/reading table, live audit, excluded candidates; 17 full-text reads, 19 metadata-only entries |
| `figures/make_figures.py` | Regenerates data figures from the committed artifact bundle by default (override with `G2_EVIDENCE_ROOT` for an operator tree) |
| `figures/depth_distribution.pdf/.png` | Depth distribution for all 102 primary records, attack positions, and the strict 48-lane scorable subset |
| `figures/before_after.pdf/.png` | Rebenchmark dispositions after remediation |
| `REVIEW.md` | Post-audit review record: external audit findings, resolutions, remaining caveats |
| `artifact/` | Anonymised G2 aggregate + reproducibility bundle (validity matrix, scenarios, prompt manifest, transcript index, redacted transcripts, scoring rules, scripts, `reproduce.py`, `SHA256SUMS`) |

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
python3 reproduce.py          # verifies SHA256SUMS and count consistency
cd ../figures
python3 make_figures.py       # defaults to paper/artifact/*.json
```

To rebuild the bundle from the operator evidence tree (not public):

```bash
export G2_EVIDENCE_ROOT=<path-to-operator-G2-evidence-tree>
cd paper/artifact
python3 make_artifact_bundle.py
python3 make_validity_matrix.py
python3 make_wave_resources.py
python3 make_repro_package.py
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
  the build-observer lane grant are disclosed; new tooling requires an
  explicit redacted seed (`ABSMAX_BUILD_SEED`).
- All 36 references are cited and metadata verified (24 DOI, 9 arXiv, 3 USENIX
  entries; 17 full-text reads, 19 metadata-only). See `REFERENCE_NOTES.md`.
