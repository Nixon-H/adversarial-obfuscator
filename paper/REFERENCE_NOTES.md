# Reference Verification and Reading Notes

**Date:** 2026-12-22
**Scope:** all references used in `paper/main.tex`.

## Verification method

Counts in the per-category bullets below describe the original 55-entry
reference list as audited on 2026-12-21.  The seven additions of
2026-12-25/26 (the commercial-protector and program-analysis-resistance
positioning literature, itemised below) were verified at insertion time via
DOI/Crossref/publisher/arXiv-v2 metadata, bringing the list to all 62
entries.  The six additions of 2026-12-30 (Nishizaka et al. BAR 2026,
CrackMeBench, Humans vs. Machines, Banescu et al. USENIX 2017, Ceccato et
al. EMSE 2014, and the DeepSeek-V4.1-Flash vendor model card) were verified
at insertion time during external-audit remediation via OpenAlex/arXiv API
metadata and verbatim claim checks against the published abstract or text,
bringing the list to all 68 entries.  The two additions of 2026-12-31
(SRE-Bench, arXiv:2608.11469v2; WiREBench, arXiv:2612.06370, NeurIPS 2026
Evaluations \& Datasets) were verified at insertion time against the published
arXiv abstract pages verbatim, after the external audit's
literature-completeness finding identified both as missing realistic-scale
agentic reverse-engineering benchmarks, bringing the list to all 70 entries.

- **DOI journal/conference articles (25 entries):** 24 metadata records
  were retrieved programmatically from the OpenAlex works API
  (`openalex_dois.json` in the working reference cache) after resolving each
  DOI; the Collberg/Thomborson IEEE TSE 2002 record was checked separately
  through DOI/Crossref/publisher metadata. BibTeX generated from the returned
  title, authors, year, venue, DOI, and pages. Cross-checks included matching
  DOI/title/year and checking author lists against downloaded PDF first pages
  where available.
- **arXiv preprints (10 entries):** metadata retrieved from the arXiv API
  (`export.arxiv.org/api/query`) for each arXiv identifier; BibTeX generated
  from the returned title, authors, date, arXiv ID, and abstract page.
- **USENIX papers (4 entries):** Syntia and N-variant have cached official
  USENIX PDFs (`syntia2017.pdf`, pages 643--659 in the 26th USENIX Security
  Symposium; `nvariant2006.pdf`, pages 105--120 in the 15th USENIX Security
  Symposium). Loki's USENIX Security 2022 metadata/pages 3055--3073 are
  verified from the official record, while the cached selectively reviewed
  text is the arXiv technical report rather than the USENIX camera-ready.
  The in-toto USENIX Security 2019 entry (pages 1393--1410) is verified from
  the official USENIX metadata/verification record; its full text is not in
  the local PDF cache.
- **Standards and framework documents (11 entries):** six RFCs (RFC 8439,
  RFC 5869, RFC 6238, RFC 4226, RFC 4086, RFC 5116) verified from RFC Editor
  metadata/DOIs; three NIST Special Publications (SP 800-57 Part 1 Rev. 5;
  SP 800-218; SP 800-90A Rev. 1) verified from NIST CSRC metadata/DOIs; and
  two specification/project pages (SLSA v1.0 specification; in-toto project
  documentation) verified from their official pages. These are
  metadata/standard-page checks rather than downloaded PDFs.
- **Technical report (1 entry):** the 1997 Collberg et al. taxonomy is a
  metadata-verified University of Auckland technical report (Report 148;
  handle 2292/3491; OpenAlex record).
- **Full-text PDFs:** 19 open-access PDFs are present in the operator-local
  reference cache (`paper-refs/pdfs/`), converted with `pdftotext`, and
  selectively reviewed (abstract, introduction/approach, and conclusion; key
  claims extracted to `reading_notes.json`); these are described as **19
  full-text PDFs selectively reviewed**, not as complete line-by-line
  readings. The other **39 metadata/abstract-only references**
  (including the 1 technical report and the 7 positioning references added
  2026-12-26) were retained only with verified
  metadata/abstracts (the DEBRA abstract/
  introduction was additionally checked from its open-access SURE '25 PDF;
  the December 2026 Schmidt et al. study was checked from the arXiv API
  abstract) and are cited with bounded positioning rather than precise
  unverified technical claims. In addition, the **11 standards/specification
  entries** above were verified from official metadata/pages (not downloaded
  PDFs).

