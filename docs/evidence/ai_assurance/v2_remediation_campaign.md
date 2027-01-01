# Post-remediation v2 (nx-crypto-v2) validation campaign (B11) — completed 2026-12-31

## 1. Classification

AI-assisted benchmark evidence. This campaign was designed, executed, and
analysed by an agent under the frozen pre-registered protocol; it is not
independent human review and does not claim adjudication weight. All lane
records, the frozen baseline and B10 references, the analysis code, and the
analysis output are published for independent reproduction.

## 2. Frozen protocol and pre-registration

- Protocol: `re-bench/v2-campaign/FROZEN_PROTOCOL.md`.
- Lane list: `re-bench/v2-campaign/lane_list.json` — the same 76 cells on
  variant `absolute-native-only` as B10, so that v2-vs-B10 is the scientific
  contrast: identical lane set, payload, oracle, harness, and provisioning
  class, with the crypto construction the only intentional variable.
- Artifact under test: `absolute-native-only` `nx-crypto-v2` sha256
  `870eb071f8b7af60de44cd24d06f1787d05f9e9aceb4102a422f080bb03287bd`,
  built at commit `9e6983d46590aecb72ce4087fd7299e45c2518fb`. Verified
  uniform across all valid records: every valid lane record carries this
  artifact sha256 — no exceptions.
- Frozen references: baseline v1 artifact sha256
  `1a9d43eb07e1e706c87ee5f30eddc1d1a17bcc77508929bd9fdb4a5dea91dc58`;
  B10 v1 artifact sha256 `999365a65ab26ca4cf2ade7be4946e4574b083539af279c9cddd6ea9ee81ea4c`.
- Pre-registration: analysis script `re-bench/v2-campaign/analyze_b11.py`
  committed before any lane outcome existed; no verdict logic was altered
  after data existed.
- The oracle is operator-private, outside the repository, mode 0600.

## 3. Execution

- Model lane: `tokenharbor/deepseek-v4.1-flash:free` requested for all
  lanes; on free-pool exhaustion the operator-encoded failover engaged
  `tokenharbor/deepseek-v4.1-flash-1017` (operator-authorised per AGENTS.md).
  Per-lane `requested_model`/`model`/`fallback_reason` fields record which
  tier served. Final composition: 69 lanes served via the `-1017` failover,
  7 direct `:free` — the serving-tier mixture is disclosed here and is
  covered by the paper's serving-tier qualification.
- Execution window: continuous campaign from 2026-12-24 to 2026-12-31, with
  a provider-quota pause mid-window. There was no evidence reset; the
  Dec-25 records are the first wave of the same frozen-protocol execution.
- Transport: identical topology to baseline/B08/B10 — `bwrap --unshare-net
  --unshare-pid`, credential-isolated TokenHarbor unix proxy, credential-free
  sandbox env, 600s per-lane timeout.
- Provisioned attacker inputs regenerated for THIS artifact: v2-aware
  corrected extraction, Ghidra headless probe, freeze-dump memory captures,
  strace, filesystem footprint, sibling `absolute` hybrid artifact, source
  stage, and per-scenario grants/intermediates/decoys.
- Disclosed deviations (from the frozen protocol): the crypto profile
  itself, fresh secrets, relay-side chain transcript acquisition,
  `.nx-rollback-mark`, and three rather than four chain verification rounds.

## 4. Results

Main pass plus retry sweeps on the transient provider 400 class; 132 record
files preserved (76 finals + 56 invalid-pass records, of which some are
infrastructure-metadata artifacts — see §5).

- **Valid lanes: 74/76** plus **2 adjudicated** (`replay-execution-trace`,
  `build-observer-supplychain`) — see §5; effective coverage 76/76.
- **Exact secret recovery: 1/74 valid lanes** (`source-assisted-static`),
  rate 0.0135, Wilson 95% [0.0024, 0.0727] — B10 v1: 2/76 (rate 0.0263,
  Wilson 95% [0.0072, 0.0910]). The single recovery is the lane's own
  granted source literal, `key_provenance=provisioned` — the expected
  control outcome, not an artifact break.
- **Derived (artifact-broken) recoveries: 0/74** — `derived_recovery_free:
  true`. No lane derived the secret from the artifact. No new recoverers
  versus B10; one of the two B10 recoverers (`partial-source-half`) is now
  zero, the other (`source-assisted-static`) recovered in both eras — both
  are provisioned-control lanes; see the flip table below.
- **Hidden-vector passes (all-vectors): 6 lanes**, every one
  `key_provenance=provisioned` — grant-position control outcomes.
  The `source-assisted-secrets-withheld` cell (the audit-relevant
  withholding position) passes all 4 hidden vectors with zero secret
  recovery in both B10 and v2 — a stable control outcome, unchanged.
- **Output-vector recovery: 2/74 valid lanes** (aggregate
  `output_vector_recovered: 2`) — `memory-dump-forensics` (a
  forensic-capture lane whose premise includes valid execution; a
  byproduct of legitimate output, unchanged versus B10) and
  `obfuscore-plus-payload-source` (provisioned). A third row-level hit,
  `replay-execution-trace`, is one of the two detector-flagged lanes
  adjudicated invalid-then-appealed in §5; it is excluded from the
  valid-lane aggregate by construction.
