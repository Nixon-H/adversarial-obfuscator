# docs/pcse — position-conditioned security evaluation programme documents

This directory contains the forward research-programme artifacts that grew
out of the external audit of Campaign G2 (2027-01-01). **Reading this first
saves a reviewer time**: every document here is a design or validation
document, not evidence, and each states its own status honestly in its
header. Nothing in this directory is a result; the results are in
`paper/artifact/` and `docs/evidence/ai_assurance/`.

## Reading order

1. **`PCSE_FORMAL_FRAMEWORK.md`** — the core document. The mathematically
   precise evaluation framework: adversary configuration space, outcome
   lattice, validated-vs-reported outcome separation, causal estimands and
   their identification requirements, falsification conditions, and (§7) an
   honest instantiation map of what Campaign G2 does and does not establish
   against this framework. Start here.
2. **`SBTC_VALIDATION_ANALYSIS.md`** — short, and deliberately second: the
   framework's validation discipline applied to a concrete proposed metric
   (the audit's own SBTC proposal) with a negative verdict grounded in the
   real lane data. Demonstrates that the programme discards what does not
   survive contact with evidence.
3. **`ASRE_CHAIN_SCHEMA.md`** — the machine-readable schema for
   defect-remediation-rebenchmark chains.
4. **`asre_f1_chain.json`** — the real F-1/F-1b four-generation chain
   encoded in that schema, with evidence paths that resolve inside this
   package.
5. **`validate_asre_chain.py`** — run it:

   ```bash
   python3 docs/pcse/validate_asre_chain.py docs/pcse/asre_f1_chain.json .
   ```

   Expected output: `RESULT: PASS (0 failures, 5 disclosed gaps)` — the
   gaps are real historical incompletenesses of superseded intermediate
   remediations, disclosed in the chain itself rather than hidden.
6. **`G3_CORPUS_SPECIFICATION.md`** — what a multi-target benchmark corpus
   must look like, with the independence requirements stated as hard
   constraints, including what cannot be built first-party.

## Status honesty (read before citing anything here)

- These documents are first-party working documents authored within the
  same research lineage as Campaign G2 itself. They have not been
  externally reviewed.
- The framework is a **proposed** methodology. Its validation programme is
  enumerated in `PCSE_FORMAL_FRAMEWORK.md` §10 and none of it is complete.
- Nothing here inflates the claims of the Campaign G2 manuscript; the
  manuscript's positioning paragraph (Discussion section) frames this
  direction explicitly as a proposed research direction, and that framing
  is deliberate.

## Related documents outside this directory

- `docs/RESEARCH_PROGRAMME_POSITION_CONDITIONED_EVALUATION.md` — the
  programme-level record, including the audit context that motivated this
  work.
- `paper/artifact/` — the actual Campaign G2 evidence bundle.
- `docs/evidence/ai_assurance/` — the campaign evidence reports of record.