**Coverage check:** `paper/main.tex` cites all 70 entries in
`paper/references.bib` (33 journal/conference DOI articles, 15 arXiv preprints,
6 USENIX entries, 6 RFCs, 3 NIST Special Publications, 5 specification/project
pages, 1 university technical report, 1 IACR ePrint preprint); `main.bbl`
contains 70 bibliography
items; no uncited entries and no missing citation keys. Count reconciliation
(2026-12-31, external-audit item): the categories overlap by design --- the 5
specification/project pages in this decomposition comprise 2
specification/project pages proper (SLSA, in-toto) plus 3 vendor product/model
pages (VMProtect, Themida, DeepSeek model card), and the **11
standards/framework entries** counted separately above are exactly the 6 RFCs,
3 NIST Special Publications, and those same 2 specification/project pages ---
they are not additional entries beyond the coverage decomposition. The local
PDF cache holds 19 cached papers, each as an official PDF plus its extracted
text (the earlier 17 figure in the claim-source matrix was a stale count
predating two cache additions; corrected there the same day). The four 2026-12-25
positioning additions (Falcarin et al. MATE model, Zhang et al. Cybench,
Costan & Devadas SGX, Halderman et al. cold-boot key residue) and the seven
2026-12-26 additions (VMProtect and Themida/Code Virtualizer product pages;
Sharif et al. Rotalume; Yadegari & Debray symbolic execution; Banescu et al.
symbolic-execution resilience; Eyrolles et al. MBA simplification;
Ugarte-Pedrero et al. packer SoK -- added after external simulated review
flagged the missing commercial-protector and program-analysis-resistance
literature) are metadata/abstract-verified only.

## Live link and metadata audit (2026-12-21)

- **All 55 then-existing entries rechecked/live metadata checked** (the seven 2026-12-25/26 additions postdate this audit and were verified at insertion): 34 DOI records -- 25
  journal/conference via the DOI handle API/OpenAlex/Crossref metadata, plus
  6 RFCs and 3 NIST Special Publications via DOI metadata and official RFC
  Editor/NIST CSRC pages; 10 arXiv records via the arXiv API and
  `arxiv.org/abs`; 4 USENIX entries via official conference pages/metadata
  (cached official PDFs for Syntia/N-variant, arXiv technical-report full text
  for Loki, and no cached in-toto full text); 2 specification/project pages
  (SLSA v1.0, in-toto) via
  their official pages; 1 technical report via OpenAlex and the University of
  Auckland ResearchSpace handle 2292/3491. New December 2026 checks: arXiv
  2612.05213v1 (title, authors, cs.CR, date, abstract); all 10 arXiv
  primary categories rechecked via the arXiv API (five are cs.SE, five cs.CR);
  Collberg et al. Technical Report 148; Collberg/Thomborson IEEE TSE
  28(8):735--746 DOI
  10.1109/TSE.2002.1027797; RFC 5116; and correction of the Jelodar et al.
  author name to Ali Ghorbani against the Crossref publisher record.
- **RFC status and author-order correction:** RFC 5869 is an Informational
  RFC, not Internet Standards Track, and is described in the manuscript as a
  well-specified KDF rather than a standardised one. RFC 6238's author order
  was corrected to D. M'Raihi, S. Machani, M. Pei, J. Rydell from the RFC
  Editor/RFC text; RFC 8439/4226/6238 are Informational and RFC 4086 is Best
  Current Practice 106.