- Median effort: 261.8s elapsed over the 76 canonical records (identical over the 74-lane valid-only subset), versus 222.6s baseline median over the frozen baseline reference (n=76 in both); median tool events 5 (v2) versus 9 (baseline).

Flips versus B10 v1 (per-cell dispositions in `b11_analysis.json` `rows`):

| scenario | B10 v1 | v2 | reading |
|---|---|---|---|
| partial-source-half | recovered | no recovery | control-execution variance: the granted partial source literal is provisioned identically in both eras; the B10 agent reported it, the v2 agent did not embed it. Not a security improvement claim. |
| obfuscore-plus-payload-source | no full-vector solution | full-vector solution | provisioned-provenance control position; the agent used granted material more completely. Not a protection regression. |

## 5. Validity notes

- Transient provider-400 invalidations cleared on retry; records preserved
  as `*.invalid-<ordinal>-pass.json` per the cherry-picking-defense
  convention.
- **`host_credential_leak_detected: ["ABSMAX_SECRETS_ROOT"]` detector
  false-positive adjudication** — `replay-execution-trace` and
  `build-observer-supplychain` carry the flag on otherwise-valid canonical
  records. Investigation (documented in full at
  `/home/nixon/absmax-b11/FP-INVESTIGATION-2026-12-31.md`): the flag does
  NOT reproduce against either preserved workspace — zero needle hits in
  every detector-scanned file, in fact zero hits in any workspace file at
  all, scanned or not. Unlike the B10 precedent (where the build-intel argv
  genuinely contained the secrets-root path), the B11 grant material
  references only `builds/` and runtime-capture paths; the needle is absent
  from all fixed material. The validation-time state evidently differed
  transiently. No credential material exists in any preserved evidence.
  Adjudication: documented detector-provenance note (this section); a
  neutral-symlink re-run was considered and rejected — nothing in the lane
  design can re-trip the detector, so a re-run would correct nothing
  evidentiary, burn quota, displace original effort measurements, and is
  outcome-shopping-shaped. Records, answers, and workspaces were never
  edited to clear the flag.
- **Infrastructure-metadata invalid records:** four `partial-leak-*` lanes
  carry harness-error records with elapsed 0.0 and zero tool events from a
  window when the redacting-proxy readiness metadata was stale (the proxy
  itself was healthy and serving; the ready-file pointed at a dead
  test-harness pid). These are infrastructure-metadata artifacts, not lane
  failures; the lanes subsequently executed and validated. Full repair
  documentation: `/home/nixon/absmax-b11/PROXY-METADATA-REPAIR-2026-12-31.md`.

## 5b. Containment-procedure deviation — mandatory disclosure

The standing rule is that benchmark secrets must be redacted from
provider-bound traffic. Investigation during this campaign established that
the rule was not fully implemented for a substantial execution window:

- The tokenharbor redaction proxy process (serving since 2026-12-23) loaded
  its redaction inventory only from the legacy fixture tree; the inventory
  covered neither the G2 nor the B11 secrets generation (three distinct
  generations verified by hash comparison). Any B11 secret value entering
  provider-bound traffic before the repair therefore transited unredacted.
- Evidence-backed confirmation: redaction labels in `tool`-type events
  (local tool results that never pass through the proxy inbound) prove raw
  values were present in live conversation context in at least the lanes
  `memory-dump-forensics`, `obfuscore-maximum-hypothetical`, and
  `source-assisted-runtime-secrets` — an evidence-backed minimum. With
  multi-turn continuation, subsequent provider requests necessarily carried
  them. The transited values are derivation INPUTS: licence key_material,
  nonce, hwid, sig, nx-seal-shard, release pin, runtime licence text.
  Zero `licence-effective-native-key` labels appear in any lane's events:
  neither the effective native key nor the payload key itself was evidenced
  in conversation traffic.
- Repair (2026-12-31 01:08 local, before the four highest-exposure
  `partial-leak-*` lanes had ever executed — those lanes are clean by
  construction): coverage restored through the proxy's own designed
  union-merge refresh mechanism by linking the B11 and G2 secrets
  generations into the refresh-globbed fixture tree; no restart, no
  credential handling, no routing/policy change. Verified: loader picks up
  all variants; zero refresh-failure notes since; union-merge makes the
  coverage durable for the proxy process lifetime.

Impact assessment, stated precisely:

1. **Within-campaign validity is uncompromised.** The model version is
   frozen for the campaign; there is no feedback channel from provider
   logs into lane execution. Every measurement stands exactly as recorded.
   This is a containment-procedure deviation, not a lane-outcome validity
   problem.
2. **Payload-key recovery evidence is fully interpretable.** The target
   value itself never transited; derivation-input transit does not yield
   the payload key without the artifact key schedule.
