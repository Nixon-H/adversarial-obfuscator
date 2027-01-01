# Submission and journal compliance notes

**Status:** owner/operator action required before submission. The manuscript is
formatted as a generic single-column `article` preprint; do not reuse the
earlier ACM `sigconf` output.

## Target sequence

1. **arXiv `cs.CR` (cross-list `cs.SE`)** — primary preprint target. Replace
   the anonymous author placeholder with real names/affiliations (arXiv does
   not require anonymity), confirm the arXiv license, and check whether the
   submitting author needs an arXiv endorsement for `cs.CR` before upload.
   The Campaign G2 artifact bundle is referenced in the manuscript; do not
   include withheld operator secrets or seed values in the upload source.
2. **Journal — Journal of Computer Security (JCS)** is the primary target
   (strong scope fit, preprints accepted, standard route reported fee-free;
   confirm current publisher policy and fees at submission time).
   **Computers & Security** is the second target (subscription route reported
   without author publication fee; optional OA APC), and **Journal of
   Information Security and Applications** is a practical-security
   alternative. **IEEE TDSC** is the most ambitious option and should be
   considered only after the manuscript is shortened to its 12-page regular
   limit and the independent-review/reproduction gaps are addressed (TDSC
   currently lists mandatory overlength charges beyond 12 pages). No
   conference attendance or conference proceedings submission is planned.

## JCS-specific constraints

- **Abstract length:** JCS requires a 150–200 word abstract. The current
  manuscript abstract is **200 words** (verified by the repository test
  `tests/test_paper_artifact_consistency.py::test_manuscript_bounded_title_abstract_and_depth_table`).
- **Frozen arXiv preprint during review:** freeze the arXiv manuscript while
  JCS peer review is active; do not post a revised version to arXiv during
  review. Record the exact frozen arXiv identifier/version in the cover letter
  and submission system, and check the current JCS preprint policy at
  submission time.
- **Anonymity / separate title page:** The publisher page uses ambiguous
  "single-anonymous" terminology, but its explicit file-submission instructions
  say to remove identifying information from the manuscript and provide a
  separate title page that is not sent to reviewers. Do not confidently assert
  that reviewers see author identities without editorial-office clarification.
  Prepare the JCS submission as an anonymized main manuscript plus a separate
  title page with author names, affiliations, corresponding author, ORCIDs,
  acknowledgements, funding, competing interests, and data/software
  availability; confirm the terminology with the editorial office. For arXiv,
  compile a separate version containing actual owner-provided author metadata.
- **Cover letter:** state the research question, bounded single-model-lane
  scope, F-1/F-1b defect and remediation, 102/82 and 65/45 primary denominators (plus 48/33 and 77/58 endpoint-policy sensitivity), the
  artifact reproducibility bundle, and all limitations (operator-side
  reproductions, no independent third-party validation, no independent
  cryptographic review, historical 8-digit build-seed reuse withheld). The
  post-remediation 76-scenario full-matrix rerun has been executed (2/76
  exact recoveries, all provisioned-provenance) and should be stated as
  remediation evidence, not as an open limitation. The v2-crypto campaign is
  likewise no longer open: the full 76-position attacker matrix completed
  2026-12-31 (1/74 valid-lane exact recovery, provisioned-control outcome;
  zero derived/artifact-broken recoveries; containment-procedure deviation
  disclosed), and the replication programme has completed at pilot depth —
  capability-scaling pilot, full-matrix second-lane replication with the
  sensitivity caveat disclosed, cross-artifact, budget wave, and
  cross-implementation pilot. The genuinely open items are the external ones:
  independent human cryptographic review, independent third-party
  reproduction, independent lane adjudication, the unavailable weak-tier
  evidence, and venue-specific formatting.

## Page/overlength and fee checks (must be completed before submission)

The publisher pages for JCS/Sage and IEEE CSDL returned HTTP 403 to this
environment's automated check. The current external audit reports that the
official JCS/Sage instructions state: subscription access, preprints accepted,
no submission or publication fees, optional paid open-access publishing, and
no updated preprint posting while the manuscript is under peer review; these
statements still require confirmation against the live journal page at
submission time. Before submitting, the corresponding author must check the
current journal pages for:

- article processing charges (APC), submission fees, and open-access options;
- mandatory overlength/page charges and the page/word limits for the target
  article type;
- colour-figure or supplementary-material charges;
- whether the zero-fee fallback assumption still holds for JCS;
- arXiv/venue dual-submission and frozen-preprint rules.

The external audit also reports IEEE TDSC's regular page limit as 12 pages,
overlength charges of $220 per additional page, and an optional hybrid
open-access APC of $2,800. Because the manuscript is 72 pages in generic
single-column format, calculate the final IEEE two-column length before
choosing TDSC; the subscription route avoids the optional OA APC but may still
incur mandatory overlength charges.

Do not submit to a fee-bearing venue until the owner has accepted the quoted
charges.

## Formatting checklist

- [ ] Build separate submission versions: arXiv with owner-provided real
      author metadata; JCS anonymized main manuscript plus a separate title
      page not sent to reviewers (confirm terminology with editorial office);
      TDSC with IEEE journal formatting.
- [ ] Apply the chosen venue's LaTeX template and bibliography style only
      when submitting to that venue: IEEE format for TDSC; Sage Vancouver
      referencing/template for JCS; keep the generic `article` preprint for
      arXiv.
- [ ] Verify abstract is 150–200 words (currently 200).
- [ ] Verify references/URLs (70 entries) and apply the venue bibliography style.
- [ ] Include data/software availability statement and artifact bundle pointer;
      no secret values, credentials, or build-seed value anywhere.
- [ ] Include AI-use/ethics/competing-interest statements as required by the
      venue and keep the bounded claims (single model lane, one artifact
      family, operator-side reproductions).
- [ ] Check the target venue's current fee/overlength policy before submitting.

## Remaining external blockers (not resolvable locally)

- Author names/affiliations, title-page data, arXiv endorsement/submission,
  target-journal template/cover letter, and fee acceptance are owner actions.
- Independent cryptographic review of `obfuscator/core/crypto_profile_v2.py`,
  `obfuscator/core/artifact_aead.py`, and the key schedule; until then the
  paper remains a bounded empirical case study, not a cryptographic security
  guarantee.
- Independent third-party reproduction/security certification, including
  adjudication of `endpoint_required`, `source_granted`, contamination, and
  `scorable` fields by a second reviewer.
- Any FUTURE benchmark matrix (requires live provider credentials and
  operator authorization); no live credentials are assumed in this
  repository. Note the v2-profile matrix itself is no longer open: the
  76-position attacker campaign on the frozen v2 artifact completed
  2026-12-31 — this bullet governs only future measurements, such as the
  PCSE validation programme or campaigns against rotated secrets.
- Cloudflare API token rotation, live Worker rollout, and physical
  phone/biometric validation remain owner-only.
