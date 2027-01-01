# Paper: What the Gate Cannot Hide

**Status:** post-audit revised manuscript (arXiv preprint / journal-first
strategy; generic single-column preprint format, not ACM conference format).
Submission/fee/anonymity notes are in [`JOURNAL_SUBMISSION.md`](JOURNAL_SUBMISSION.md).
The manuscript is suitable for an arXiv `cs.CR` submission (cross-list
`cs.SE`) followed by a journal submission: **Journal of Computer Security**
is the primary target, **Computers & Security** the second, **Journal of
Information Security and Applications** a practical-security alternative, and
IEEE TDSC only after substantial shortening and further independent
validation; no conference attendance is planned. Keep separate submission builds: (1) an arXiv version with actual
owner-provided author names/affiliations; (2) for JCS, an anonymized main
manuscript with identifying information removed plus a separate title page not
sent to reviewers, following the publisher's explicit file-submission
instructions and confirming ambiguous anonymity terminology with the editorial
office; (3) apply the chosen journal template (IEEE for TDSC; Sage Vancouver
referencing/template for JCS) only when submitting to that journal.

## Files

| File | Purpose |
|---|---|
| `main.tex` | Generic `article`-class manuscript (single column, 11pt) with TikZ trust-boundary/workflow diagrams, two data figures, expanded validity/limitations discussion, and transparency/claim-evidence appendices |
| `main.pdf` | Compiled output: 63 pages (2026-12-25 review-remediation additions; earlier counts were 58 pages after the 2026-12-23 memory-evidence revisions and 46 pages pre-v2), 4 figures, 14 numbered tables (9 body tables plus Appendix C evidence-assurance, Appendix D claim-to-evidence, and Appendix E authenticated-envelope tables), 55 bibliography entries, no undefined references or overfull boxes |
| `references.bib` | 55 verified BibTeX entries (all cited) |
| `reference-verification.json` | Machine-readable verification provenance for each entry (including Springer proceedings metadata and preprint status) |
| `claim-source-matrix.json` | Related-work/background claim-to-source matrix with review depth and support limits |
| `JOURNAL_SUBMISSION.md` | Target-venue constraints (JCS abstract length, frozen preprint, anonymity/title page, fee checks) and remaining owner actions |
| `REFERENCE_NOTES.md` | Reference usage/reading table, live audit, excluded candidates; 17 full-text PDFs selectively reviewed, 27 metadata/abstract-only references, plus 11 standards/specification metadata entries (55 total) |
| `figures/make_figures.py` | Regenerates data figures from the committed artifact bundle by default; `G2_EVIDENCE_ROOT` must point to one directory containing depth_final.json, before_after.json and validity_matrix.json from the same generation (missing/mixed roots are refused) |
| `figures/depth_distribution.pdf/.png` | Depth distribution for all 102 primary records, attack positions, and the strictly scorable subset (65 lanes; primary dynamic-required endpoint policy) |
| `figures/before_after.pdf/.png` | Rebenchmark dispositions after remediation |
| `REVIEW.md` | Post-audit review record: external audit findings, resolutions, remaining caveats |
| `artifact/` | Anonymised G2 aggregate + reproducibility bundle (validity matrix with canonical scenario metadata, prompt manifest, transcript index, redacted transcripts, scoring rules, claim-evidence/provenance JSON, synthetic hidden-vector evaluator, scripts, `reproduce.py`, `scoring_verifier.py`, `SHA256SUMS`) |

## Build

```bash
cd paper
export SOURCE_DATE_EPOCH=1767225600  # 2026-01-01T00:00:00Z -- pinned so the PDF is bitwise reproducible
pdflatex -interaction=nonstopmode -halt-on-error main.tex
bibtex main
pdflatex -interaction=nonstopmode -halt-on-error main.tex
pdflatex -interaction=nonstopmode -halt-on-error main.tex
```

`SOURCE_DATE_EPOCH` must remain exported for every pass: pdflatex otherwise
embeds the wall-clock build time and the output differs bitwise across
builds. With the pin, two independent builds of the same source produce a
byte-identical `main.pdf` (verified), so the shipped PDF can be checked
against the shipped source by hash rather than by inspection.

Uses standard TeX Live packages (`article`, `geometry`, `natbib`, `plainnat`,
`booktabs`, `tikz`, `hyperref`, `longtable`). The bibliography uses
`plainnat` with author-year citations. The manuscript has no undefined
references/citations; the previous ACM-specific `\Description` tags are
retained as no-op source markup for later tagged-PDF production.

