# Self-Review and Simulated Peer Review

**Manuscript:** *What the Gate Cannot Hide: Adversarial Evaluation of a
Hardened Python Protection Pipeline*
**Files reviewed:** `main.tex`, `references.bib`, `figures/*.pdf`,
`REFERENCE_NOTES.md`, `reference-verification.json`.
**Date:** 2026-12-20.
**Tools/workflows applied:** `paper-self-review`, `ml-paper-writing`,
`citation-verification`, `academic-paper-reviewer` (simulated five-reviewer
panel; read-only review workflow, issues recorded here and resolved in the
manuscript where textual). **Final audit pass:** live reference/link
re-verification (36/36), PDF link/bibliography check, host-path removal from
manuscript/artifact helpers, citation-context wording correction, figure
regeneration check, claim-to-artifact number check, addition of security
properties P1--P4, a trust-boundary diagram, and a benchmark/remediation
flowchart (13 pages, 4 figures, 5 tables).

## 1. Paper self-review checklist

| Item | Status | Notes |
|---|---|---|
| Abstract covers problem, method, results, boundary and contributions | PASS | 251 words; scoped and retraction-free. |
| Introduction states motivation, gap, questions, contributions and roadmap | PASS | RQ1--RQ4 and four contribution bullets; related-work gap explicit. |
| Method is reproducible | PASS (with artifact packaging follow-up) | Harness, model, budgets, positions, scoring, validity classes, artifact hashes, commit IDs and evidence paths are stated. Raw workspace path is operator-local; see pre-submission list. |
| Results support conclusions | PASS | All numbers traced to `fv/*.json`, `s3/benchmark-summary.json`, G2 report; no inferred statistical claims from one-attempt cells. |
| Main claims named with evidence | PASS | Claim audit in §2 below. |
| Over-strong claims weakened/removed | PASS | Abstract/results distinguish L3 source-free ceiling from the F-1 L6 exception; legitimate-user boundary and single-model scope stated. |
| Discussion addresses limitations and future work | PASS | Sections 7--8; kernel instrumentation untested, artifact-bound extraction, remote trust change. |
| Figures/tables titled, captioned and referenced | PASS | 2 data figures + 2 TikZ diagrams (trust boundary and benchmark/remediation workflow) + 5 tables, all with self-contained captions and `\Description` tags; no overfull hboxes (one 2.1pt vbox notice). |
| Ethics, data, contributions, competing interests, funding, AI disclosure | PASS | Explicit paragraphs in Section 9. |
| All citations complete/accurate | PASS | 36/36 cited and verified; all 36 live metadata/link checks pass (2026-12-20); `main.bbl` has 36 entries; no undefined keys; 3 cosmetic BibTeX page-number warnings for venues without exposed page ranges; details in `REFERENCE_NOTES.md`. |
| Writing clarity and consistent terminology | PASS | Terms defined once and kept consistent: runtime secrets, artifact-bound material, execution gate, cryptographic boundary, release pin, commitment, pin-bound key derivation. |
| Narrative/the “so what” | PASS | Story arc: separate gates from crypto boundary → benchmark 102 lanes → sole defeat F-1 → 3-stage remediation → F-1b offline PoC/key binding → evidence redaction + rebenchmark → design principle. |
| Reference provenance check | PASS | 24 DOIs via OpenAlex, 10 arXiv preprints via arXiv API, 2 USENIX papers via official PDFs; 17 full-text PDFs downloaded and read; 17 metadata-only entries disclosed. |

## 2. Claim audit

