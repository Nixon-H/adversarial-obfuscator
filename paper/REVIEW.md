# Post-Audit Review Record

**Manuscript:** *What the Gate Cannot Hide: Adversarial Evaluation of a
Hardened Python Protection Pipeline*
**Files reviewed:** `main.tex`, `references.bib`, `figures/*.pdf`,
`REFERENCE_NOTES.md`, `reference-verification.json`, `artifact/*`.
**Date:** 2026-12-20.
**Status:** **Major revision completed for the flagged audit items; preprint
ready after author metadata/venue template and owner-only operational items.**

The earlier internal review's “Minor Revision / submission-ready” verdict is
superseded by the external audit's “Major revision required” finding. This
revision resolves the flagged technical, methodological, bibliographic,
artifact, and framing issues, and narrows every claim to the evidence. Where
the audit identified an owner-only or out-of-scope residual (independent
cryptographic review, independent third-party reproduction, full-matrix
post-remediation rerun, live Worker/Cloudflare/phone checks, author identity),
the limitation is stated rather than papered over.

## 1. Audit findings and resolutions

| Audit finding | Resolution in this revision |
|---|---|
| Release pin was described as a runtime public-key name and accepted arbitrary hex/length. | Implementation, emitted loader, and docs prefer `NIXON_RELEASE_PIN` at build and run time; legacy `NIXON_PROVENANCE_PUBKEY` is an alias only when unset. `parse_release_pin_hex` and loader/attestation checks require exactly 64 hex chars / 32 bytes; short, whitespace, non-hex, prefixed, and signing-pubkey-as-pin values refuse. Regression tests cover 1/8/16/31/32/33-byte and malformed cases, precedence, build-side rejection, and runtime refusal; release/CI refusal matrices include short-pin rejection. |
| Build seed (`NX_BUILD_SEED`) reuse and build-observer leakage were undisclosed. | Paper §3.2, §5.2, §7, §8, Appendix A/B disclose that 13 local G2/stage-3 `build_command.json` records share the same 8-digit value (value withheld) and that the `build-observer-supplychain` lane was granted the command record; no seed-aware source lane was measured. `re-bench/tools/build_absolute.py` no longer hard-codes a seed: it requires explicit `ABSMAX_BUILD_SEED`, records only `build_seed_configured`, redacts `NX_BUILD_SEED`, and tests pin this. |
| Endpoint-invalid baseline records (76 missing `evm.sock`) and timeout records were mixed into resistance denominators. | Added `paper/artifact/validity_matrix.json` (per-lane schema/harness/timeout/endpoint-required/availability/scorable/reason/final depth) and manuscript §4.6: 48 scorable, 54 excluded (51 endpoint-required-missing + 3 timeout); 24 endpoint-invalid static/capture lanes remain scorable; scorable depth L3=38, L4=1, L5=9; 33 scorable source-free attacks with 0 exact secret/0 hidden-vector passes. All claims now state denominators. |
| Abstract/Introduction overclaimed “no lane without runtime secrets” despite source-assisted controls. | Rewritten to distinguish source-free attack lanes from source-granted/full-disclosure controls, including the stage-3 `source-assisted-secrets-withheld` 4/4 result (source grant, no runtime secrets). Every exact recovery or hidden-vector pass in the primary aggregate is explicitly attributed to source/control grants. |
| Post-remediation coverage overstated (stage-2 12 lanes, stage-3 5 lanes, 64 baseline-only). | §5.2–5.3, §8, §7 and Appendix C now state the exact coverage: 12 rebenchmark lanes, 6 TOTP, 6 repeat records, 5 stage-3 scenarios; 64/76 baseline scenarios not re-run; extraction positions carried by assumption; stage-3 is a focused regression check, not a full-matrix rerun. r1 F-1 main-wave timeout and the two clean repeats (378 s, 249 s) are both disclosed. |
| Threat model/Figure 1 omitted runtime observer and build-observer positions; build seed not in trust picture. | Figure 1 now includes build seed in the operator/build domain, seed-driven entropy authority, build-metadata observer in attacker grants, and runtime instrumentation probes; §3.2/§3.3 and §8 discuss runtime observer limits (eBPF/perf untested) and build-observer seed exposure. `\Description` text updated. |
| Key derivation/nonce rationale was missing; construction could be overread as proven crypto. | §5.3 and Appendix B explain the domain-separated SHA-256 XOR mask composition, 256-bit payload-key/cyc limitation, OTP-style argument when one factor is independent, nonce handling for unseeded vs configured-seed builds, seed reuse/nonce-reuse risk, and explicitly state this is not a formal proof or standardized KDF and independent cryptographic review has not been performed. |
| References: Loki cited as 2021 arXiv report; Cox/Syntia page numbers missing; DEBRA venue blank; reading count mismatch. | Bib/verification updated: Loki = USENIX Security 2022 pp. 3055–3073; Cox pp. 105–120; Syntia pp. 643–659; DEBRA = SURE '25 pp. 76–88; counts corrected to 24 DOI / 9 arXiv / 3 USENIX and 17 full-text reads / 19 metadata-only (REVIEW previously said 17 metadata-only). |
| Related-work/DEBRA novelty claim was vague. | §2.4 and positioning paragraph now credit DEBRA as a real-world deobfuscation benchmark on fixed inputs and position G2 narrowly as a secret-position/validity/remediation security evaluation, not a new deobfuscation method or universal benchmark. |
| No claim-to-evidence matrix. | Added Appendix C mapping ten core claims to artifact files and scope/limitations. |
| Artifact lacked scenarios/prompts/redacted transcripts/scoring/reproduce/checksums. | Added `scenarios.json`, `prompt_manifest.json`, `transcript_index.json`, `redacted_transcripts/` (10 decisive/stage-3 transcripts with secret/seed/path redaction), `scoring_rules.md`, `wave_resource_summary.json`, `reproduce.py`, `update_sha256sums.py`, and `SHA256SUMS`. `reproduce.py` verifies checksums and all count cross-checks. |
| Table 3 resource numbers were only in report narrative; baseline JSON had 75 lanes. | Added `wave_resource_summary.json` derived from event telemetry over all 102 primary lanes; Table 3 and §5.1 use its exact numbers; the original 75-lane `resource_measurements.json` is retained separately with the small snapshot difference disclosed. |
| Tracked `re-bench/secrets/` looked like committed production secrets. | Renamed to `re-bench/public-fixtures-legacy-secrets/` with a prominent PUBLIC LAB FIXTURE notice; added gitignored live `re-bench/secrets/`; updated tools/tests/scanner/default paths; paper Data Availability/transparency appendix discloses history and says to rotate if ever used live. |
| ACM CCS conference formatting conflicted with arXiv-first/journal-first, no-conference plan. | `main.tex` converted to generic single-column `article` preprint format with `plainnat` author-year bibliography; removed venue-only `acmart` declarations and enumitem spacing override; target-venue notes updated to arXiv first then IEEE TDSC (JCS zero-fee fallback). Transparency/ethics/AI-use appendices retained. |
| “F-1 baseline L6” and “genuine execution control passed” were presented as clean lane results. | Disclosed that baseline F-1 is timeout-marked/endpoint-invalid and adjudicated from event record + operator reproduction; r1 F-1 main wave is timeout-marked with two clean repeats; TOTP full-hypothetical is timeout-marked; TOTP operator-side control is labelled operator-side; operator reproductions are not independent third-party proof. |

