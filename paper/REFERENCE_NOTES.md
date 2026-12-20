# Reference Verification and Reading Notes

**Date:** 2026-12-20
**Scope:** all references used in `paper/main.tex`.

## Verification method

- **DOI journal/conference articles (24 entries):** metadata retrieved
  programmatically from the OpenAlex works API (`openalex_dois.json` in the
  working reference cache) after resolving each DOI; BibTeX generated from the
  returned title, authors, year, venue, DOI, and pages. Cross-checks included
  matching DOI/title/year and checking author lists against downloaded PDF
  first pages where available.
- **arXiv preprints (9 entries):** metadata retrieved from the arXiv API
  (`export.arxiv.org/api/query`) for each arXiv identifier; BibTeX generated
  from the returned title, authors, date, arXiv ID, and abstract page.
- **USENIX papers (3 entries):** metadata read from the downloaded official
  USENIX PDF first pages and official conference pages
  (`sec17-blazytko.pdf`, 26th USENIX Security Symposium, pages 643--659;
  `sec06-cox.pdf`, 15th USENIX Security Symposium, pages 105--120;
  `sec22-schloegel.pdf`, 31st USENIX Security Symposium, pages 3055--3073).
- **Full-text downloads:** 17 open-access PDFs were downloaded to the
  operator-local reference cache (`paper-refs/pdfs/`), converted with
  `pdftotext`, and read (abstract, introduction/approach, and conclusion; key
  claims extracted to `reading_notes.json`). Paywalled/403 sources were
  retained only with verified metadata/abstracts and are cited for general
  positioning, not for precise unverified technical claims.

**Coverage check:** `paper/main.tex` cites all 36 entries in
`paper/references.bib`; `main.bbl` contains 36 bibliography items; no uncited
entries and no missing citation keys.

## Live link and metadata audit (2026-12-20)

- **All 36 entries rechecked live:** 24 DOI records via the DOI handle API
  (all resolve; `doi.org` returns HTTP 302 to the publisher) and OpenAlex
  works API (all HTTP 200; title similarity 1.0; author/year/page metadata
  matched, allowing hyphen/en-dash formatting differences); 9 arXiv records
  via the arXiv API and `arxiv.org/abs` (all HTTP 200; title similarity 1.0;
  first author/date consistent); 3 USENIX entries via official conference
  pages (HTTP 200) and downloaded PDFs.
- **Compiled PDF links:** 13 pages; 36 `\bibitem` entries; all 36 BibTeX URLs
  appear as external PDF link annotations (36 unique URIs, 57 annotations due
  wrapped URLs) with no missing or unexpected URI; 87 internal links; no
  unresolved citation/reference markers or `??`.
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
  verified article number and page count (`Article 9, 18 pages`).

## References used (all 36)

