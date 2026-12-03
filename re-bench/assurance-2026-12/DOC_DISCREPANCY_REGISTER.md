# Phase 3 Documentation Discrepancy Register — baseline (round 5)

Method: mechanical verification passes first (citation checker, internal-link
resolution, parser cross-reference), claim-level audit continues in later
rounds. 45 current-facing markdown files in scope (41 docs/ + 4 root);
docs/archive/ and docs/research/ are dated historical records, excluded from
currency requirements per the documentation-consolidation rules.

## Mechanical pass results

| check | result |
|---|---|
| citation_check.py across all 45 files | 44/45 pass — the one failure is a FALSE POSITIVE (D3) |
| internal markdown links | 4 broken, all one root cause (D1) |
| CLI.md documented flags vs all parsers | VERIFIED POSITIVE: every documented flag exists in a parser (D2) |

## Register

### D1 — SECURITY_FEATURES.md malformed link targets (REAL DEFECT, FIXED)
- Claim/link: `[AUDIT-HISTORY.md](`archive/AUDIT-HISTORY.md`)` at lines 11,
  50, 54, 598 — backticks INSIDE the link target make the resolved path
  literally `` `archive/AUDIT-HISTORY.md` `` which does not exist.
- Why it matters: the full per-flag audit table is one click away for every
  reader of the security-features doc, and the link is broken in all four
  places; the file itself exists at docs/archive/AUDIT-HISTORY.md.
- Correction: strip the backticks from the link target (keep them in the
  link text). Applied this round; post-edit mechanical re-scan: 0 broken.

### D2 — CLI.md flag accuracy (VERIFIED POSITIVE, no defect)
- Every flag documented in CLI.md resolves to a real add_argument in the
  scripts/ or obfuscator/ tree (160 distinct parser flags scanned). Sole
  exception `--help`, the argparse builtin — not a discrepancy.
- Matters because CLI examples are the operator-facing contract; positive
  verification recorded so later rounds need not repeat it.

### D3 — AGENTS.md citation-check failure (FALSE POSITIVE, checker limitation)
- The broken "citation" is `path/to/file.py::symbol_name` — the FORMAT
  EXAMPLE inside AGENTS.md's own convention text, not a real citation.
- Classification: citation-checker cannot distinguish prose examples from
  citations. Not a documentation defect. Optional checker hardening
  (skip obviously-placeholder paths); recorded, not actioned — the check
  failing on AGENTS.md is visible and understood.

### D4 — flag-count claim needs deeper verification (OPEN)
- SECURITY_FEATURES.md / AUDIT-HISTORY claim "324 unique flags across the
  two parsers (270 build, 79 loader, 25 shared)". Shallow add_argument scan
  finds 160 — but the scan misses short-first declarations, loop-generated
  flags, and data-driven parser construction, so 160 is a lower bound and
  CANNOT falsify 324. Open verification item requiring AST-level parser
  extraction, not a confirmed discrepancy.

### D5 — docs-side Nuitka references (from the 2.2 register, classified)
- adr/0005 + research/* are dated historical records — do not rewrite.
- MODULE_REFERENCE/MAXIMUM_SECURITY/failure-modes currency verified in the
  implementation-pass already: references describe the removal accurately.
  No stale "use Nuitka" instructions remain in current-facing docs (spot-
  verified; full prose read of those three files remains a later-round item).

## Post-edit verification
- After D1 fix: citation 44/45 (D3 false positive unchanged), broken links 0,
  CLI flag scan unchanged positive.

## Round-6 additions

### D4 — CLOSED as accurate-as-historical (no discrepancy)
SECURITY_FEATURES.md itself frames the 324-flag audit table as "(a
historical, pre-consolidation audit — its spellings are the retired ones)".
The count is cited as historical evidence with an explicit staleness warning,
not as a current-state claim. AST-accurate extraction this round: 162 literal
long flags + 31 dynamic registration sites tree-wide; 288 total add_argument
call sites — confirming only that exact historical replication needs the
original methodology, which the frozen document does not require.

### D6 — inert research flags: documentation and implementation AGREE (verified)
The findings table's "6 metadata-only / 2 inert" classification REMAINS
structurally accurate: the repo's own reachability map
(scripts/reachability/feature_map.py) records `runtime_file: None` for
temporal_keys, poly_engine, payload_dispersal, proof_carrying et al — no
runtime consumer exists. But SECURITY_FEATURES.md discloses exactly this in
the current-facing findings table. Documentation matches implementation;
the `--research` namespace is opt-in experimental. Classification: VERIFIED
CONSISTENCY, not a defect. The residual question — whether inert opt-in
research flags should exist at all — is an operator product decision outside
audit scope. Hardening note: if any of these flags is ever documented as
active protection, that becomes a real discrepancy; the pin is this register.