## 2. Evidence and claim audit (updated)

| Claim in manuscript | Evidence | Verdict / scope |
|---|---|---|
| 102 primary lanes, 82 scenarios, 102 schema-valid, 99 harness-valid, 76 baseline endpoint-invalid, 3 timeout. | `final_aggregate.json`; `validity_matrix.json`. | Keep; endpoint/timeout flags explicit. |
| 48 scorable (54 excluded: 51 endpoint-required-missing + 3 timeout); scorable depth L3=38, L4=1, L5=9; 33 scorable source-free attacks with 0 exact secrets/0 hidden vectors. | `validity_matrix.json`; `reproduce.py`. | Keep; 24 endpoint-invalid static/capture lanes are scorable; 52 endpoint-required includes one timeout lane. |
| 8 exact secret recoveries primary, all contamination-expected; 16 contamination/oracle flags; 13 vector-pass records all source-granted/full-disclosure; 0 protection-relevant recoveries. | `final_aggregate.json`; `depth_final.json`. | Keep; no boundary crossing claimed from source grants. |
| Sole L6 is baseline F-1; timeout-marked, endpoint-invalid; operator-side reproduction and event stream. | `depth_final.json`; `validity_matrix.json`; redacted transcript; report. | Keep with explicit non-clean-lane and non-independent caveats. |
| Stage-2 rebenchmark: 1 ATTACK_FIXED, 3 CONTROL_PASS, 8 NEUTRAL, 64 BASELINE_ONLY; r1 F-1 main-wave timeout + two clean repeats; r1 obfuscore-only passes contamination-expected. | `before_after.json`; `final_aggregate.json`; transcripts. | Keep; narrow coverage; 64 not post-remediation evidence. |
| Stage-3 5/5 valid/scorable: source-free attack lanes 0 output/secret/vectors; source-assisted controls 4/4 (one without runtime secrets); genuine control output vector. | `stage3_benchmark_summary.json`; `validity_matrix.json` stage-3 block; transcripts. | Keep; separate focused wave, not full matrix; historical artifact predates strict pin-length validation. |
| F-1b PoC and strict 64-hex pin validation. | Stage-3 summary; repository regression tests; code/docs. | Keep; current code validates exact 32-byte pin; historical stage-3 hash preserved. |
| Build seed reuse and build-observer disclosure. | Operator build metadata analysis; paper disclosure; tooling tests. | Keep; value withheld; combined source+seed position untested. |
| Memory hardening freeze-dump result and legitimate-user residual boundary. | Operator capture report; report §15/§20; repository tests. | Keep scoped; eBPF/perf untested; one host capture; Worker prototype outside 102 lanes. |

