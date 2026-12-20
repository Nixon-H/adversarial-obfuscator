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
2. **Journal — IEEE Transactions on Dependable and Secure Computing (TDSC)**
   primary target; **Journal of Computer Security (JCS)** zero-fee fallback is
   to be confirmed with the publisher before submission (see fee checks
   below). No conference attendance or conference proceedings submission is
   planned.

## JCS-specific constraints

- **Abstract length:** JCS requires a 150–200 word abstract. The current
  manuscript abstract is **182 words** (verified by the repository test
  `tests/test_paper_artifact_consistency.py::test_manuscript_bounded_title_abstract_and_depth_table`).
- **Frozen arXiv preprint during review:** freeze the arXiv manuscript while
  JCS peer review is active; do not post a revised version to arXiv during
  review. Record the exact frozen arXiv identifier/version in the cover letter
  and submission system, and check the current JCS preprint policy at
  submission time.
- **Single-anonymous / title page:** JCS uses single-anonymous review in which
  reviewers do not know author identities. Prepare a separate title page with
  author names, affiliations, corresponding author, ORCIDs, acknowledgements,
  funding, competing interests, and data/software availability. Keep the main
  manuscript's anonymous placeholder until the target venue requires names;
  remove identifying self-citations or phrasing if required by the venue.
- **Cover letter:** state the research question, bounded single-model-lane
  scope, F-1/F-1b defect and remediation, 102/82 and 48/33 denominators, the
  artifact reproducibility bundle, and all limitations (operator-side
  reproductions, no independent third-party validation, no independent
  cryptographic review, historical 8-digit build-seed reuse withheld, full new
  AI matrix not rerun).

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

Do not submit to a fee-bearing venue until the owner has accepted the quoted
charges.

## Formatting checklist

- [ ] Replace anonymous author block/title page metadata with owner-provided
      names, affiliations, corresponding author, and ORCIDs.
- [ ] Apply the chosen venue's LaTeX template only when submitting to that
      venue (keep this generic `article` preprint for arXiv).
- [ ] Verify abstract is 150–200 words (currently 182).
- [ ] Verify references/URLs and apply the venue bibliography style.
- [ ] Include data/software availability statement and artifact bundle pointer;
      no secret values, credentials, or build-seed value anywhere.
- [ ] Include AI-use/ethics/competing-interest statements as required by the
      venue and keep the bounded claims (single model lane, one artifact
      family, operator-side reproductions).
- [ ] Check the target venue's current fee/overlength policy before submitting.

## Remaining external blockers (not resolvable locally)

- Author names/affiliations, title-page data, arXiv endorsement/submission,
  target-journal template/cover letter, and fee acceptance are owner actions.
- Independent cryptographic review of `obfuscator/core/artifact_aead.py` and the
  key schedule.
- Independent third-party reproduction/security certification.
- A full new AI benchmark matrix (requires live provider credentials and
  operator authorization); no live credentials are assumed in this repository.
- Cloudflare API token rotation, live Worker rollout, and physical
  phone/biometric validation remain owner-only.