- **Compiled PDF links:** 72 pages (71 before the position-conditioned-methodology positioning paragraph added in the same round; 71 after the 2027-01-01 audit-round integration — cross-implementation replication subsection, claim-index renumbering to unique C22, and the related-work comparison table conversion to a multipage longtable repairing the clipped page-9 rendering; 66 after the same-day NXS1 independent-context review integration added its disclosure completeness paragraph, 65 after the fresh visual-QA pass — the audit's inspection item — rebalanced the claim-evidence longtable column proportions, converted the assurance table to a breakable layout recovering clipped rows, and recovered a clipped comparison-table row; and after the NXAE2 engineering-material compression into a scoped summary pointing at the companion engineering documents — the audit's presentation item — down from 77 after the 2026-12-31 replication-program additions — cross-architecture matrix resolution, cross-artifact, budget-sensitivity, weak-tier amendment — and the 2026-12-26 simulated-review additions; earlier counts were 65 after 2026-12-26, 63 after 2026-12-25, 58 after 2026-12-23, 52 after the first audit revision, 47 after 2026-12-21 v2, and 46 pre-v2); 70 `\bibitem` entries; every BibTeX `url` field
  appears as an external PDF link annotation (61 unique URIs, 77 external
  annotations due wrapped URLs) with no missing or unexpected URI; no
  unresolved citation/reference markers or `??`, no overfull boxes.
- **Proceedings metadata correction:** the four Springer entries now use the
  verified proceedings titles, LNCS volumes, editors, and page ranges from the
  Springer book/chapter pages: DynOpVm ACNS 2019 (LNCS 11464, pp. 155--174);
  Lepoint et al. SAC 2013 (LNCS 8282, pp. 265--285); Michiels et al. SAC 2008
  (LNCS 5381, pp. 414--428); De Mulder et al. INDOCRYPT 2010 (LNCS 6498,
  pp. 292--310). DOIs and page ranges are preserved.
- **Machine-readable verification metadata:** `reference-verification.json`
  now records all 70 entries with standardized `authors`, `title`, `venue`,
  `year`, `volume`, `issue`, `pages`, `doi`, `url`, `verified_via`,
  `verification_date`, plus `claim_ids`/`claim_support` linking each reference
  to its claim-source-matrix claim, manuscript locations, review depth and
  support limit; non-applicable fields are explicitly `null`.
- **Preprint status:** all 2026 arXiv entries (and the older arXiv entries)
  are marked as arXiv preprints in BibTeX and in `reference-verification.json`;
  they are not treated as archival peer-reviewed publications.
- **Cache ledger notes:** the local PDF cache has 19 PDFs/texts (in-toto 2019 full text is not cached; it is verified from official USENIX metadata/verification); the cached Loki text is the arXiv technical report rather than the USENIX camera-ready; arXiv:2612.05213 metadata was independently re-fetched for the 2026-12-22 audit and the local `arxiv_metadata.json` cache now includes the fetched `2612.05213v1` record.
- **DEBRA verification:** the SURE '25 open-access PDF abstract/introduction
  confirms 1,917 obfuscated programs derived from 224 function-level targets
  across 15 real-world open-source programs; the paper acknowledges this scale
  while distinguishing its fixed-input deobfuscation benchmark from \gtwo's
  secret-position/remediation study.
- **Human-effort distinction:** Regano et al. directly study human
  comprehension/attack effort; our token, tool-call, and wall-clock numbers
  are AI-agent harness budgets and are not human time or effort.
- **Citation-context correction:** the white-box AES sentence in Related Work
  now cites the white-box cryptanalyses for key extraction without attributing
  the cited subsequent papers to Billet et al.; the BGE attack is no longer
  named without its own separately verified reference.
- **Verified page numbers and remaining metadata:** Cox et al. pages
  105--120 and Syntia pages 643--659 were verified from the official USENIX
  PDFs; Loki is the USENIX Security 2022 paper (pages 3055--3073), not the
  arXiv technical report; DEBRA is the SURE '25 workshop paper (pages
  76--88). The only remaining BibTeX page warning is `pucher2022ofci`, whose
  authoritative metadata exposes no page range. `xu2020layered` carries its
  verified article number and page count (`Article 9, 18 pages`);
  `regano2026empirical` and `jelodar2026llmsecurity` use their Elsevier
  article identifiers (`104881`, `104390`) rather than apparent one-page
  ranges. `collberg1997taxonomy` is included in the bibliography after
  metadata verification (it was previously, incorrectly, left in the
  excluded-candidates table).

## References used (all 70)

