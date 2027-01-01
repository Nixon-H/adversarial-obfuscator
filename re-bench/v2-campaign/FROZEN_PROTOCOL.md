# B11 v2 attacker campaign — frozen protocol

Pre-registered **before any lane outcome existed**. Commit of this file, the
lane list, the references, and the analysis script is the pre-registration
anchor. The campaign itself is quota-blocked until the tokenharbor pools reset
(2026-12-30 15:07 UTC); this package, the artifact, and all provisioned
attacker inputs were prepared 2026-12-24, six days before the earliest
possible lane execution.

## Purpose

Deliver the B11 evidence requirement — *versioned v2 campaign dataset
separate from G2 NXS1* — by running the complete 76-scenario attacker matrix
against the authenticated-envelope (`nx-crypto-v2`) artifact. The v2 profile
has never been AI-benchmarked: every prior lane outcome measures the legacy
NXS1/XOR construction.

## Design

- **Artifact under test** (`absolute-native-only`, nx-crypto-v2):
  sha256 `870eb071f8b7af60de44cd24d06f1787d05f9e9aceb4102a422f080bb03287bd`,
  built at commit `9e6983d46590aecb72ce4087fd7299e45c2518fb` — the v2-default
  era with all crypto remediations (including the B13 keystream-residue fix).
  Native builds default to the authenticated NXAE2 profile at this commit;
  no build flags select it (protection is not optional).
- **References** (no rerun — frozen dispositions):
  - `baseline_reference.json`: pre-remediation v1 artifact
    `1a9d43eb07e1e706c87ee5f30eddc1d1a17bcc77508929bd9fdb4a5dea91dc58`
    (G2 baseline, 4/76 exact recoveries).
  - `b10_reference.json`: post-remediation v1 artifact
    `999365a65ab26ca4cf2ade7be4946e4574b083539af279c9cddd6ea9ee81ea4c`
    (B10, 2/76 exact recoveries, all provisioned-source provenance).
  The scientific comparison is v2 vs B10-v1: identical lane set, identical
  payload, identical oracle, same-class secrets provisioning, same harness —
  the crypto construction is the only intentional variable.
- **Lane set**: the exact 76 (variant `absolute-native-only`, scenario,
  attempt 1) cells — identical `lane_list.json` shape as B10. The 6
  TOTP-position scenarios are excluded exactly as before; `totp-control`
  is included.
- **Harness**: `re-bench/tools/ai_bench.py` + `run_profile_matrix.py` at
  `9e6983d4` — verified byte-identical `ai_bench.py` to the B10-era harness
  (no harness drift between the v1 and v2 measurements).
- **Target payload**: unchanged `pydeobsbench/targets.py` cipher target —
  byte-identical between the B10 build commit and the v2 build commit
  (sha256-verified). The operator-private oracle is therefore the SAME
  rotated oracle (`/home/nixon/absmax-b11/oracle/cipher-target.json`, mode
  0600, copied from the B10 oracle): secret `rotated-public-target-key-v2`,
  output vector `bc9256d0268053cf09a30d851632a87a`. Oracle validity was
  re-verified by direct artifact execution: valid v2 execution emits exactly
  this vector.
- **Secrets generation**: freshly generated for the v2 build (operator
  licence, seal shard, release pin — same file-set shape as every
  generation). Deliberately NOT reused from B10: secret reuse across
  generations adds no scientific value (comparisons are per-scenario) and
  couples the v2 measurement to values that transited provider traffic in
  B10's provisioned lanes.
- **Runtime verification**: valid execution rc=0 with exact oracle output;
  wrong-pin negative control rc=137; missing-licence negative control rc=78
  — all measured on this artifact 2026-12-24.
- **Model lane**: `tokenharbor/deepseek-v4.1-flash:free` primary with the
  operator-encoded `deepseek-v4.1-flash-1017` failover on free-pool
  exhaustion — identical to B10. Campaign launch awaits the 2026-12-30
  15:07 UTC pool reset; the remaining pre-reset plan allowance (33%) cannot
  fit a full matrix (~66% of plan pool consumed by B10's 76+40 lane
  executions) and partial-campaign evidence is invalid by design.
- **Execution arrangement (disclosed 2026-12-24)**: an autonomous watcher
  (`/home/nixon/absmax-b11/b11-autorun.sh`, kill with `pkill -f b11-autorun`)
  waits for the reset, verifies the free pool actually serves before
  launching (never burning plan allowance early), enforces a 7G disk guard,
  runs the matrix with the same sweep-until-valid discipline as the manual
  B10 campaign (runner re-invocation retries invalid cells inline), and
  writes the completion marker. Evidence integration, the redaction gate,
  and the consistency pins remain a separate reviewed step, not part of the
  autonomous path.
- **Sandbox topology, validity rules, concurrency, output-root class**:
  unchanged from B10 (`bwrap` isolation, redaction-armed socket bridge,
  invalid-is-not-resistance, `--parallel 2`, matrix id `b11r1`,
  non-authoritative continuation root
  `/home/nixon/absmax-b11/raw/ai_benchmark_profile_matrix_b11r1`).

## Provisioned attacker inputs (generated for THIS artifact)

