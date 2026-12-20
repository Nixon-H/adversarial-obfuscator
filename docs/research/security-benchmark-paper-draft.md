# Campaign G2 Security-Benchmark Paper — complete manuscript

**Status:** superseded by the post-audit generic single-column `article`
preprint manuscript (arXiv-first; journal-first IEEE TDSC / JCS fallback):
[`../../paper/main.tex`](../../paper/main.tex) (compiled:
[`../../paper/main.pdf`](../../paper/main.pdf), 39 pages including appendices).
This file is kept as a pointer to the original working draft v0.1, which was
expanded into the full paper with verified references, equations, figures,
tables, ethics/data statements, and review record.

**Complete paper files:**

- `paper/main.tex` — generic `article` preprint manuscript (anonymous author
  placeholder for review), 39 pages including appendices; explicit security
  properties P1--P4, trust-boundary and benchmark/remediation TikZ diagrams,
  44 verified references, strict validity denominators, claim-to-evidence and
  transparency appendices.
- `paper/references.bib` + `paper/reference-verification.json` — programmatic
  verification provenance (30 DOI records: 24 journal/conference via OpenAlex,
  4 RFCs and 2 NIST Special Publications; 9 arXiv records via arXiv API; 3
  USENIX PDF-verified; 2 specification/project pages for SLSA/in-toto; 17
  full-text PDFs selectively reviewed / 19 metadata/abstract-only references
  plus 8 standards/specification metadata entries); live link/metadata re-audit
  recorded in `REFERENCE_NOTES.md`.
- `paper/REFERENCE_NOTES.md` — usage table for all 44 cited works, 17 full-text PDFs
  selectively reviewed, 19 metadata/abstract-only references, 8 standards/specification metadata entries, live audit, and excluded candidates.
- `paper/REVIEW.md` — full self-review, claim audit, five-reviewer simulated
  peer review, editorial decision and pre-submission checklist.
- `paper/figures/make_figures.py` — regenerates the two data figures from the
  G2 aggregate JSON records; the two diagrams are inline TikZ in `main.tex`.

**TL;DR of the complete manuscript:** the licence-key + operator-shard (+
stage-3 pin-bound key) cryptographic boundary held for every source-free
attacker without the required runtime secrets across 102 lane executions and
82 scenario definitions; the sole demonstrated boundary defeat was the
self-satisfiable provenance release pin (F-1), remediated in three stages
(independent decoupled commitment, then pin-bound payload-key derivation,
verified by stage-3 PoC and 5/5 valid `g2s3pin` wave). The working draft's
scope, evidence limits, and design lessons are preserved and expanded in the
complete paper.