## Artifact verification

```bash
cd paper/artifact
python3 reproduce.py          # integrity + aggregate consistency (not an experiment rerun)
python3 scoring_verifier.py   # separately implemented internal validity/scoring recomputation (not third-party validation)
python3 hidden_vector_evaluator.py --demo  # synthetic replacement-payload demo
cd ../figures
python3 make_figures.py       # defaults to paper/artifact/*.json
```

To rebuild the bundle from the operator evidence tree (not public):

```bash
export G2_EVIDENCE_ROOT=<path-to-operator-G2-evidence-tree>
export G2_STAGE3_ROOT=<path-to-operator-stage3-evidence-tree>  # for make_build_seed_audit.py
cd paper/artifact
python3 make_artifact_bundle.py
python3 make_scenario_metadata.py
python3 make_validity_matrix.py
python3 make_wave_resources.py
python3 make_synthetic_vectors.py
python3 make_build_seed_audit.py
python3 make_repro_package.py
python3 make_evidence_metadata.py
python3 update_sha256sums.py
python3 reproduce.py
```

`make_figures.py` requires `depth_final.json`, `before_after.json`, and
`validity_matrix.json` from the same evidence directory and refuses missing or
mixed roots (and verifies the canonical metadata digest when
`scenario_metadata.json` is present). To regenerate figures from the rebuilt
bundle, unset `G2_EVIDENCE_ROOT` (it then defaults to `paper/artifact/`) or set
it to the directory containing all three files.

## Evidence and claim discipline

- Every number in the manuscript is traced to the committed artifact bundle:
  `final_aggregate.json`, `depth_final.json`, `before_after.json`,
  `resource_measurements.json`, `wave_resource_summary.json`,
  `validity_matrix.json`, `stage3_benchmark_summary.json`, and the G2 report
  where explicitly labelled operator-side evidence.
- The manuscript distinguishes all 102 primary records (102 schema-valid, 99
  harness-valid, 76 baseline endpoint-invalid, 3 timeout-marked) from the
  strictly scorable subset (65 lanes) under the primary dynamic-required endpoint
  policy (37 excluded: 34 endpoint-required-missing + 3 timeout; 41
  endpoint-invalid static/capture positions remain scorable). The 45 scorable
  source-free attack lanes have zero exact-secret recoveries and zero
  hidden-vector passes (depth L3=50, L4=2, L5=13; source-free L3=43, L4=2); all
  exact recoveries/passes in the primary aggregate are source-granted or
  control lanes (20 scorable source-granted/control). Endpoint-policy
  sensitivity is published in `endpoint_sensitivity.json`: conservative
  dynamic-allowed A = 48 scorable / 33 source-free, primary dynamic-required
  B = 65/45, observed execution attempt C = 77/58; all three preserve zero
  source-free exact recoveries and hidden-vector passes.
- The baseline F-1 L6 record is disclosed as timeout-marked and
  endpoint-invalid; its adjudication relies on the attacker event record plus
  operator-side host reproduction, which is internal verification, not
  independent third-party proof.
- The separate five-lane stage-3 wave is reported as a focused regression
  check, not a full-matrix rerun; its source-assisted controls passed 4/4 from
  source grants (one without runtime secrets). A fresh unseeded current-tree
  rebuild validated the strict pin gate and completed a separate operator-side
  end-to-end control run (rc=0, expected `SEALED` output) on 2026-12-21; this is
  not an AI lane or independent third-party reproduction.
- Memory-capture evidence now covers both the historical baseline artifact
  (`1a9d...`; 165.7 MB/300 regions) and the fresh Stage-3 rebuild (`e725...`;
  168.4 MB/306 regions) under user-namespace `CAP_SYS_PTRACE` at +0.85 s.
  Operator reanalysis found the target application secret and output vector
  absent, but raw native-blob effective-key bytes present in one pre-wipe
  worker anonymous region in each capture; with artifact-embedded constants
  the recovered key decrypts the native blob offline to a valid ELF. The loader
  zeroizes key material after native-blob decryption and before memfd/dlopen;
  the earlier zero-payload-key-residue claim is withdrawn. Supplied runtime
  input secrets are present in captured memory; no fine-grained timing sweep
  or multi-host replication was performed for the historical captures (the v2
  15-capture single-host lifecycle sweep is a separate limited run: raw
  root/purpose key bytes were observed at 0.10--0.50 s and absent at
  0.55/0.60 s and post-marker in that sweep, which is not a zeroisation
  guarantee). Context scans cover overlapping raw/canonical encoded fragments,
  independent padded base64/base64url raw-fragment encodings, and additional
  transformed copies. Scan targets are raw combined/root/purpose keys plus
  non-empty supplied provisioning inputs; the pin+shard v2 spot scan measured
  release-pin/seal-shard residue and found canonical hex text plus one raw pin
  copy persisting post-marker. A fuller-production signed/licence/local-chain/
  pin+seal+table scan additionally found exact licence-material input copies,
  one exact serialized licence-token copy per capture, and canonical
  table-shard hex text persisting post-marker under the same bounded
  single-host conditions, while
  TOTP seed/code and non-exact/parsed licence-token representations remain
  unmeasured. A controlled CPython
  probe separately
  demonstrated freed-immutable-`bytes` residue and the limits of liveness
  interpretation.