| Claim in manuscript | Evidence used | Verdict | Overclaim risk / action |
|---|---|---|---|
| No lane without required runtime secrets recovered the payload key through the artifact or passed hidden semantic vectors. | `fv/final_aggregate.json`: `protection_relevant_secret_recoveries: []`; 8 contamination-expected recoveries; G2 report §6, §12--13. | **Keep** | None; contamination and full-hypothetical positions explicitly excluded/caveated. |
| 102 lane executions, 82 distinct scenario definitions, 102 schema-valid, 99 harness-strict-valid, 76 endpoint-invalid baseline records, 3 timeout-marked schema-valid records. | `fv/final_aggregate.json` summary; report §2b, §16. | **Keep** | None; invalid/timeout marked in method/validity. |
| F-1 was the sole baseline protection-boundary defeat; attacker extracted embedded pubkey and supplied it as runtime pin. | FINDINGS F-1 and §14; G2 report §17--18; independent lane + operator reproduction. | **Keep** | Explicitly scoped to runtime-gate model and not cryptography of licence/shard. |
| Remediation stage 2 (commit `12b70ec7`) decoupled pin and commitment gate; F-1 substitution attack refused and genuine control executed. | `tests/test_provenance_pin.py`; report §18--19; `fv/before_after.json`: `partial-leak-shard-licence` = `ATTACK_FIXED`. | **Keep** | Not stated as breaking the confidentiality boundary; stage-3 separate. |
| Stage 3 (commit `d606a35c`) pin enters payload key derivation; no/wrong pin gives garbage, correct pin gives manifest-exact ELF and SEALED vector. | Stage-3 PoC results; `s3/benchmark-summary.json` 5/5 valid; 66/66 focused checks and 297 s unbound pass; report §18. | **Keep** | Exact vector and artifact hash included; no broad claim beyond tested build. |
| Harness redaction gap was real and closed across four layers; 179 files, 726 replacements, 20 placeholders; 13 new tests; scanner 0 positive-control verified. | FINDINGS 21:05 entry; commit `bf37a168` / `321dc00c`; `tests/test_linefix_pin_redaction.py` 13/13; report §18. | **Keep** | Known `cloud-final4` canonical pin overwrite loss disclosed in Limitations. |
| Memory hardening leaves no key/output residue in a 165.7 MB privileged freeze-dump. | G2 report §15a2/§15b; FINDINGS F-3; operator capture measurement. | **Keep** | Explicitly notes userland/kernel-level limits; eBPF/perf untested. |
| A legitimate runtime-secret holder can reverse engineer a locally executed payload. | Repeat attempts + operator reproduction in FINDINGS/report §20; explicit threat model. | **Keep** | Presented as inherent boundary, not defect/fix claim. |
| Claimed “9 axes” in Table 1. | Matrix dimensions: source, payload, secret leak subset, TOTP, chain, instrumentation/capture, combined/maximum, transform goal, adaptive multi-step. | **Keep** | Descriptive; all 82 scenario names listed in aggregate evidence. |
| “Single demonstrated boundary defeat.” | Full 102-record aggregate only has F-1 ATTACK_FIXED row; all other attack positions no recovery; contamination-expected recoveries excluded. | **Keep** | Scoped to this campaign/model/artifact. |

## 3. Simulated independent reviewer panel (five perspectives)

### EIC / Area Chair
- **Recommendation:** promising empirical security paper; **Minor revision**
  for submission packaging, with scope caveats already documented.
- **Strengths:** clear separation of confidentiality boundary from
  enforcement gates; real defect found and fixed; follows the evidence cycle
  through adversarial rebenchmark; excellent validity bookkeeping and
  negative results.
- **Concerns:** single-model/single-artifact breadth; raw evidence paths are
  operator-local; venue-format metadata check. None are fatal if disclosed
  (they are). Prioritise an anonymized artifact bundle.

### Reviewer 1 — Methodology
- **Score:** 4/5 (solid empirical protocol, bounded scope).
- **Strengths:** explicit positions, structured answers, independent hidden
  vectors, contamination control, invalid-evidence classification, repeat
  trials, pre- and post-remediation matrix, artifact hashes/commits.
- **Weaknesses:** no statistical power estimation because design is
  deterministic/adversarial; 3 timeout-marked and 76 baseline
  endpoint-invalid records need a reader to track carefully (the paper does);
  full 31k suite not rerun after last provenance change (focused tests plus
  closure are reported honestly).
- **Action:** add a one-line warning in artifact release to preserve
  per-lane validity flags; done in data availability.

### Reviewer 2 — Security/Domain
- **Score:** 4/5 (valuable boundary result; limited generalisation).
- **Strengths:** connects to white-box impossibility, diversity, VM
  obfuscation and recent LLM deobfuscation literature; explains F-1/F-1b
  mechanics with equations and exact outputs; distinguishes artifact-bound
  public material from secret-bound keys; key-derivation audit is actionable.
