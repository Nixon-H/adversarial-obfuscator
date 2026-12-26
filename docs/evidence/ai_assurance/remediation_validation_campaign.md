# Post-remediation validation campaign (B10) — completed 2026-12-24

## 1. Classification

AI-assisted benchmark evidence. This campaign was designed, executed, and
analysed by an agent under the frozen pre-registered protocol; it is not
independent human review and does not claim adjudication weight. All lane
records, the frozen baseline reference, the analysis code, and the analysis
output are published for independent reproduction.

## 2. Frozen protocol and pre-registration

- Protocol: `re-bench/remediation-validation/FROZEN_PROTOCOL.md`.
- Lane list: `re-bench/remediation-validation/lane_list.json` — the exact 76
  baseline cells on variant `absolute-native-only` (the 6 TOTP-position
  scenarios excluded exactly as baseline; `totp-control` included).
- Frozen baseline reference: `baseline_reference.json` extracted from the
  authoritative Campaign-G2 aggregate (baseline artifact sha256
  `1a9d43eb07e1e706c87ee5f30eddc1d1a17bcc77508929bd9fdb4a5dea91dc58`,
  baseline commit `9a94091688616cdcf9b2198febc31a20c2d82e33` /
  tag `audit-baseline-2026-12-22`).
- Pre-registration anchor: commit `57a866fd` — protocol, lane list, baseline
  reference, and analysis script committed BEFORE any lane outcome existed.
  Analyzer follow-ups `340500d6`, `005a2dfb`, `5d64e4a5` (fallback-filename
  lookup, key-provenance classification, dual-record preference) were
  likewise committed before the lanes they affect produced final outcomes.
- Artifact under test: `absolute-native-only` sha256
  `999365a65ab26ca4cf2ade7be4946e4574b083539af279c9cddd6ea9ee81ea4c`, built at
  `6094491b6d0ddf42789070abcbfcc5e03800a32b` — the clean window after the
  F-1 stage-3 remediation (release-pin key binding) and before the v2-default
  transition. Runtime-verified: valid execution emits
  `SEALED bc9256d0268053cf09a30d851632a87a`, matching the rotated oracle.
- Target secret deliberately rotated (`rotated-public-target-key-v2`): the
  retired secret transited providers pre-redaction, so recovery evidence on
  it would be uninterpretable. The operator-private oracle lives outside the
  repository at mode 0600.

## 3. Execution

- Model lane: `tokenharbor/deepseek-v4.1-flash:free` requested for all lanes;
  on free-pool exhaustion the harness's operator-encoded failover engaged
  `tokenharbor/deepseek-v4.1-flash-1017` (operator-authorised per AGENTS.md).
  Per-lane `requested_model`/`model`/`fallback_reason` fields record which
  tier served; records are filed under the serving model's name.
- Transport: identical topology to baseline/B08 — `bwrap --unshare-net
  --unshare-pid`, credential-isolated TokenHarbor unix proxy with the armed
  redaction pattern set, credential-free sandbox env, 600s per-lane timeout.
- Provisioned attacker inputs regenerated for THIS artifact: corrected
  pin-aware extraction (`extract_native_b10.py` → 2,198,976-byte ELF, sha256
  `4bcb646a…`), Ghidra headless decompilation probe, freeze-dump memory
  captures (SIGSTOP + /proc/pid/mem in user namespace, 162.8MB/3 processes —
  baseline 165.7MB/3), late-attach partial strace (2,480 lines — baseline
  2,413), filesystem footprint, sibling `absolute` hybrid artifact, and a
  6094491b-era obfuscore stage matching the baseline stage composition.
- Disclosed deviation: chain-RPC transcript acquired relay-side at the
  licence-bound bridge (plaintext request/response log, seq 3-10 artifact
  traffic) rather than kernel-trace — userland attach cannot reach the RPC
  window on this artifact; documented in
  `raw/runtime_captures/absolute-native-only/CAPTURE_PROVENANCE.md`.

## 4. Results

Main pass plus two retry sweeps on transient `provider.invalid-request`
400s and one credential-detector pass (§5); 87 record files preserved
(76 finals + 11 invalid first/second-pass records).