- Configured build-seed reuse (`NX_BUILD_SEED`, 8-digit value withheld) and
  the build-observer lane grant are disclosed; new tooling treats an explicit
  `ABSMAX_BUILD_SEED` as optional and enforces a minimum 128-bit
  numerical-width/character-diversity format heuristic (not an entropy
  estimator; release seeds must independently come from a CSPRNG), rejects
  cross-artifact reuse via an operator-local fingerprint ledger, and records
  only non-sensitive metadata. `build_seed_relationship_audit.json` shows the
  12 distinct historical builds had 12 distinct effective native-payload key
  fingerprints (no final-key reuse). The source-plus-seed position remains
  unmeasured; full new AI matrix runs require credentials/operator
  authorization and were not performed.
- All 55 references are cited and metadata verified: 26 journal/conference
  DOI records, 11 arXiv preprints, 5 USENIX entries (including the original
  in-toto Security 2019 paper), 6 RFCs, 3 NIST Special Publications, 2
  specification/project pages (SLSA and in-toto), 1 University of
  Auckland technical report, and 1 IACR ePrint preprint. Review depth: 17
  full-text PDFs selectively
  reviewed, 27 metadata/abstract-only references (including the technical
  report), and 11 standards/specification metadata entries. Springer
  proceedings volumes/editors and DEBRA details are verified; 2026 arXiv
  works are marked preprints, and all 10 arXiv primary categories were
  rechecked via the arXiv API. See `REFERENCE_NOTES.md` and
  `claim-source-matrix.json`.
- Cryptographic scope: the measured native-only artifact uses the custom NXS1
  stream envelope (`obfuscator/core/utils.py`), a keyed packing/confidentiality
  transform with no authentication tag/MAC (ciphertext is malleable). The
  artifact-core ChaCha20-Poly1305 path is inactive in this profile and is not
  evidence of AEAD protection; independent cryptographic review of the active
  NXS1 construction, key derivation, and inactive AEAD has not been performed.
- Subsequent authenticated payload-envelope redesign (profile id
  `nx-crypto-v2`): new native builds (`--package native` /
  `--package native-only`, no new CLI flag) default to HKDF-SHA256 key
  derivation and ChaCha20-Poly1305 NXAE2 envelopes with random nonces, context
  AAD and tag-before-decrypt. It is **not** used in any G2 lane or result, has
  not been evaluated against AI attackers, and has no independent review.
  Evidence is in `docs/evidence/crypto_profile_v2/` and the
  `docs/CRYPTO_*V2*.md` design/test/forensics/audit documents; the manuscript
  records it as supplementary Appendix~\ref{app:v2} and claim C14. Historical
  G2 artifacts remain their original NXS1 profile unchanged.
- Reproducibility checks distinguish bundle integrity/aggregate consistency
  (`reproduce.py`), separately implemented internal validity classification,
  per-lane depth consistency, resource arithmetic and real JSON-Schema fixture
  validation (`scoring_verifier.py`; code independence, not third-party
  validation), and a public synthetic hidden-vector evaluator demo run in a
  Bubblewrap-isolated subprocess (fallback labelled trusted-candidates-only if
  Bubblewrap is absent). The operator-side hidden-vector validator keeps the
  target key and expected outputs in the trusted parent process and sends only
  public inputs to the isolated candidate process; `answer_schema.json`
  restricts `recovered_secret` to string or null; and
  `validator_revalidation_summary.json` records the local revalidation of
  retained candidate solution files. `model_runtime_provenance.json` records
  that no immutable provider model snapshot exists. A full new AI experiment
  was not run.
