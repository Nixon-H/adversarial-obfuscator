# Campaign G2 Security-Benchmark Paper — complete manuscript

**Status:** superseded by the complete 12-page ACM manuscript:
[`../../paper/main.tex`](../../paper/main.tex) (compiled:
[`../../paper/main.pdf`](../../paper/main.pdf)).
This file is kept as a pointer to the original working draft v0.1, which was
expanded into the full paper with verified references, equations, figures,
tables, ethics/data statements, and review record.

**Complete paper files:**

- `paper/main.tex` — ACM `sigconf` manuscript (anonymous review mode), 12
  pages, 36 verified references.
- `paper/references.bib` + `paper/reference-verification.json` — programmatic
  verification provenance (24 DOI records via OpenAlex, 10 arXiv records via
  arXiv API, 2 USENIX PDF-verified).
- `paper/REFERENCE_NOTES.md` — usage table for all 36 cited works, 17
  downloaded/read full texts, and excluded candidates.
- `paper/REVIEW.md` — full self-review, claim audit, five-reviewer simulated
  peer review, editorial decision and pre-submission checklist.
- `paper/figures/make_figures.py` — regenerates the two data figures from the
  G2 aggregate JSON records.

**TL;DR of the complete manuscript:** the licence-key + operator-shard (+
stage-3 pin-bound key) cryptographic boundary held for every source-free
attacker without the required runtime secrets across 102 lane executions and
82 scenario definitions; the sole demonstrated boundary defeat was the
self-satisfiable provenance release pin (F-1), remediated in three stages
(independent decoupled commitment, then pin-bound payload-key derivation,
verified by stage-3 PoC and 5/5 valid `g2s3pin` wave). The working draft's
scope, evidence limits, and design lessons are preserved and expanded in the
complete paper.