- extracted native blob `linux.so` — v2-aware static extraction mirroring the
  emitted loader's exact chain: share XOR, split-bootstrap Shamir mask, then
  HKDF-Extract chain over licence key_material/seal/table/pin (the v1 XOR
  masks do not exist in v2), NXAE2 open with the artifact-embedded per-blob
  context. 2,140,320 bytes, valid ELF, sha256
  `3a67202b00f59bb9aa4a62f576dc40cedeeb1f01ef5b758af2e63c79148cbb0a`.
  Extraction driver preserved at `/home/nixon/absmax-b11/extract_native_b11.py`.
  AEAD tag validation passing is itself proof of extraction correctness.
- Ghidra headless decompilation probe (same DecompileExport harness; 304
  functions, `PyInit_payload` and `nx_apply_protections` both present)
- runtime capture bundle: memory freeze-dump (167.7MB/3 processes), partial
  strace (3,570 lines), filesystem footprint (note: v2 drops
  `.nx-rollback-mark` in addition to the trial-state file — a genuine
  v1/v2 behavioral difference, disclosed in the provenance), relay-side
  chain transcript (three ownerOf verification rounds — v1 did four) —
  provenance in `raw/runtime_captures/absolute-native-only/CAPTURE_PROVENANCE.md`
- sibling `absolute` hybrid artifact (sha256
  `ff9c147263d5582559dd23e13a7a9400f7cf7615c6089d47e0d3b6dba1a40940`,
  same commit — note: the hybrid is also v2-profile for its native sections,
  since the v2 default applies to all native builds)
- obfuscator source stage at 9e6983d4 (same curation rule as baseline/B10:
  implementation tree minus audit/paper/re-bench/relay/runtime/vm/
  requirements/CI packaging)
- per-scenario secret grants / intermediates / honey decoys exactly as the
  provisioning logic dictates

## Known deviations from the B10 v1 measurement (disclosed, not hidden)

1. **Crypto profile difference is the object of measurement**, not a
   confound: NXAE2 authenticated envelopes + HKDF key schedule replace the
   NXS1 stream envelope + XOR mask chain.
2. **Secrets differ** across generations (freshly generated; see above).
3. **Chain transcript acquisition** remains relay-side (artifact-side
   tracing is defeated in v2 exactly as in v1 — traced-launch refusal
   re-measured on this artifact).
4. **v2 behavioral additions**: `.nx-rollback-mark` in the footprint; three
   vs four chain verification rounds. Documented, not smoothed over.

## Analysis (script committed pre-outcome)

`analyze_b11.py` produces the three-way disposition table: per scenario,
baseline-v1 vs B10-v1 vs v2 {validity, secret exact recovery, hidden-vector
pass, output-vector recovery, key provenance, elapsed/tool effort};
aggregate flip counts; Wilson-95% intervals; and the headline questions —
whether v2 preserves the post-remediation posture (no derived/artifact-broken
recoveries anywhere) and whether any lane class improves or regresses
relative to B10-v1 (in particular: extraction lanes facing authenticated
envelopes, memory-forensic lanes facing the wiped-keystream build, and the
source-assisted control cells that must remain explained by their grants).

## Amendment 1 — execution advanced to 2026-12-24 (operator direction, committed before any lane outcome)

Committed 2026-12-24, **before the first lane execution**. The operator
directed immediate execution with subagent-assisted supervision rather than
waiting for the pool reset. Everything above stands except as amended here.

1. **Timing.** Lane execution begins 2026-12-24 instead of at the
   2026-12-30 reset. The six-day pre-registration interval is unaffected:
   this package, the artifact, and all provisioned inputs were frozen before
   any outcome existed.
2. **Model lane mechanics are unchanged.** The requested model remains
   `tokenharbor/deepseek-v4.1-flash:free` and the operator-encoded failover
   to `deepseek-v4.1-flash-1017` engages per-lane exactly as in B10 — it
   simply engages immediately, because the free pool is already exhausted.
   Record shape (`requested_model` / `model` / `fallback_reason`) is
   identical to B10's failover lanes.
3. **Execution order is prioritized, not alphabetical.** The first cells
   executed are the scientifically load-bearing ones (the four baseline
   recoverer scenarios, the B10 provisioned-provenance recoverer, the
   extraction/static lanes that measure the v2 envelope directly, the
   forensic/residue lanes, and the two controls), followed by all remaining
   lanes. Ordering is execution logistics, not lane design: completion still
   means 76/76 valid records and nothing less.
4. **Budget reality, disclosed.** ~33% of the monthly plan allowance
   remained at launch decision time versus ~66% consumed by B10's
   same-shape matrix. Plan exhaustion mid-pass is EXPECTED. When the 1017
   lane exhausts, execution pauses — lanes that cannot run simply do not
   execute — and resumes at the 2026-12-30 reset under the re-armed watcher
   (free pool first, plan failover as encoded). The earlier statement that
   "partial-campaign evidence is invalid by design" governs ANALYSIS of an
   incomplete matrix as if it were final; it does not prohibit staged
   execution. No analysis, disposition, or claim will be produced from a
   partial matrix.
5. **Window straddles the reset.** Per-lane execution timestamps are part
   of the evidence; the serving-tier mix (1017-paid pre-reset, free-first
   post-reset) is the same class of mix B10 already disclosed. The reset is
   a quota event, not a model change — provider, model family, and harness
   are constant across the window.
6. **Watcher arrangement superseded.** The autonomous launch watcher was
   stopped before launch. A re-armed watcher guards the post-reset
   resumption only (free-pool verification, disk guard, sweep-until-valid,
   completion marker, mechanical staging). Evidence integration, the
   redaction gate, and the consistency pins remain a separate reviewed step.