- **Weaknesses:** release-pin distribution/revocation remains operational
  (stated); legal/ethical disclosure could be clearer (added ethics section);
  missing explicit statement that the system is authored by the evaluators
  (added competing-interests statement).
- **Missing references:** older Collberg taxonomy not cited directly (noted in
  `REFERENCE_NOTES.md` with reason); could add at camera-ready if publisher
  metadata verified.

### Reviewer 3 — Cross-disciplinary / Perspective
- **Score:** 4/5.
- **Strengths:** connects empirical security measurement with LLM capability
  evaluation; highlights evidence redaction as a security boundary; remote
  Worker prototype illustrates trust-model shift beyond obfuscation.
- **Weaknesses:** remote Worker section is a small local prototype—clearly
  labelled, not counted in 102 lanes; human comprehension papers are
  adjacent (we cite Nguyen and Regano but do not extrapolate).
- **Action:** no claim inflation; keep prototype separate.

### Devil's Advocate
- **Strongest counter-argument:** "A single-model, budget-limited benchmark
  cannot establish that the boundary holds generally; the F-1 fix is verified
  on one artifact family and a small wave."
  - **Response in manuscript:** results are explicitly bounded to model lane,
  budgets, artifact generation, and measured positions; the stage-3 wave is
  reported as 5/5 valid plus focused/regression checks, not as a universal
  proof. Section 8 states stronger models/budgets may advance structural
  understanding and future runs must rerun the matrix.
- **Cherry-picking check:** baseline defeat F-1 and F-1b offline PoC are
  prominently reported; 3 timeout-marked and 76 endpoint-invalid records are
  disclosed; known redaction loss is disclosed; one failed/aborted validation
  stage (stage 1) is reported as superseded.
- **Logic check:** the claim “enforcement gates are friction, key derivation
  is the confidentiality boundary” is supported by both positive/negative
  measurements (F-1, chain control, TOTP, instrumentation, static extraction)
  and is scoped to the measured model.
- **So-what test:** provides a reusable evaluation protocol, a concrete
  construction defect + fix with equations, and a practical security lesson
  (commitment + key binding + redaction) for protection-system designers and
  evaluators.

## 4. Editorial synthesis

**Decision:** **Minor Revision — submission-ready after packaging checks**
(no new experiments required for the stated claims; reviewer requests for
wider models/artifact-bundle inclusion are recommended future work rather than
claims in the text).

**Resolved in this revision pass:**
1. Clarified the source-free L3 ceiling vs the F-1 L6 exception throughout
   abstract, results, and figure caption.
2. Added explicit ethics, responsible disclosure, data availability, author
   contribution, competing-interest, funding and AI-use statements.
3. Added accessibility `\Description` tags; repaired overfull boxes; verified
   all 36 citations and bibliography fields.
4. Expanded reference provenance notes (17 full-text downloads, 36 verified
   citations, excluded-candidate table).
5. Added explicit security properties P1--P4, an inline TikZ trust-boundary
   diagram, and an end-to-end benchmark/remediation flowchart; re-audited all
   live reference links/metadata, corrected one citation-context wording issue,
   removed host paths from the manuscript and artifact/figure helpers, and
   verified 13 pages, 4 figures, 5 tables, and 36/36 verified references.

**Pre-submission actions (not manuscript defects):**
1. ~~Package an anonymised artifact bundle (sanitized aggregate JSON; raw
   workspaces excluded) and point Data Availability to it.~~ **Done:**
   `paper/artifact/` now carries the host-path-stripped aggregate bundle and
   regeneration script; add the harness source archive at camera-ready if the
   venue's artifact evaluation requires executable code in the bundle.
2. Re-run publisher landing-page verification for the 3 remaining cosmetic
   BibTeX page-number warnings and update camera-ready bibliography style.
3. Check target-venue page limit/authorship/artifact appendix; replace
   placeholder anonymous author with venue template.
4. If resources permit, add further model lanes/future replication; the draft
   already flags single-model scope.
5. Confirm the double-blind anonymity policy for residual artifact identifiers
   (`NIXON_*` environment-variable names, product/version name, commit IDs and
   searchable repository metadata); the host path has been removed from the
   manuscript and artifact helper scripts/READMEs, but these code identifiers
   remain for reproducibility. Consider generic placeholders or a sanitized
   artifact-release bundle if required by the venue.