| Key | Work | Identifier | Source review | Role in paper |
|---|---|---|---|---|
| `barak2012` | Barak et al., On the (im)possibility of obfuscating programs | DOI 10.1145/2160158.2160159 | metadata/abstract only (PDF 403) | impossibility bound / scoped claims |
| `schrittwieser2016` | Protecting software through obfuscation: can it keep pace? | DOI 10.1145/2886012 | metadata/abstract only (PDF 403) | survey / arms race |
| `larsen2014sok` | SoK: Automated Software Diversity | DOI 10.1109/SP.2014.25 | metadata/abstract only | diversity framing / cost proxies |
| `hosseinzadeh2018` | Diversification and obfuscation techniques: systematic review | DOI 10.1016/j.infsof.2018.07.007 | metadata/abstract only (PDF 403) | diversity/obfuscation survey |
| `xu2020layered` | Layered obfuscation: taxonomy for layered security | DOI 10.1186/s42400-020-00049-3 | full-text PDF selectively reviewed | taxonomy / layered mechanisms |
| `anckaert2007` | Program obfuscation: a quantitative approach | DOI 10.1145/1314257.1314263 | metadata/abstract only | quantitative evaluation motivation |
| `wang2019codiver` | CoDiver: invalidating analysis knowledge via partition diversity | DOI 10.1109/ACCESS.2019.2954165 | full-text PDF selectively reviewed | virtualization/diversity prior |
| `xue2018dcvp` | DCVP: exploiting code diversity to enhance code virtualization protection | DOI 10.1109/PADSW.2018.8644535 | full-text PDF selectively reviewed | diversification prior |
| `cheng2019dynopvm` | DynOpVm: VM-based obfuscation with dynamic opcode mapping | DOI 10.1007/978-3-030-21568-2_8 | metadata/abstract only | VM mapping prior |
| `srebench2026` | Spence et al., SRE-Bench: realistic contamination-free reverse-engineering benchmark | arXiv 2608.11469v2 | metadata/abstract only (arXiv abstract verbatim-verified) | realistic-scale agentic RE benchmark / novelty-claim narrowing |
| `wirebench2026` | Maxwell et al., WiREBench: black-box application reverse engineering in the real world | arXiv 2612.06370 (NeurIPS 2026 E\&D) | metadata/abstract only (arXiv abstract verbatim-verified) | real-world black-box agentic RE benchmark / novelty-claim narrowing |
| `cox2006nvariant` | N-variant systems: a secretless framework for security through diversity | USENIX Security 2006 | full-text PDF selectively reviewed | diversity-execution contrast |
| `michiels2009generic` | Cryptanalysis of a generic class of white-box implementations | DOI 10.1007/978-3-642-04159-4_27 | full-text PDF selectively reviewed | hostile-host key extraction prior |
| `lepoint2014twoattacks` | Two attacks on a white-box AES implementation | DOI 10.1007/978-3-662-43414-7_14 | full-text PDF selectively reviewed | white-box brokenness prior |
| `demulder2010perturbated` | Cryptanalysis of a perturbated white-box AES implementation | DOI 10.1007/978-3-642-17401-8_21 | metadata/abstract only | white-box cryptanalysis family |
| `pucher2022ofci` | Detecting obfuscated function clones in binaries using ML (OFCI) | DOI 10.14722/bar.2022.23005 | metadata/abstract only | function-identification benchmark prior |
| `feng2025debra` | DEBRA: real-world benchmark for evaluating deobfuscation methods | DOI 10.1145/3733822.3764674 | metadata/abstract only (SURE '25 PDF abstract/intro checked) | real-world deobfuscation benchmark (SURE '25; 1,917 obfuscated programs, 224 function-level targets, 15 real-world programs); prior benchmark, not a secret-position/remediation campaign |
| `falcarin2011mate` | Falcarin et al., Guest Editors' Introduction: Software Protection (MATE model) | DOI 10.1109/MS.2011.34 | metadata/abstract only | attacker-position taxonomy (position matrix) |
| `zhang2024cybench` | Zhang et al., Cybench: cybersecurity agent capability framework | arXiv:2408.08926 / ICLR 2025 | metadata/abstract only (arXiv API + ICLR listing) | complementary agent-benchmark literature |
| `costan2016sgx` | Costan & Devadas, Intel SGX Explained | IACR ePrint 2016/086 | metadata/abstract only | attested/remote-execution trust model |
| `halderman2008coldboot` | Halderman et al., Lest We Remember: Cold Boot Attacks on Encryption Keys | USENIX Security 2008 | metadata/abstract only (USENIX + author-page records) | established key-residue finding |
| `chen2025jsdeobsbench` | JsDeObsBench: measuring/benchmarking LLMs for JavaScript deobfuscation | DOI 10.1145/3719027.3744871 | full-text PDF selectively reviewed | LLM deobfuscation benchmark prior |
| `tan2024llm4decompile` | LLM4Decompile: decompiling binary code with LLMs | DOI 10.18653/v1/2024.emnlp-main.203 | full-text PDF selectively reviewed | LLM decompilation capability |
| `xie2024resym` | ReSym: harnessing LLMs to recover variable/data-structure symbols | DOI 10.1145/3658644.3670340 | metadata/abstract only (PDF 403) | LLM symbol recovery prior |
| `choi2026llm4dobf` | Toward efficient deobfuscation via large language models | DOI 10.1109/ACCESS.2026.3660477 | metadata/abstract only (publisher 0 bytes) | efficient LLM deobfuscation prior |
| `regano2026empirical` | Empirical assessment of code comprehension effort for obfuscated programs | DOI 10.1016/j.cose.2026.104881 | metadata/abstract only (PDF 403) | human effort assessment prior |
| `nguyen2026effect` | The effect of code obfuscation on human program comprehension | arXiv 2603.07668 | full-text PDF selectively reviewed | human comprehension study prior |
| `ren2023issta` | Effects of obfuscation on static ML-based malicious JS detectors | DOI 10.1145/3597926.3598146 | metadata/abstract only (PDF 403) | obfuscation/detector measurement prior |
| `mohseni2025llmsobf` | Can LLMs obfuscate code? Systematic analysis into assembly obfuscation | DOI 10.1609/aaai.v39i23.34672 | metadata/abstract only (publisher HTML) | LLM obfuscation/dual use |
| `jelodar2026llmsecurity` | LLM for software security: code/malware analysis and reverse engineering | DOI 10.1016/j.jisa.2026.104390 (author corrected: Ali Ghorbani) | metadata/abstract only | survey positioning |
| `collberg1997taxonomy` | A Taxonomy of Obfuscating Transformations | Technical Report 148, University of Auckland; handle 2292/3491 | metadata only (OpenAlex/ResearchSpace) | foundational obfuscation taxonomy |
| `collberg2002watermarking` | Watermarking, tamper-proofing, and obfuscation - tools for software protection | DOI 10.1109/TSE.2002.1027797 | metadata/abstract only | foundational hostile-host/watermarking framing |
| `schmidt2026binary` | From Binary to Source Code: Measuring LLMs Reverse Engineering Capabilities on Obfuscated Binaries | arXiv 2612.05213 (cs.CR) | metadata/abstract only (arXiv API) | recent LLM binary reconstruction study; complementary objective, not a head-to-head comparison |
| `xu2018vmhunt` | VMHunt: verifiable partially-virtualized binary simplification | DOI 10.1145/3243734.3243827 | metadata/abstract only (PDF 403) | devirtualization tool prior |
| `garba2019saturn` | SATURN: software deobfuscation framework based on LLVM | DOI 10.1145/3338503.3357721 | metadata/abstract only | LLVM deobfuscation prior |
| `blazytko2017syntia` | Syntia: synthesizing the semantics of obfuscated code | USENIX Security 2017 | full-text PDF selectively reviewed | program synthesis deobfuscation prior |
| `schloegel2022loki` | Loki: hardening code obfuscation against automated attacks | USENIX Security 2022, pp. 3055--3073 | full-text PDF selectively reviewed (cached text is the arXiv technical report, not the USENIX camera-ready) | hardened obfuscation prior |
| `sudhir2026pushan` | Pushan: trace-free deobfuscation of virtualization-obfuscated binaries | NDSS Symposium 2027 (forthcoming; venue+DOI 10.14722/ndss.2027.232963 confirmed by the arXiv 2603.18355v2 PubID block, checked 2026-12-25; preprint copy arXiv:2603.18355) | full-text PDF selectively reviewed | trace-free deobfuscation prior |
| `hu2026canllms` | Can LLMs deobfuscate binary code? Systematic pseudocode analysis | arXiv 2604.08083 | full-text PDF selectively reviewed | LLM binary deobfuscation evaluation |
| `queyrut2026morecontext` | More context, mixed results: LLMs for identifier recovery/deobfuscation | arXiv 2611.19043 | full-text PDF selectively reviewed | context/retrieval deobfuscation prior |
| `raubitzek2026predicting` | Predicting LLM deobfuscation failure from structural code complexity | arXiv 2612.19865 | full-text PDF selectively reviewed | failure prediction/complexity prior |
| `pordanesh2024gpt4re` | Exploring GPT-4 efficacy in binary reverse engineering | arXiv 2406.06637 | full-text PDF selectively reviewed | LLM binary RE prior |
| `rong2024disassembling` | Disassembling obfuscated executables with LLM | arXiv 2407.08924 | full-text PDF selectively reviewed | obfuscated disassembly/LLM prior |
| `li2025systematic` | Systematic study of code obfuscation against LLM-based vulnerability detection | arXiv 2512.16538 | metadata/abstract only | obfuscation/LLM robustness |
| `jin2026robustness` | Robustness and trade-offs for code LLMs on protected code | arXiv 2609.04220 | metadata/abstract only | LLM/protected-code robustness |
| `rfc8439` | Nir & Langley, ChaCha20 and Poly1305 for IETF Protocols | RFC 8439; DOI 10.17487/RFC8439 | official RFC metadata | ChaCha20-Poly1305 AEAD specification reference |
| `rfc5869` | Krawczyk & Eronen, HMAC-based Extract-and-Expand Key Derivation Function (HKDF) | RFC 5869 (Informational); DOI 10.17487/RFC5869 | official RFC metadata | well-specified KDF recommendation beyond prototype |
| `rfc6238` | M'Raihi, Machani, Pei & Rydell, TOTP: Time-Based One-Time Password Algorithm | RFC 6238 (Informational); DOI 10.17487/RFC6238 | official RFC metadata; author order corrected | TOTP (time-based) admission-gate reference; extends the HOTP construction |
| `rfc4226` | M'Raihi et al., HOTP: An HMAC-Based One-Time Password Algorithm | RFC 4226; DOI 10.17487/RFC4226 | official RFC metadata | HOTP (counter-based) base construction underlying TOTP |
| `nistsp80057` | Barker, Recommendation for Key Management: Part 1 -- General | NIST SP 800-57 Part 1 Rev. 5; DOI 10.6028/NIST.SP.800-57pt1r5 | official NIST CSRC metadata | key-management guidance |
| `nistsp800218` | Souppaya et al., Secure Software Development Framework (SSDF) Version 1.1 | NIST SP 800-218; DOI 10.6028/NIST.SP.800-218 | official NIST CSRC metadata | secure-development/supply-chain controls |
| `slsa2023` | OpenSSF, Supply-chain Levels for Software Artifacts (SLSA), Version 1.0 | https://slsa.dev/spec/v1.0/ | official specification page | provenance/supply-chain framework |
| `intoto` | in-toto Contributors, in-toto framework documentation | https://in-toto.io/ | official project page | software supply-chain integrity framework |
| `intoto2019` | Torres-Arias et al., in-toto: Providing Farm-to-Table Guarantees for Bits and Bytes | USENIX Security 2019, pp. 1393--1410 | metadata/abstract only (official USENIX metadata/verification record; full text not in local PDF cache) | original peer-reviewed in-toto supply-chain integrity research |
| `rfc4086` | Eastlake, Schiller & Crocker, Randomness Requirements for Security | RFC 4086 (BCP 106); DOI 10.17487/RFC4086 | official RFC metadata | randomness/CSPRNG requirement guidance for seed policy |
| `rfc5116` | McGrew, An Interface and Algorithms for Authenticated Encryption | RFC 5116 (Standards Track); DOI 10.17487/RFC5116 | official RFC metadata | AEAD interface/associated-data terminology; NXS1 is not an AEAD under it |
| `nistsp80090a` | Barker & Kelsey, Recommendation for Random Number Generation Using Deterministic Random Bit Generators | NIST SP 800-90A Rev. 1; DOI 10.6028/NIST.SP.800-90Ar1 | official NIST CSRC metadata | DRBG guidance for seed policy |
| `vmprotect_product` | VMProtect Software, VMProtect product page | product page (accessed 2026-12) | vendor page only | commercial-protector feature-class positioning |
| `themida_product` | Oreans Technologies, Themida product page | product page (accessed 2026-12) | vendor page only | commercial-protector feature-class positioning |
| `sharif2009rotalume` | Sharif, Lanzi, Giffin & Lee, Automatic Reverse Engineering of Malware Emulators (Rotalume) | IEEE S&P 2009, pp. 94-109; DOI 10.1109/SP.2009.27 | DOI/Crossref/publisher metadata | program-analysis resistance: VM-emulated malware reversal |
| `yadegari2015symbolic` | Yadegari & Debray, Symbolic Execution of Obfuscated Code | CCS 2015, pp. 732-744; DOI 10.1145/2810103.2813663 | DOI/Crossref/publisher metadata | program-analysis resistance: symbolic/concolic degradation + bit-level taint |
| `banescu2016obfuscation` | Banescu et al., Code obfuscation against symbolic execution attacks | ACSAC 2016, pp. 189-200; DOI 10.1145/2991079.2991114 | DOI/Crossref/publisher metadata | program-analysis resistance: 5,000-program measurement |
| `eyrolles2016defeating` | Eyrolles, Goubin & Videau, Defeating MBA-based Obfuscation | SPRO@CCS 2016, pp. 27-38; DOI 10.1145/2995306.2995308 | DOI/Crossref/publisher metadata | program-analysis resistance: MBA simplification |
| `ugarte2015sok` | Ugarte-Pedrero et al., SoK: Deep Packer Inspection | IEEE S&P 2015, pp. 659-673; DOI 10.1109/SP.2015.46 | DOI/Crossref/publisher metadata | run-time packer complexity taxonomy / composition analogue |
| `nishizaka2026llmresistant` | Nishizaka et al., Towards LLM-Resistant Software Protection: Agent Failure Patterns in CTF Reverse Engineering | DOI 10.14722/bar.2026.23058 | full-text PDF selectively reviewed (key claims verified verbatim) | closest prior agent-versus-protection work (educational CTF scale) |
| `david2026crackmebench` | CrackMeBench: Binary Reverse Engineering for Agents | arXiv:2605.10597 | abstract verified verbatim (preprint) | educational-scale agent benchmark with executable oracles |
| `doria2026humansvs` | Humans vs. Machines: A Comparison With AI Agents in Software Reverse Engineering | arXiv:2610.14960 | abstract verified verbatim (preprint) | human-vs-agent workflow comparison, capability context |
| `banescu2017predicting` | Predicting the Resilience of Obfuscated Code Against Symbolic Execution Attacks via ML | USENIX Security 2017, pp. 661--678 | full-text PDF selectively reviewed | pre-agent automated-attacker resilience line |
| `ceccato2014family` | A Family of Experiments to Assess Source Code Obfuscation Techniques | DOI 10.1007/s10664-013-9248-x | metadata/abstract only (OpenAlex exact) | human-attacker experimental line |
| `deepseek2026v41flash` | DeepSeek-V4.1-Flash model card | Hugging Face vendor page | vendor page verified (manufacturer source) | lane-model capability-class characterisation |


