# Obsolete-Remnant Classification Register — Nuitka (Phase 2.2)

Verification pass over current tree (SHA 6132bdc6). The operator removal of
2026-11-17/2026-12-03 was already thorough; this register independently
verifies and classifies every surviving occurrence rather than re-doing removal.

## Implementation files — all occurrences classified NON-DEFECTS

| location | classification | basis |
|---|---|---|
| pipeline.py:8000-8009 | historical-record comment | explains removal + the is_public TypeError lesson; load-bearing institutional knowledge |
| pipeline.py:8621-8624 | historical-record comment | documents --exclude-android removal rationale |
| pipeline.py:8749-8752 | ACTIVE compatibility behaviour | legacy `cf,nk` recipe degrades to cf — deliberate graceful handling, not dead code |
| transforms.py:2699-2708 | documented dead-code-retained | comment itself states no in-tree callers, kept for external operator scripts; verified: zero callers in tree |
| utils.py:339-343 | historical-record comment | explains why NUITKA probe removed from SYSTEM CHECK |
| utils.py:1115-1118, 1217-1220, 2450-2453 | port-attribution comments | rate-limit resilience ported FROM the removed farm — live code, accurate attribution |

No active dependency, no CLI flag, no build path, no dead import. Confirmed:
zero callers of get_pip_install_cmd in-tree (matches its own documentation).

## Tests — test fixtures / regression pins (correct)

test_cli_flag_wiring, test_archive_confinement, test_build_farm_network,
test_runtime_loader_guards reference Nuitka as negative pins or fixture
history — appropriate, not defects.

## Documentation — see Phase 3 register

docs/ occurrences (MODULE_REFERENCE, MAXIMUM_SECURITY, failure-modes,
adr/0005, research/) feed the Phase 3 documentation reconciliation — the
research/ and adr/ files are dated historical records (do not rewrite);
the currency of MODULE_REFERENCE/MAXIMUM_SECURITY/failure-modes statements
is a Phase 3 verification item, not assumed here.

## Verdict

Nuitka removal is correctly executed in implementation. Zero active remnants,
zero incorrect-in-code references. Acceptance criterion 3 for the Nuitka
instance: VERIFIED CLASSIFIED.
