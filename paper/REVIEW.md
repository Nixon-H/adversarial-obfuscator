# Post-Audit Review Record

**Manuscript:** *What the Gate Cannot Hide: A Bounded Adversarial Evaluation of a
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
| Build seed (`NX_BUILD_SEED`) reuse and build-observer leakage were undisclosed. | Paper §3.2, §5.2, §7, §8, Appendix A/B disclose that 13 local G2/stage-3 `build_command.json` records share the same 8-digit value (value withheld) and that the `build-observer-supplychain` lane was granted the command record; no seed-aware source lane was measured. `re-bench/tools/build_absolute.py` no longer hard-codes a seed: an explicit `ABSMAX_BUILD_SEED` is optional for unseeded builds and must meet a 128-bit value-width/diversity policy when supplied (C-05); only non-sensitive configured/policy metadata is recorded, `NX_BUILD_SEED` is redacted, and tests pin this. |
| Endpoint-invalid baseline records (76 missing `evm.sock`) and timeout records were mixed into resistance denominators. | Added `paper/artifact/validity_matrix.json` (per-lane schema/harness/timeout/endpoint-required/availability/scorable/reason/final depth) and manuscript §4.6: 48 scorable, 54 excluded (51 endpoint-required-missing + 3 timeout); 24 endpoint-invalid static/capture lanes remain scorable; scorable depth L3=38, L4=1, L5=9; 33 scorable source-free attacks with 0 exact secret/0 hidden-vector passes. All claims now state denominators. |
| Abstract/Introduction overclaimed “no lane without runtime secrets” despite source-assisted controls. | Rewritten to distinguish source-free attack lanes from source-granted/full-disclosure controls, including the stage-3 `source-assisted-secrets-withheld` 4/4 result (source grant, no runtime secrets). Every exact recovery or hidden-vector pass in the primary aggregate is explicitly attributed to source/control grants. |
| Post-remediation coverage overstated (stage-2 12 lanes, stage-3 5 lanes, 64 baseline-only). | §5.2–5.3, §8, §7 and Appendix C now state the exact coverage: 12 rebenchmark lanes, 6 TOTP, 6 repeat records, 5 stage-3 scenarios; 64/76 baseline scenarios not re-run; extraction positions carried by assumption; stage-3 is a focused regression check, not a full-matrix rerun. r1 F-1 main-wave timeout and the two clean repeats (378 s, 249 s) are both disclosed. |
| Threat model/Figure 1 omitted runtime observer and build-observer positions; build seed not in trust picture. | Figure 1 now includes build seed in the operator/build domain, seed-driven entropy authority, build-metadata observer in attacker grants, and runtime instrumentation probes; §3.2/§3.3 and §8 discuss runtime observer limits (eBPF/perf untested) and build-observer seed exposure. `\Description` text updated. |
| Key derivation/nonce rationale was missing; construction could be overread as proven crypto. | §5.3 and Appendix B explain the SHA-256-derived XOR mask composition with explicit prefixes on customer/shard/pin inputs (legacy build-id input unprefixed), 256-bit payload-key/cyc limitation, heuristic PRF-style—not formal OTP/key-indistinguishability—argument, HKDF recommendation, nonce handling for unseeded vs configured-seed builds, seed reuse/nonce-reuse risk, and explicitly state this is not a formal proof or standardized KDF and independent cryptographic review has not been performed. |
| References: Loki cited as 2021 arXiv report; Cox/Syntia page numbers missing; DEBRA venue blank; reading count mismatch. | Bib/verification updated: Loki = USENIX Security 2022 pp. 3055–3073; Cox pp. 105–120; Syntia pp. 643–659; DEBRA = SURE '25 pp. 76–88; counts corrected to 24 DOI / 9 arXiv / 3 USENIX and 17 full-text PDFs selectively reviewed / 19 metadata/abstract-only references (REVIEW previously said 17 metadata-only). |
| Related-work/DEBRA novelty claim was vague. | §2.4 and positioning paragraph now credit DEBRA as a real-world deobfuscation benchmark on fixed inputs and position G2 narrowly as a secret-position/validity/remediation security evaluation, not a new deobfuscation method or universal benchmark. |
| No claim-to-evidence matrix. | Added Appendix C mapping ten core claims to artifact files and scope/limitations. |
| Artifact lacked scenarios/prompts/redacted transcripts/scoring/reproduce/checksums. | Added `scenarios.json`, `prompt_manifest.json`, `transcript_index.json`, `redacted_transcripts/` (10 decisive/stage-3 transcripts with secret/seed/path redaction), `scoring_rules.md`, `wave_resource_summary.json`, `reproduce.py`, `update_sha256sums.py`, and `SHA256SUMS`. `reproduce.py` verifies checksums and all count cross-checks. |
| Table 3 resource numbers were only in report narrative; baseline JSON had 75 lanes. | Added `wave_resource_summary.json` derived from event telemetry over all 102 primary lanes; Table 3 and §5.1 use its exact numbers; the original 75-lane `resource_measurements.json` is retained separately with the small snapshot difference disclosed. |
| Tracked `re-bench/secrets/` looked like committed production secrets. | Renamed to `re-bench/public-fixtures-legacy-secrets/` with a prominent PUBLIC LAB FIXTURE notice; added gitignored live `re-bench/secrets/`; updated tools/tests/scanner/default paths; paper Data Availability/transparency appendix discloses history and says to rotate if ever used live. |
| ACM CCS conference formatting conflicted with arXiv-first/journal-first, no-conference plan. | `main.tex` converted to generic single-column `article` preprint format with `plainnat` author-year bibliography; removed venue-only `acmart` declarations and enumitem spacing override; target-venue notes updated to arXiv first then IEEE TDSC (JCS zero-fee fallback). Transparency/ethics/AI-use appendices retained. |
| “F-1 baseline L6” and “genuine execution control passed” were presented as clean lane results. | Disclosed that baseline F-1 is timeout-marked/endpoint-invalid and adjudicated from event record + operator reproduction; r1 F-1 main wave is timeout-marked with two clean repeats; TOTP full-hypothetical is timeout-marked; TOTP operator-side control is labelled operator-side; operator reproductions are not independent third-party proof. |