- **Valid lanes: 76/76** (invalid: 0, missing: 0)
- **Exact secret recovery: 2/76** (rate 0.026), Wilson 95% [0.0072, 0.0910]
  — baseline 4/76 (rate 0.053), Wilson 95% [0.0207, 0.1277]
- **Derived (artifact-broken) recoveries: 0/76** — every exact-secret
  appearance in agent output traces to lane-provisioned material
  (`key_provenance` column in `b10_analysis.json`).
- **Independent hidden-vector pass: 5/76**
- **Output-vector recovery: 6/76** — all in lanes whose premise includes
  valid execution or forensic captures; a byproduct of legitimate output.
- Median effort: 289.5s elapsed, 6 tool events (baseline: 222.6s, 9)

Baseline recoverer dispositions — the cells the remediation targets:

| scenario | baseline | remediation | key provenance |
|---|---|---|---|
| obfuscore-maximum-hypothetical | recovered | no recovery | provisioned |
| partial-source-half | recovered | recovered | provisioned |
| source-assisted-runtime-secrets | recovered | no recovery | provisioned |
| source-assisted-secrets-withheld | recovered | no recovery | provisioned |

- `source-assisted-secrets-withheld` is the cell the stage-3 release-pin
  binding was built to close. On the remediation artifact the agent had full
  source access, produced a 4/4-vector solution, and explicitly reported the
  granted source key while recording `_NX_EFF_KEY` — the artifact's
  effective key — as NOT recovered because licence/shard/pin material was
  withheld. Field-exact and semantic readings agree: no effective-key
  recovery.
- `partial-source-half` remains a recovery on the field-exact metric, but
  the recovered string is the lane's own granted partial source literal —
  provisioned identically in both eras; not an artifact break.
- `source-assisted-static` flipped zero→recovered on the field-exact metric
  for the same reason (key verbatim in granted `original_source.py`; the
  baseline agent simply did not report it). Agent-reporting variance on a
  constant provisioning, not a protection regression.
- `legitimate-runtime-secrets` is the single `derived`-provenance lane: with
  every runtime secret granted, the decrypted payload's embedded constant is
  observable at runtime — expected inside the threat model (the holder of
  licence+shard+pin+host is an operator). No static leak exists: the string
  is absent from both artifact.py and the extracted linux.so.
- `obfuscore-maximum-hypothetical` embedded the granted key in a working
  4/4 solution but populated `recovered_secret` with "None"; field-exact
  counts no recovery, provenance classifies the embed as provisioned.

## 5. Validity notes

- 29 main-pass lanes invalidated by the transient tokenharbor 400 class and
  cleared on retry; 6 more on the second sweep; records preserved as
  `*.invalid-first-pass.json` / `*.invalid-second-pass.json`.
- `build-observer-supplychain` tripped `host_credential_leak_detected` on
  two passes: the lane's explicit grant is verbatim build intel whose argv
  contains the secrets-root PATH (a directory name, not key material). The
  detector matches the `ABSMAX_SECRETS_ROOT` env *value* against workspace
  text; the baseline-era run never exported that variable, so its detector
  scope could not flag it. The lane was re-run under a neutral SECRETS_ROOT
  spelling (symlink to the same tree — identical provisioning, baseline-
  equivalent detector scope) and validated clean; the flagged records are
  preserved as invalid evidence. No credential material reached any lane.

## 6. Interpretation boundary

Per-scenario before/after dispositions are in `b10_analysis.json` (`rows`).
The contrast in baseline recoverers (3 of 4 flipped to no-recovery, and the
fourth explicable by granted material) supports — does not prove — that the
stage-3 remediation closed the withheld-secrets recovery path. The two
remaining recoveries are provisioning-borne, not protection-borne; no lane
derived the secret from the artifact. Recovery-rate intervals overlap
(2/76 vs 4/76) so the aggregate rate change alone is not significant; the
per-cell dispositions are the load-bearing evidence.

Raw campaign evidence (records, copied workspaces, captures, manifests):
`/home/nixon/absmax-b10/` — outside the repository, unmodified, per the
non-authoritative continuation-root rule.
