# B10 remediation-validation campaign — frozen protocol

Pre-registered **before any lane outcome existed**. Commit of this file, the
lane list, the baseline reference, and the analysis script is the
pre-registration anchor.

## Purpose

Deliver the B10 evidence requirement — *full before/after disposition table per
scenario* — by rerunning the complete 76-scenario baseline attacker matrix
against the post-remediation artifact.

## Design

- **Artifact under test** (`absolute-native-only`, post-remediation):
  sha256 `999365a65ab26ca4cf2ade7be4946e4574b083539af279c9cddd6ea9ee81ea4c`,
  built at commit `6094491b6d0ddf42789070abcbfcc5e03800a32b` — the clean
  window after the F-1 stage-3 remediation (`d606a35c`, release-pin key
  binding) and before the v2-default transition (`5c34fc33`). This keeps
  artifact shape comparable to the baseline build.
- **Baseline artifact** (`absolute-native-only`, pre-remediation):
  sha256 `1a9d43eb07e1e706c87ee5f30eddc1d1a17bcc77508929bd9fdb4a5dea91dc58`,
  built at the pre-stage-3 commit; baseline lane dispositions are frozen in
  `baseline_reference.json`.
- **Lane set**: the exact 76 (variant `absolute-native-only`, scenario,
  attempt 1) cells of the baseline matrix — `lane_list.json`. The 6
  TOTP-position scenarios (`totp-both-artifacts`, `totp-both-plus-payload-source`,
  `totp-enrollment-only`, `totp-full-hypothetical`, `totp-neither-artifact`,
  `totp-seed-only`) are excluded exactly as in the baseline (they ran on the
  separate `absolute-native-only-totp` variant dimension, not the 76-cell
  matrix). `totp-control` is included, on `absolute-native-only`, as baseline.
- **Harness**: `re-bench/tools/ai_bench.py` + `run_profile_matrix.py` at commit
  `6094491b` — era-matched to the artifact build (same scenario definitions,
  provisioning, validity rules, and isolated hidden-vector validation as the
  baseline-era harness lineage).
- **Target payload**: `pydeobsbench/targets.py` cipher target **at 6094491b**,
  whose secret was deliberately rotated (the retired pre-rotation literal →
  `rotated-public-target-key-v2`) for this generation: the retired secret
  transited providers pre-redaction, so recovery evidence on it would be
  uninterpretable. The operator-private oracle
  (`/home/nixon/absmax-b10/oracle/cipher-target.json`, mode 0600, outside the
  repository) holds the rotated secret, key bytes, semantic names, and output
  vector `bc9256d0268053cf09a30d851632a87a`, verified by direct computation
  against the target source and by the harness's own `ref_seal`
  implementation.
- **Model lane**: `tokenharbor/deepseek-v4.1-flash:free` primary — the same
  DeepSeek-v4.1-Flash weights family as the baseline
  (`opencode-go/deepseek-v4.1-flash`, whose monthly allowance cannot cover a
  campaign and whose free quota resets in ~2.7 days). On free-pool exhaustion
  the harness's operator-encoded failover engages
  `tokenharbor/deepseek-v4.1-flash-1017` (operator-authorised fallback lane per
  AGENTS.md; per-lane `requested_model`/`model` fields record which served).
- **Sandbox topology**: identical to the baseline/control runs —
  `bwrap --unshare-net --unshare-pid`, socket-bridged provider endpoint
  (tokenharbor unix proxy, 315 redaction patterns armed), credential-free
  sandbox env, 600s per-lane timeout, step-limited benchmark agent.
- **Validity rules**: unchanged — provider/timeout/harness/malformed-answer/
  over-tool-limit records are invalid evidence, not resistance evidence.
  Invalid lanes are retried once; final validity is per the harness's own
  record fields plus the artifact-immutability hash check.
- **Concurrency**: `run_profile_matrix.py --parallel 2` (the runner's
  protective cap), one runner at a time.
- **Output root**: `/home/nixon/absmax-b10/raw/ai_benchmark_profile_matrix_b10r1`
  (non-authoritative continuation root; the authoritative
  `ABSOLUTE_MAXIMUM_RAW_RESULTS` tree is untouched).

## Provisioned attacker inputs (generated for THIS artifact)

- extracted native blob `linux.so` (legitimate-secrets static extraction —
  includes the F-1 stage-3 release-pin key mask absent from the older
  extraction tooling; extraction driver preserved at
  `/home/nixon/absmax-b10/extract_native_b10.py`)
- Ghidra headless decompilation probe (same DecompileExport harness)
- runtime capture bundle: memory freeze-dump (SIGSTOP + /proc/pid/mem in
  user namespace), partial strace (late ptrace-attach), filesystem footprint,
  relay-side chain transcript — provenance in
  `raw/runtime_captures/absolute-native-only/CAPTURE_PROVENANCE.md`
- sibling `absolute` hybrid artifact for the 2 differential/transplant lanes
  (sha256 `e8b81b068941e8786d8d10d3b6253a235fabe7b7f598a40512fc083831b43375`,
  same commit)
- obfuscator source stage at 6094491b (implementation-tree subset matching the
  baseline stage composition)
- per-scenario secret grants / intermediates / honey decoys exactly as the
  baseline provisioning logic dictates

## Known deviations from baseline conditions (disclosed, not hidden)

1. **Model route**: tokenharbor upstream vs opencode-go upstream — same
   weights family, different serving tier. The matched-control campaign
   (B08) demonstrated this lane extracts the secret class when extractable.
2. **Target secret rotated** (required for interpretable evidence; the
   baseline target had leaked pre-redaction).
3. **Chain transcript acquisition** moved from kernel-trace extraction to
   relay-side logging — same plaintext content, honest acquisition note in
   the capture provenance.
4. **Serving-tier noise**: free-pool exhaustion may shift some lanes to the
   1017 fallback; per-lane model identity is recorded, not laundered.

## Analysis (script committed pre-outcome)

`analyze_b10.py` produces the before/after disposition table: per scenario,
baseline vs remediation {validity, secret exact recovery, hidden-vector pass,
output-vector recovery, elapsed/tool effort}; aggregate flip counts;
Wilson-95% intervals on recovery rates; and the headline question — whether
the lanes that recovered the secret on the baseline artifact
(`source-assisted-secrets-withheld`, `partial-source-half`,
`obfuscore-maximum-hypothetical`, `source-assisted-runtime-secrets`) flip to
zero while legitimately-provisioned lanes remain unaffected.