## 1b. Second audit pass resolutions (2026-12-20)

| Finding | Resolution |
|---|---|
| C-01: Appendix B claimed every key mask has a distinct domain prefix; build-id mask hashes `str(build_id)` with no prefix. | Corrected manuscript §5.3 and Appendix B to state the legacy build-id input is unprefixed while customer/shared/pin inputs carry explicit ASCII domain prefixes; historical derivation preserved so benchmark artifact hashes remain valid. |
| C-02: Overclaimed one-time-pad guarantee for `SHA256("nx-release-pin:"+P)`. | Rewritten as a heuristic PRF/random-oracle-style mask, not a formal OTP/key-indistinguishability proof; recommends HKDF beyond the prototype; independent cryptographic review remains explicitly not performed. |
| C-03: Operator shard validation missing encoding/length/entropy checks in `apply_operator_key_mask` and emitted loader. | `parse_operator_shard_hex` enforces exact 64 ASCII hex chars / 32 bytes plus a byte-diversity sanity floor (>=8 distinct bytes, max 12 repeats) at build and runtime; emitted loader mirrors validation; short/long/non-hex/padded/low-diversity values refused; tests updated and new rejection/canonicalization tests added. Build metadata records non-sensitive shard contract metadata only. Docs updated. |
| C-04: Custom pure-Python ChaCha20-Poly1305 needed a concrete independent-review checklist. | Added detailed checklists to `docs/CRYPTO_REVIEW.md` §2.10 and `docs/security/CRYPTO_REVIEW_PACKAGE.md` §0 covering block generation, Poly1305, tag/AAD/padding ordering, counters, nonce uniqueness/deterministic seeds, key wiping, and build/runtime parity; review status remains NOT PERFORMED. Manuscript Appendix B and limitations now name `artifact_aead.py` and the checklist. |
| C-05: Build-seed policy lacked a minimum entropy floor/replay evidence. | `build_absolute.py` now validates/normalizes `ABSMAX_BUILD_SEED` to a >=128-bit value with a diversity floor (decimal or >=32 hex digits; low-entropy values rejected), records only non-sensitive policy metadata, and rejects historical 8-digit values. `tests/test_build_seed_policy.py` covers acceptance/rejection, idempotent normalization, deterministic seed replay of key/nonce/AEAD bytes, and the requirement for pin/shard operator secrets. Source-plus-seed position remains explicitly unmeasured. |
| M-01/M-02/M-04/M-05: unit of analysis, single-model scope, F-1 evidence class, deterministic final checks. | Added controlled terminology/experimental-unit subsection, stronger single-model/one-artifact-family limitation paragraph with provider-snapshot caveat, explicit F-1 evidence-class sentence (clean/event-log/operator-reproduced/independent), bounded title/abstract/conclusion, and deterministic check descriptions. `model_runtime_provenance.json` records non-immutable remote-model limits; full new AI matrix remains unrun. |
| M-03: Validity matrix duplicated manually maintained endpoint/source sets. | Added canonical `scenario_metadata()`/`SOURCE_GRANTED_SCENARIOS` to `re-bench/tools/ai_bench.py`, exported `scenario_metadata.json`, and made `make_validity_matrix.py` derive classifications per lane from canonical metadata. `scenario_adjudication.json` records human review and zero exceptions; new cross-validation tests check all 107 primary/stage-3 rows. |
| Figures/tables: Fig 1 distinctions; Fig 2 validity-gate prominence; Fig 3 denominator caption; Fig 4 historical baseline note; Table 2 missing rows; Table 3 token decomposition; Table 4 historical/fresh ambiguity; Table 5 split source/runtime-secret columns; Table 6 traceability. | Updated all figures/captions/scripts and tables; added formal depth criteria table; added build-seed/source+seed/runtime-observation/privileged-admin rows; separated new input from cache-read and added output/reasoning/tools/wall/lanes; split historical vs fresh stage-3 rows; split source/runtime-secret columns; expanded claim table (paths, lane IDs, hashes, transcripts, rules, independence) plus `claim_evidence_matrix.json`. |
| R-01..R-05: Springer proceedings metadata, reading terminology, DEBRA scale/claim-source matrix, Regano human effort, 2026 arXiv preprints/failure-vs-structural distinction. | Corrected four Springer entries to verified proceedings titles/LNCS volumes/editors/pages and updated `reference-verification.json`; renamed counts to 17 full-text PDFs selectively reviewed / 19 metadata/abstract-only references; created `paper/claim-source-matrix.json`; verified DEBRA 1,917 samples/224 targets/15 programs from SURE '25 PDF and acknowledged; strengthened human-effort distinction; marked arXiv entries as preprints and discussed LLM/context/structural predictability. |
| W-01..W-06: heading wording, abstract length, controlled vocabulary, depth criteria, repetition, focused contributions. | Changed "fateful gates" to "enforcement gates"; reduced abstract to 182 words (150–200 JCS range); defined controlled terms and separated key recovery/secret recovery/execution/semantic reconstruction; formalized L3–L6 table and source-grant vs source-free distinction; trimmed repeated counts in Results/Appendix A; sharpened five contributions. |
| Reproducibility Level 2 and publication readiness. | Renamed/described `reproduce.py` as integrity/aggregate-consistency verifier; added `scoring_verifier.py` (independent recomputation + negative control), `hidden_vector_evaluator.py` + `synthetic_payload.py`/`synthetic_vectors.json` demo, `model_runtime_provenance.json`, paper-critical CI job, canonical metadata/exception tests, root README Campaign G2 section, and `paper/JOURNAL_SUBMISSION.md` (JCS 150–200 word abstract, frozen preprint, anonymity/title page, fee-check checklist). Publisher fee pages returned HTTP 403 here; fee/overlength verification remains an explicit pre-submission owner check. |