## What the downloaded papers showed (reading notes)

- **White-box cryptography is a cautionary prior, not a confidentiality
  model.** Michiels et al. and Lepoint et al. show that white-box AES
  constructions designed to hide keys in hostile software can be attacked and
  keys extracted; we use them to explain why our system's confidentiality
  comes from operator-held secrets rather than artifact-embedded key
  schedules.
- **Diversity/VM papers study mechanisms, not secret-bound boundaries.**
  CoDiver, DCVP, and N-variant Systems show knowledge invalidation or
  multi-variant execution; none measures an AI attacker with partial secret
  disclosures and a cryptographic boundary; this is the gap our matrix fills.
- **Deobfuscation tools are strong on local, well-specified layers.** Syntia
  synthesises semantics of obfuscated expressions; Loki hardens handlers
  against automated analyses; Pushan devirtualises with VM-program-counter
  sensitivity; VMHunt and DEBRA evaluate source or binary deobfuscation.
  DEBRA specifically builds a large real-world benchmark (1,917 programs from
  224 function-level targets across 15 real-world programs) for fixed-input
  deobfuscation evaluation; our evaluation instead varies access to source,
  secrets, TOTP, chain and instrumentation, and checks exact payload-key
  recovery and hidden-vector equivalence.
- **LLM-based reverse engineering is advancing quickly.** LLM4Decompile and
  ReSym target decompilation/symbol recovery; JsDeObsBench, Hu et al., Queyrut
  et al., Raubitzek et al., Pordanesh/Tan, Rong et al., and Mohseni et al.
  explore LLM deobfuscation, context, robustness, and obfuscation; Regano/
  Nguyen study human effort/comprehension. Hu, Queyrut, and Raubitzek (2026
  arXiv preprints) report mixed/context-dependent results and link failure to
  structural complexity; structural predictability is distinct from crossing
  a secret-bound key boundary. These motivate an AI-agent benchmark but do not
  answer whether a hardened artifact's secret-bound key boundary survives
  across positions.