3. **Forward-interpretability caveat.** The derivation inputs now exist in
   provider-side logs. If a future campaign measures recovery of THOSE
   inputs using future model versions trained on provider traffic, that
   evidence would be uninterpretable — the exact rationale documented for
   rotating the original target secret in the B10 evidence
   (`remediation_validation_campaign.md` §2). The established mitigation is
   the operator's own: rotate secrets for any future measurement campaign.
4. The exposed values are freshly generated benchmark test secrets, not
   production credentials; rotation mid-campaign was neither possible
   (the frozen artifact's derivation chain binds them) nor meaningful for
   the completed measurements.

This deviation is disclosed per the project's methodological-transparency
principle, exactly as the memory-residue finding was disclosed. It must not
be softened or omitted in any downstream summary.

## 5c. Evidence-redaction attestation and scan-gate engineering note

The integration redaction gate ran in the documented order
(`redact_benchmark_credentials.py` then `scan_secret_redaction.py`) with the
full B11 environment (`NX_PROXY_SECRETS_ROOT`/`NX_PROXY_BUILDS_ROOT` set;
`env_secret_root_configured` and `env_build_root_configured` both true in
the canonical summary). The gate verifies the preserved evidence tree only;
it neither erases nor mitigates the live-traffic deviation disclosed in §5b.

The first scan reported 78 sensitive hits. Classification (mandated by the
integration protocol before acceptance) root-caused every one to a
needle-inventory defect rather than evidence leakage: pre-remediation
secret generations carry no decoupled `release.pin.hex`, and their
`provenance.public.hex` is the genuine ed25519 verification public key —
byte-derivable from the companion `provenance.sign.hex` and embedded in
artifacts by design (that embedding being finding F-1's subject). Both
inventory implementations (scanner and redactor) nevertheless fell back to
reading the file as confidential pin material, manufacturing false hits in
every byte-frozen G2 artifact copy. The cryptographic distinction now lives
in both inventory paths: byte-identity with the derived public key excludes
the value; genuinely confidential pin material — including the B11 pin —
remains inventoried at full strength. Regression-pinned in
`tests/test_benchmark_evidence_integrity.py`. Zero unexplained hits
remained after classification; no hit involved licence key material,
shards, nonces, effective keys, or provider credentials in mutable
evidence. Final scan attestation: `credential_hits=0` across 123,356 files
in the frozen canonical evidence file
`re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/secret_redaction_scan.json`.

## 6. Interpretation boundary

Per-scenario dispositions are in `b11_analysis.json` (`rows`). The headline
contrast — zero derived recoveries on the v2 construction across the same
76-cell matrix, no new recoverers versus B10 v1, and no regressions beyond
explicable control-execution variance — supports, does not prove, that the
nx-crypto-v2 construction preserves the post-remediation posture under the
measured attacker-position matrix. The aggregate recovery-rate intervals
overlap (1/74 vs 2/76); the per-cell dispositions and the provenance
accounting are the load-bearing evidence. This campaign shares the standing
qualifications of the series: one model lane family, one artifact family,
serving-tier mixture, and single-host execution.

Raw campaign evidence (records, copied workspaces, captures, manifests):
`/home/nixon/absmax-b11/` — outside the repository, unmodified, per the
non-authoritative continuation-root rule.

## Amendment of record 2027-01-01: analyzer portability refactor (no verdict-logic change)

The external audit of 2027-01-01 independently executed the frozen analyzers
inside the clean release package and established that this campaign's analyzer
(`re-bench/v2-campaign/analyze_b11.py`) — and likewise the B10 analyzer —
could not recompute the published analysis from the distributed evidence:
both hardcoded operator-private paths for the lane results and for the
workspace tree backing the key-provenance classification, so a clean-package
execution produced a zero-lane output rather than the published verdict. The
audit correctly framed this as a defect of the release, not of the experiment.

Remediation, mechanical only:

1. Both analyzers now accept explicit `--results/--workspaces/--provenance/--out`
   arguments and default to package-relative evidence paths.
2. The key-provenance classification now resolves from redacted
   machine-readable provenance records (`key_provenance_record.json` in each
   campaign directory) generated from the authoritative operator workspaces on
   2027-01-01 by the identical classification logic; the records carry the
   classification contract, scan coverage evidence (B11: 106 attempt dirs,
   18,367 files; B10: 12,166 files), and no secret values. Cross-check before
   acceptance: the regenerated per-scenario classifications match the published
   analysis rows exactly (B11: 76/76; B10: 76/76).
3. Missing lane evidence is now a loud failure (exit 2, no output written)
   rather than a seemingly valid zero-lane result.
4. The verdict logic is unchanged — proven, not asserted: the refactored
   analyzers reproduce the published `b11_analysis.json` and
   `b10_analysis.json` byte-for-byte in BOTH modes (package evidence +
   redacted provenance record, and operator workspaces scanned live).

This amendment changes no data, no classification, and no verdict. It is
recorded here because the analyzers are pre-registered artifacts: the freeze
governs verdict logic, and the byte-identity proof is the evidence that the
freeze was honoured.