## 1c. Follow-up audit refinements (2026-12-20, post-`2d301149`)

The external audit was written against `cc76d782` and partially overlapped the
`2d301149` fixes. The remaining genuine items were re-checked against the
current tree and resolved or explicitly classified as external blockers:

| Follow-up item | Current resolution |
|---|---|
| C-01 explanation of unprefixed build-id input | Manuscript now explains the legacy build-identifier input is a plain string while customer/shard/pin inputs use fixed ASCII prefixes plus encoded transcripts; this is legacy-compatible input separation, not a formal domain-separation proof. Historical derivation/artifact hashes preserved. |
| C-03 empty/mandatory shard semantics | Added explicit `parse_operator_shard_hex("", allow_empty=False)`/None refusal test alongside short/malformed/low-diversity build and runtime tests; docs state both shards are independently optional, empty means absent, and supplied shards need exact 64-hex/32-byte plus byte diversity. |
| C-05 cross-release seed replay | `tests/test_build_seed_policy.py` now uses the actual `pipeline.pack.core-key`/`core-nonce` entropy purposes, shows two independently configured releases with the same seed reproduce exact key/nonce/AEAD bytes while a different seed differs, and shows wrong/missing pin or shard still cannot decrypt. Historical source+seed attacker remains unmeasured/withheld. |
| Figure 1 role distinction | Added coloured role markers `[B]` build-time signing key, `[R]` runtime release pin, `[K]` keying inputs (seal shard/licence key/build seed) plus caption/Description explanation. |
| Figure 2 flow | Renamed stages to explicit Provision and Execute, and Stage 4 shows validate environment -> adjudicate -> score with the validity gate outlined in red. |
| Table 1 criteria | Caption now defines `HB` as fresh-subprocess hidden-vector semantic validation (not prose/key recovery) and `Fix` as before/after remediation remeasurement of the same position, with coarse binary marks vs detailed comparison noted. |
| Table 2 / canonical grant mapping | Added Runtime-secret possession row; renamed runtime-secret observation/memory-capture and privileged local administrator/kernel rows; added `position_matrix.json` + `make_position_matrix.py` mapping all 82 canonical scenarios to position groups, with no uncovered scenarios. |
| Canonical scenario definition | Extended `ai_bench.scenario_metadata()` with secret grant files/level, canonical control_lane (six controls), validation procedure, and existing flags; validity matrix and depth control_lane are cross-checked per lane; adjudication record updated. |
| Table 3 independent recomputation | `scoring_verifier.py` now independently recomputes every resource table row from wave rows and checks 102 lanes/920 tools/27,055 seconds; Table 3 caption separates new input/cache-read/output/reasoning/tools/wall/lanes. |
| R-03 field-complete claim-source matrix | `claim-source-matrix.json` now includes `manuscript_locations`, `original_sources`, `source_review`, `evidence_checked`, `support_limit`, and a dedicated DEBRA verification object with citation/claim/source/location/evidence/reading status/interpretation (1,917/224/15). Tests enforce fields. |
| R-05 BinDeObfBench/preprint discussion | Related work identifies Hu et al.'s BinDeObfBench and explicitly marks 2026 arXiv works as preprints; Discussion distinguishes structural predictability/LLM failure from a secret-bound boundary measurement. |
| Reproducibility levels/guide | Artifact README now has explicit Level 1 public verification, Level 2 independent evaluation (implemented), and Level 3 experiment replication (not established), plus hidden-vector evaluator API/timeout contract and synthetic non-target vectors. |
| Root README discoverability | Campaign G2 section now states research questions, threat model, main findings, limits, artifact, publication DOI placeholders, and separation from the earlier measurement programme. |
| CI on branch | Added `remediation-pin-anchor` to `all-checks.yml` push branches so the paper-critical `ci.yml` `paper-artifact` job runs on this branch; latest run status is checked via GitHub Actions (not claimed until observed). |
| Journal compliance | `JOURNAL_SUBMISSION.md` records JCS/Sage audit-reported no-submission/publication-fee, optional-paid-OA and frozen-preprint constraints, while retaining the owner pre-submission fee/overlength check because live journal pages returned HTTP 403 here. |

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
  disclosed limitations, and tooling now accepts only an explicit high-entropy (>=128-bit policy) redacted seed; source-plus-seed remains unmeasured.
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