- **Human-effort studies are adjacent, not a substitute.** Nguyen et al.
  measure output-prediction time/correctness on obfuscated Python/JavaScript
  with human participants; Regano et al. report a controlled comprehension
  experiment with Master's students on obfuscated programs. Our benchmark
  measures an automated tool-using attacker; its token/tool/wall-clock budget
  is not human time or effort, and we explicitly do not extrapolate to human
  attackers or to other/frontier models.

## Considered but not included in the bibliography

| Candidate | Reason not cited in the paper |
|---|---|
| Chow et al., *White-Box Cryptography and an AES Implementation* (2002) and Billet et al. (2004) | Key-extraction role is covered by the verified Michiels/Lepoint/De Mulder cryptanalysis entries; adding older entries would require a further metadata check and does not change the claim. |
| *SoK: Fired, Not Fed* (Zenodo preprint/2026) | Appeared in a keyword search but is a non-peer-reviewed Zenodo preprint with an unusual scope; not used as load-bearing evidence. |
| *SoK: Acoustic Side Channels*, *SATURN follow-ups*, and many off-topic OpenAlex hits | Irrelevant to the artifact/key-boundary question, or already covered by a cited work; excluded by screening. |
| Tigress tool documentation / repository | Tool artifact rather than a peer-reviewed result; not needed for the claims and not programmatically metadata-verified here. |
| Dmitry/OPUS or miscellaneous survey hits on malware detection | Different outcome (malware detection/taxonomy) not central to the evaluated key-boundary question. |

## Reproducing the reference cache

The cached artifacts used for verification are in the operator-local
reference cache (not shipped with the manuscript):

- `openalex_dois.json` — 24 verified journal/conference DOI records; the
  Collberg/Thomborson IEEE TSE 2002 DOI, 6 RFCs, 3 NIST DOI metadata records,
  and SLSA/in-toto official pages were checked separately from
  standard/project/publisher sites; `openalex_candidates.json`,
  `openalex_extra.json` — discovery searches;
- `arxiv_metadata.json` — 12 verified current arXiv records plus historical Loki arXiv metadata (13 entries total after the `2612.05213v1` cache update and the 2026-12-31 SRE-Bench/WiREBench additions);
- `pdfs/` and `txt/` — 19 selectively reviewed full-text PDFs and extracted text;
- `reading_notes.json` — first-pass abstract/conclusion extracts;
- `download_results.json` — download/HTTP status record (including blocked
  publisher URLs).

At final submission, run a fresh publisher landing-page check for page
numbers and venue names where the generated BibTeX has no page field
(USENIX/arXiv/workshop entries), and apply the target venue's camera-ready
bibliography style.