| Key | Work | Identifier | Full text read? | Role in paper |
|---|---|---|---|---|
| `barak2012` | Barak et al., On the (im)possibility of obfuscating programs | DOI 10.1145/2160158.2160159 | metadata (PDF 403) | impossibility bound / scoped claims |
| `schrittwieser2016` | Protecting software through obfuscation: can it keep pace? | DOI 10.1145/2886012 | metadata (PDF 403) | survey / arms race |
| `larsen2014sok` | SoK: Automated Software Diversity | DOI 10.1109/SP.2014.25 | metadata | diversity framing / cost proxies |
| `hosseinzadeh2018` | Diversification and obfuscation techniques: systematic review | DOI 10.1016/j.infsof.2018.07.007 | metadata (PDF 403) | diversity/obfuscation survey |
| `xu2020layered` | Layered obfuscation: taxonomy for layered security | DOI 10.1186/s42400-020-00049-3 | **yes** | taxonomy / layered mechanisms |
| `anckaert2007` | Program obfuscation: a quantitative approach | DOI 10.1145/1314257.1314263 | metadata | quantitative evaluation motivation |
| `wang2019codiver` | CoDiver: invalidating analysis knowledge via partition diversity | DOI 10.1109/ACCESS.2019.2954165 | **yes** | virtualization/diversity prior |
| `xue2018dcvp` | DCVP: exploiting code diversity to enhance code virtualization protection | DOI 10.1109/PADSW.2018.8644535 | **yes** | diversification prior |
| `cheng2019dynopvm` | DynOpVm: VM-based obfuscation with dynamic opcode mapping | DOI 10.1007/978-3-030-21568-2_8 | metadata | VM mapping prior |
| `cox2006nvariant` | N-variant systems: a secretless framework for security through diversity | USENIX Security 2006 | **yes** | diversity-execution contrast |
| `michiels2009generic` | Cryptanalysis of a generic class of white-box implementations | DOI 10.1007/978-3-642-04159-4_27 | **yes** | hostile-host key extraction prior |
| `lepoint2014twoattacks` | Two attacks on a white-box AES implementation | DOI 10.1007/978-3-662-43414-7_14 | **yes** | white-box brokenness prior |
| `demulder2010perturbated` | Cryptanalysis of a perturbated white-box AES implementation | DOI 10.1007/978-3-642-17401-8_21 | metadata | white-box cryptanalysis family |
| `pucher2022ofci` | Detecting obfuscated function clones in binaries using ML (OFCI) | DOI 10.14722/bar.2022.23005 | metadata | function-identification benchmark prior |
| `feng2025debra` | DEBRA: real-world benchmark for evaluating deobfuscation methods | DOI 10.1145/3733822.3764674 | metadata | real-world deobfuscation benchmark (SURE '25); prior benchmark, not a secret-position/remediation campaign |
| `chen2025jsdeobsbench` | JsDeObsBench: measuring/benchmarking LLMs for JavaScript deobfuscation | DOI 10.1145/3719027.3744871 | **yes** | LLM deobfuscation benchmark prior |
| `tan2024llm4decompile` | LLM4Decompile: decompiling binary code with LLMs | DOI 10.18653/v1/2024.emnlp-main.203 | **yes** | LLM decompilation capability |
| `xie2024resym` | ReSym: harnessing LLMs to recover variable/data-structure symbols | DOI 10.1145/3658644.3670340 | metadata (PDF 403) | LLM symbol recovery prior |
| `choi2026llm4dobf` | Toward efficient deobfuscation via large language models | DOI 10.1109/ACCESS.2026.3660477 | metadata (publisher 0 bytes) | efficient LLM deobfuscation prior |
| `regano2026empirical` | Empirical assessment of code comprehension effort for obfuscated programs | DOI 10.1016/j.cose.2026.104881 | metadata (PDF 403) | human effort assessment prior |
| `nguyen2026effect` | The effect of code obfuscation on human program comprehension | arXiv 2603.07668 | **yes** | human comprehension study prior |
| `ren2023issta` | Effects of obfuscation on static ML-based malicious JS detectors | DOI 10.1145/3597926.3598146 | metadata (PDF 403) | obfuscation/detector measurement prior |
| `mohseni2025llmsobf` | Can LLMs obfuscate code? Systematic analysis into assembly obfuscation | DOI 10.1609/aaai.v39i23.34672 | metadata (publisher HTML) | LLM obfuscation/dual use |
| `jelodar2026llmsecurity` | LLM for software security: code/malware analysis and reverse engineering | DOI 10.1016/j.jisa.2026.104390 | metadata | survey positioning |
| `xu2018vmhunt` | VMHunt: verifiable partially-virtualized binary simplification | DOI 10.1145/3243734.3243827 | metadata (PDF 403) | devirtualization tool prior |
| `garba2019saturn` | SATURN: software deobfuscation framework based on LLVM | DOI 10.1145/3338503.3357721 | metadata | LLVM deobfuscation prior |
| `blazytko2017syntia` | Syntia: synthesizing the semantics of obfuscated code | USENIX Security 2017 | **yes** | program synthesis deobfuscation prior |
| `schloegel2022loki` | Loki: hardening code obfuscation against automated attacks | USENIX Security 2022, pp. 3055--3073 | **yes** | hardened obfuscation prior |
| `sudhir2026pushan` | Pushan: trace-free deobfuscation of virtualization-obfuscated binaries | arXiv 2603.18355 | **yes** | trace-free deobfuscation prior |
| `hu2026canllms` | Can LLMs deobfuscate binary code? Systematic pseudocode analysis | arXiv 2604.08083 | **yes** | LLM binary deobfuscation evaluation |
| `queyrut2026morecontext` | More context, mixed results: LLMs for identifier recovery/deobfuscation | arXiv 2611.19043 | **yes** | context/retrieval deobfuscation prior |
| `raubitzek2026predicting` | Predicting LLM deobfuscation failure from structural code complexity | arXiv 2612.19865 | **yes** | failure prediction/complexity prior |
| `pordanesh2024gpt4re` | Exploring GPT-4 efficacy in binary reverse engineering | arXiv 2406.06637 | **yes** | LLM binary RE prior |
| `rong2024disassembling` | Disassembling obfuscated executables with LLM | arXiv 2407.08924 | **yes** | obfuscated disassembly/LLM prior |
| `li2025systematic` | Systematic study of code obfuscation against LLM-based vulnerability detection | arXiv 2512.16538 | metadata | obfuscation/LLM robustness |
| `jin2026robustness` | Robustness and trade-offs for code LLMs on protected code | arXiv 2609.04220 | metadata | LLM/protected-code robustness |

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
  sensitivity; VMHunt/Hybrid/DEBRA evaluate source or binary deobfuscation.
  Our evaluation instead varies access to source, secrets, TOTP, chain and
  instrumentation, and checks secret recovery and hidden-vector equivalence.
- **LLM-based reverse engineering is advancing quickly.** LLM4Decompile and
  ReSym target decompilation/symbol recovery; JsDeObsBench, Hu et al., Queyrut
  et al., Raubitzek et al., Pordanesh/Tan, Rong et al., and Mohseni et al.
  explore LLM deobfuscation, context, robustness, and obfuscation; Regano/
  Nguyen study human effort/comprehension. These motivate an AI-agent
  benchmark but do not answer whether a hardened artifact's secret-bound key
  boundary survives across positions.
- **Human-effort studies are adjacent, not a substitute.** Nguyen et al.
  measure output-prediction time/correctness on obfuscated Python/JavaScript
  with human participants; Regano et al. assess comprehension effort for
  attacks. Our benchmark measures an automated tool-using attacker and
  explicitly does not extrapolate to human effort or to frontier models.

## Considered but not included in the bibliography

| Candidate | Reason not cited in the paper |
|---|---|
| Collberg, Thomborson & Low, *A Taxonomy of Obfuscating Transformations* (Auckland TR 148, 1997) | Foundational taxonomy, but no programmatic publisher/DOI metadata was retrievable through the APIs used here; the repository's verified literature matrix records it, and current taxonomy coverage is cited through Xu et al. and Schrittwieser et al. |
| Chow et al., *White-Box Cryptography and an AES Implementation* (2002) and Billet et al. (2004) | Key-extraction role is covered by the verified Michiels/Lepoint/De Mulder cryptanalysis entries; adding older entries would require a further metadata check and does not change the claim. |
| *SoK: Fired, Not Fed* (Zenodo preprint/2026) | Appeared in a keyword search but is a non-peer-reviewed Zenodo preprint with an unusual scope; not used as load-bearing evidence. |
| *SoK: Acoustic Side Channels*, *SATURN follow-ups*, and many off-topic OpenAlex hits | Irrelevant to the artifact/key-boundary question, or already covered by a cited work; excluded by screening. |
| Tigress tool documentation / repository | Tool artifact rather than a peer-reviewed result; not needed for the claims and not programmatically metadata-verified here. |
| Dmitry/OPUS or miscellaneous survey hits on malware detection | Different outcome (malware detection/taxonomy) not central to the evaluated key-boundary question. |

## Reproducing the reference cache

The cached artifacts used for verification are in the operator-local
reference cache (not shipped with the manuscript):

- `openalex_dois.json` — 24 verified DOI records; `openalex_candidates.json`,
  `openalex_extra.json` — discovery searches;
- `arxiv_metadata.json` — 9 verified arXiv records plus historical Loki arXiv metadata;
- `pdfs/` and `txt/` — 17 downloaded full texts and extracted text;
- `reading_notes.json` — first-pass abstract/conclusion extracts;
- `download_results.json` — download/HTTP status record (including blocked
  publisher URLs).

At final submission, run a fresh publisher landing-page check for page
numbers and venue names where the generated BibTeX has no page field
(USENIX/arXiv/workshop entries), and apply the target venue's camera-ready
bibliography style.