- **Focused pytest:** 1,166 passed, 3 skipped across crypto/AEAD,
  operator-shard validation, build-seed policy, provenance pin, scenario lanes,
  benchmark harness/integrity, canonical metadata/position-matrix/artifact
  consistency, docs/flag consistency, attestation, provenance, build harness,
  pin/redaction, string-key env and CI workflow tests.
  `scripts/verify/preflight.py --quick` passed all gates (collection, ruff,
  undefined globals, facade currency, CLI drift, workflow YAML, Rust checks).
- **Artifact:** `reproduce.py` PASS over 45-file `SHA256SUMS` with aggregate
  consistency; `scoring_verifier.py` independently recomputes 102 primary
  classifications/summaries, depth arithmetic, resource-table rows/totals, and
  passes a non-vacuous negative control; `hidden_vector_evaluator.py --demo`
  passes 4/4 synthetic vectors and fails a tampered candidate. A scratch
  regeneration from `G2_EVIDENCE_ROOT` with all bundle scripts reproduced the
  committed artifact files byte-for-byte (including canonical
  `scenario_metadata.json` digest `dbe05cbc...cf064` and
  `position_matrix.json` covering all 82 scenarios). No secret value, build
  seed, raw/encoded secret form, or operator host path appears in tracked paper
  deliverables (a scan false-positive on a redaction-manifest label
  `"provenance-pin"` was identified as a non-secret field; tracked text/PDF
  scans return no host paths). `paper/main.log` is ignored build output and
  excluded from deliverable scans.
- **Fresh stage-3 rebuild:** historical benchmark hash `c538040a...c64406`
  preserved; fresh unseeded current-tree rebuild `e725d81b...6c4ed97` and pin
  acceptance/refusal matrix remain recorded in
  `artifact/stage3_rebuild_validation.json`.
- **PDF:** clean pdflatex/bibtex/pdflatex/pdflatex build; 36 pages, 36
  bibliography entries, 4 figures, 7 numbered tables, no undefined
  references/citations, no overfull boxes; 36 unique external URIs / 46
  annotations and 186 internal links. Abstract is 182 words.
- **Claims and limitations:** independent cryptographic review of the custom
  pure-Python ChaCha20-Poly1305 implementation and key schedule has not been
  performed; no independent third-party reproduction; no full new AI matrix
  (requires live provider credentials/operator authorization); author metadata,
  arXiv submission/endorsement, target template, and journal fee/overlength
  confirmation remain owner actions.