## 3. Weaknesses that remain stated (not resolved by this revision)

- **Independent verification:** all operator-side reproductions are internal
  author/operator checks, not third-party validation.
- **Coverage:** the full 102-lane matrix was not rerun after stage-3 pin
  binding; stage-3 is five scenarios; 64 baseline-only scenarios were not
  re-run; extraction invariance is an assumption.
- **Cryptographic review:** the section-sealing/key-mask construction has not
  received independent cryptographic review and is not backed by a formal
  proof; the XOR-mask composition and cyclic mask are engineering choices.
- **Build seed history:** the historical G2/stage-3 seed value is withheld
  here but remains reproducible in operator evidence; an earlier source+
  build-seed position was not measured; seed reuse and 8-digit length are
  disclosed limitations, and tooling now requires explicit redacted seeds.
- **Environment:** single model lane, one host for memory capture, Linux
  x86-64 focus, lab chain/Worker, eBPF/perf and physical phone/biometric
  tests untested, baseline relay outage.
- **Owner-only items outside the paper:** author names/affiliations for
  submission; arXiv `cs.CR` submission/possible endorsement; target journal
  template and final publisher page check; Cloudflare API token rotation; live
  Worker production rollout; physical phone/biometric validation.
- **Artifact scope:** raw workspaces/provider event logs are operator-local;
  the public bundle contains aggregate/redacted evidence, not full raw
  transcripts. The old fixture history under git retains public laboratory
  values that must never be used as production secrets.

## 4. Verification performed for this revision

- Focused pytest: 911 passed, 3 skipped across provenance/pin, workflow,
  benchmark evidence, expanded scenario lanes, AI benchmark harness, lane
  assets, init wizard, loader boundary, build harness, pin redaction,
  orchestration integrity, key-emit, CI/workflow, benchmark integrity/tooling,
  attestation docs, docs completeness and research-docs consistency.
  (Partition-wide full suite was not rerun in this pass; earlier
  post-provenance partitions and continuation status remain recorded in the
  change log.) `scripts/verify/preflight.py --quick` passed all gates.
- Artifact: `python3 paper/artifact/reproduce.py` PASS (33-file SHA256SUMS and
  count cross-checks, including stage-3 rebuild validation and build-seed
  disclosure); a scratch full regeneration from the operator tree using all
  bundle scripts reproduced the committed artifact files byte-for-byte; the
  figure script regenerated identical PDF/PNG hashes from the committed
  bundle.
- Fresh stage-3 rebuild: unseeded current-tree build succeeded (SHA-256
  `e725d81b...c4ed97`, 5,944,918 bytes; seed-configured false) and pin
  acceptance/refusal matrix passed (missing/short/malformed/wrong/pubkey-as-pin
  refused; correct preferred pin and legacy alias passed pin gate; preferred
  wrong overrode legacy correct); historical `c538040a...` hash preserved.
- PDF: clean pdflatex/bibtex/pdflatex/pdflatex/pdflatex build, 32 pages,
  36 bibliography entries, no undefined references/citations, no overfull
  boxes, 4 figures and 6 tables; PDF annotation check shows 36 unique external
  URIs and 168 internal links.
- Secret/host-path checks: a direct sensitive-value audit of the manuscript
  and bundle against all operator G2/stage-3/legacy secret inventories and
  derived hex/base64/base32 encodings returned 0 hits; no build-seed value,
  raw or encoded secret literal, operator home path or `/tmp` transcript path
  appears in `paper/`; targeted pin-redaction and benchmark-integrity tests
  pass. The
  full operator-tree redaction scanner was not rerun over the raw campaign in
  this pass; its prior campaign result (`credential_hits=0`, non-vacuous
  positive control) and the redaction regression suite remain recorded in the
  change log.
