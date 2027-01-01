# External Validation Staging (Pending)

This directory is separate from the historical 54-file `paper/artifact/`
bundle and contains **pending templates only**; no independent review,
reproduction, adjudication or v2 AI-attack results are claimed. Do not cite
these pending files as completed evidence.

- `independent_adjudication.pending.json` — schema/status for an independent
  second-reviewer adjudication of endpoint/source/contamination/scorable
  classifications; currently empty/pending.
- `v2_attack_campaign/` — versioned staging area for a future full v2
  AI-attacker campaign (separate from historical NXS1 G2 evidence); currently
  pending manifest only.
- Review/reproduction records live at `docs/EXTERNAL_SECURITY_REVIEW.md` and
  `docs/INDEPENDENT_REPRODUCTION.md`.
- AI-assisted (not human-independent) assurance reports live under
  `docs/evidence/ai_assurance/`: clean-worktree reproduction
  (`independent_reproduction_ai.md` and the free-model HEAD rerun
  `independent_reproduction_free_ai.md`), blinded adjudication
  (`independent_adjudication_ai.{md,json}` and the free-model replication
  `independent_adjudication_free_ai.{md,json}`), cryptographic source review
  (`crypto_review_ai.md` and the free-model fix re-review
  `crypto_fix_review_free_ai.md`), and the NXS1-construction review
  (`nxs1_crypto_review_ai.md` with its verification script
  `nxs1_review_verify.py`), claim-level reference audit
  (`reference_claim_audit_ai.md`), a bounded matched-control pilot
  (`matched_control_pilot.md`) and the completed frozen-protocol matched
  unprotected-control campaign (`matched_control_campaign.md` with lane
  records and analysis under `re-bench/control-arm/`), the historical single-run QEMU VM
  snapshot/restore nonce test (`vm_snapshot_nonce_test.md`), and extended
  snapshot/migration reuse plus vmgenid control evidence
  (`vm_snapshot_nonce_extended.md` and `.json`), and same-host live-network
  migration/fork control evidence (`vm_live_migration_nonce.md` and `.json`).
  Operator-side nx-crypto-v2 memory evidence now also includes context-aware
  overlapping raw/encoded-fragment, transformed-copy and bounded
  provisioning-input-residue scans with positive
  controls at `docs/evidence/crypto_profile_v2/memory_capture_context_scan.json`
  and `memory_capture_production_context_scan.json`, plus the bounded
  signed/licence/local-chain/pin+seal+table spot-check records
  `full_production_spot_check.json` and
  `memory_capture_full_production_context_scan.json`, plus a controlled CPython
  allocator-liveness/residue experiment at
  `docs/evidence/crypto_profile_v2/CPYTHON_ALLOCATOR_RESIDUE.md` and
  `cpython_allocator_residue.json`; these remain first-party/
  AI-assisted local scans, not independent reproduction. Human external
  review/reproduction/adjudication remains pending and is not replaced by these.
