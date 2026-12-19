# Paper: What the Gate Cannot Hide

**Status:** complete working manuscript for submission preparation
(anonymous ACM SIGCONF format, 12 pages including references/review line
numbers).

## Files

| File | Purpose |
|---|---|
| `main.tex` | Complete ACM `acmart` sigconf manuscript (double-blind options) |
| `references.bib` | 36 verified BibTeX entries (all cited) |
| `reference-verification.json` | Machine-readable verification provenance for each entry |
| `REFERENCE_NOTES.md` | Reference usage table, downloaded/read papers, excluded candidates |
| `figures/make_figures.py` | Regenerates data figures from the G2 aggregates |
| `figures/depth_distribution.pdf/.png` | Adjudicated depth distribution (n=102) |
| `figures/before_after.pdf/.png` | Rebenchmark dispositions after remediation |
| `REVIEW.md` | Self-review and simulated multi-perspective peer review |
| `artifact/` | Anonymised G2 aggregate bundle + regeneration script + README |
| `main.pdf` | Compiled output (12 pages) |

## Build

Requires a TeX Live installation with `acmart.cls` and
`ACM-Reference-Format.bst` (the repository's TeX environment has both).

```bash
cd paper
pdflatex -interaction=nonstopmode -halt-on-error main.tex
bibtex main
pdflatex -interaction=nonstopmode -halt-on-error main.tex
pdflatex -interaction=nonstopmode -halt-on-error main.tex
```

Last verified build: exit 0; 36 bibliography entries; all citation keys
resolved; no overfull boxes (one 1.9pt vbox notice from column balancing);
`pdfinfo` reports 12 pages.

Figures:

```bash
python3 figures/make_figures.py   # reads /home/nixon/absmax-bench-g2/fv/*.json
```

## Evidence and claim discipline

- Numbers in the manuscript come from the G2 aggregates:
  `fv/final_aggregate.json`, `fv/depth_final.json`, `fv/before_after.json`,
  `fv/resource_measurements.json`, `s3/benchmark-summary.json`, and the G2
  report/FINDINGS/CONTINUITY.
- The paper explicitly labels the model/budget scope, contamination positions,
  maximum-hypothetical control, endpoint/timeout-invalid records, and the
  legitimate-user boundary.
- All 36 references are cited; metadata verified via OpenAlex/arXiv APIs and
  downloaded PDFs for 17 full texts. See `REFERENCE_NOTES.md` for what was
  downloaded/read and what was excluded.

## Target venue

The manuscript uses ACM `sigconf` (conference) formatting with anonymous
review mode. It is suitable for a top security venue such as ACM CCS or IEEE
S&P after the venue-specific formatting and camera-ready reference checks in
`REVIEW.md`. Before submission, replace the anonymous author placeholder with
the venue's anonymised author block and add the venue's required conflicts /
artifact appendix if different from ACM's template.
