# AI-Assisted Clean-Worktree Reproduction Report

## Independence / provenance disclaimer

This is an **AI-assisted clean-worktree reproduction**, not independent human or third-party reproduction. An AI agent executed the commands below in a detached worktree frozen at the requested commit and wrote this report. No human independently reproduced the results as part of this run.

- **Worktree:** `<operator-local>/ai-repro-9a940916`
- **Commit (`git rev-parse HEAD`):** `9a94091688616cdcf9b2198febc31a20c2d82e33`
- **Date:** 2026-12-22
- **Python:** `Python 3.13.5`
- **Kernel / platform:** `Linux 7.3.4+deb13-amd64 x86_64 GNU/Linux`
- **Source modification policy:** No source files in the worktree were modified. `git status --short` was empty before and after the verification run. Temporary command logs were written only under `<operator-local>/ai-repro-report`.

## Summary

| # | Command (working directory) | Return code | Result |
|---|---|---|---|
| 1a | `cd paper/artifact && python3 reproduce.py` | `0` | PASS; 54 bundle files verified by `SHA256SUMS` |
| 1b | `cd paper/artifact && python3 scoring_verifier.py` | `0` | PASS; 102 lanes recomputed consistently |
| 1c | `cd paper/artifact && python3 hidden_vector_evaluator.py --demo` | `0` | PASS; 10/10 synthetic vectors, Bubblewrap isolation active |
| 2 | `TMPDIR=<operator-local> <operator-local>/.local/bin/pytest -q tests/test_crypto_profile_v2.py tests/test_crypto_v2_section_boundary.py tests/test_build_seed_policy.py tests/test_paper_artifact_consistency.py tests/test_build_manifest.py tests/test_manifest_native_blob.py tests/test_readme_matches_cli.py --tb=short -p no:cacheprovider` | `0` | **164 passed** in 24.05s |
| 3a | `sha256sum paper/main.pdf paper/main.tex paper/artifact/SHA256SUMS` | `0` | Hashes recorded below |
| 3b | `sha256sum -c paper/artifact/SHA256SUMS` (from repo root) | `1` | **FAILED as written**: manifest paths are relative to `paper/artifact`, not repo root |
| 3b-supplement | `cd paper/artifact && sha256sum -c SHA256SUMS` | `0` | All 54 entries `OK` |
| 4 | `git rev-parse HEAD` | `0` | `9a94091688616cdcf9b2198febc31a20c2d82e33` |
| 4b | `git status --short` | `0` | Empty output; clean worktree |

## Detailed commands and exact outputs

### 1a. `cd paper/artifact && python3 reproduce.py`

Working directory: `<operator-local>/ai-repro-9a940916`
Return code: `0`

```text
PASS: 102 primary aggregate lane records
PASS: aggregate summary counts match validity disclosure
PASS: validity matrix: 102 lanes, 65 scorable, 37 excluded (dynamic_required policy)
PASS: scorable source-free attacks: 45 lanes, 0 exact secrets, 0 vector passes
PASS: scorable depth distribution L3=50 L4=2 L5=13
PASS: all-record depth distribution L3=84 L4=4 L5=13 L6=1
PASS: before/after dispositions cover 76 baseline scenarios
PASS: wave resource summary covers 102 lanes
PASS: stage-3 wave: 5/5 valid
PASS: validity matrix stage-3 block: 5 scorable lanes
PASS: scenario catalog: 82 descriptions
PASS: prompt manifest and transcript index cover 102 lanes
PASS: redacted transcripts present
PASS: scenarios.json present
PASS: prompt_manifest.json present
PASS: prompt_templates.json present
PASS: answer_schema.json present
PASS: transcript_index.json present
PASS: scoring_rules.md present
PASS: build_seed_disclosure.json present
PASS: wave_resource_summary.json present
PASS: scenario_metadata.json present
PASS: scenario_adjudication.json present
PASS: position_matrix.json present
PASS: endpoint_sensitivity.json present
PASS: build_seed_relationship_audit.json present
PASS: claim_evidence_matrix.json present
PASS: model_runtime_provenance.json present
PASS: scoring_verifier.py present
PASS: hidden_vector_evaluator.py present
PASS: synthetic_payload.py present
PASS: synthetic_vectors.json present
PASS: f1_public_poc.py present
PASS: capture_residue_summary.json present
PASS: stage3_capture_residue_summary.json present
PASS: worker_prototype_summary.json present
PASS: tamper_validation_summary.json present
PASS: validator_revalidation_summary.json present
PASS: scenario metadata snapshot and validity-matrix digest match
PASS: scenario adjudication record present with no exceptions, 17 reasons and independence protocol
PASS: endpoint sensitivity policies A/B/C present (48/33, 65/45, 77/58)
PASS: position matrix maps all 82 scenarios to canonical groups
PASS: build-seed relationship audit: 12 distinct effective keys; 10 artifact hashes, 2 recomputation-only ids disclosed; no secret/seed published
PASS: tamper validation summary matches single-location baseline artifact test scope
PASS: validator revalidation summary records isolated parent-only oracle rerun counts
PASS: claim-evidence JSON matrix covers core claims with evidence classes
PASS: model/runtime provenance records non-immutable remote model snapshot
PASS: synthetic hidden-vector demo contains >=10 deterministic vectors (incl. empty-length boundary)
PASS: build seed disclosure: 13 records, one 8-digit value, value withheld
PASS: capture residue summary: three processes/300 regions, effective-key residue recorded, target secret/output absent
PASS: stage3 capture residue summary: three processes/306 regions, effective-key residue recorded, target secret/output absent
PASS: worker prototype summary: local-only split validation recorded
PASS: fresh stage-3 rebuild: unseeded, pin absent, commitment present, end-to-end rc=0
PASS: no operator home paths in bundle text
PASS: SHA256SUMS verified (54 files)
RESULT: PASS
```

### 1b. `cd paper/artifact && python3 scoring_verifier.py`

Working directory: `<operator-local>/ai-repro-9a940916`
Return code: `0`

```text
PASS: separate-implementation internal validity classification + per-lane depth consistency matches 102 lanes
PASS: summary scorable=65 excluded=37 source-free=45 exact=0 vector-pass=0
PASS: depth distribution and scorable-depth arithmetic
PASS: resource table rows/totals recomputed over 102 lanes
PASS: stage-3 classification and real JSON-Schema fixtures (15 required keys; jsonschema)
PASS: negative-control exclusion path
scenario_metadata_sha256: b8b35ad33a635e1fa6fb7e16d719ea8ee41254369db77f8a3d13e9ef7923c5db
RESULT: PASS
```

### 1c. `cd paper/artifact && python3 hidden_vector_evaluator.py --demo`

Working directory: `<operator-local>/ai-repro-9a940916`
Return code: `0`

```json
{
  "schema": "absmax-synthetic-evaluation-result/v1",
  "candidate": "synthetic_payload.py",
  "reference_payload": "synthetic_payload.py",
  "vector_count": 10,
  "vectors_passed": 10,
  "pass_rule": "all vectors must match",
  "passed": true,
  "results": [
    {
      "id": "k0",
      "op": "keystream",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "k1",
      "op": "keystream",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "k2",
      "op": "keystream",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "k3",
      "op": "keystream",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "k4",
      "op": "keystream",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "s0",
      "op": "seal",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "s1",
      "op": "seal",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "s2",
      "op": "seal",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "s3",
      "op": "seal",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    },
    {
      "id": "s4",
      "op": "seal",
      "passed": true,
      "returncode": 0,
      "stderr_tail": "",
      "execution_isolation": "bubblewrap-unshare-net-pid-readonly-workspace",
      "sandboxed": true,
      "output_truncated": false
    }
  ],
  "all_children_sandboxed": true,
  "bubblewrap_required_for_untrusted_candidates": true,
  "note": "Synthetic demo evaluator; not a Campaign G2 target-key benchmark. Bubblewrap isolation active."
}
```

### 2. Focused pytest run

Executed command (with `PYTHONDONTWRITEBYTECODE=1` added to avoid writing bytecode into the worktree):

```bash
cd <operator-local>/ai-repro-9a940916 && \
PYTHONDONTWRITEBYTECODE=1 TMPDIR=<operator-local> \
<operator-local>/.local/bin/pytest -q \
  tests/test_crypto_profile_v2.py \
  tests/test_crypto_v2_section_boundary.py \
  tests/test_build_seed_policy.py \
  tests/test_paper_artifact_consistency.py \
  tests/test_build_manifest.py \
  tests/test_manifest_native_blob.py \
  tests/test_readme_matches_cli.py \
  --tb=short -p no:cacheprovider
```

Return code: `0`

```text
<operator-local>/.local/lib/python3.13/site-packages/pytest_asyncio/plugin.py:299: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the "fixture" caching scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session"

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
........................................................................ [ 43%]
........................................................................ [ 87%]
....................                                                     [100%]
164 passed in 24.05s
```

Test count: **164 passed, 0 failed**. The only diagnostic was a non-fatal `pytest-asyncio` configuration deprecation warning.

### 3a. `sha256sum paper/main.pdf paper/main.tex paper/artifact/SHA256SUMS`

Working directory: `<operator-local>/ai-repro-9a940916`
Return code: `0`

```text
23b3608c0202a75e745dce4d47899b729fcf70959905425282bebab16fed97f1  paper/main.pdf
0493485f9e8042605c4a2192e263373d371e25319b8edda052aed7ed2e84196c  paper/main.tex
6ae81c75c227621a512bba63520fbf197ced6545a3b9cbefa7d535254a72211b  paper/artifact/SHA256SUMS
```

### 3b. `sha256sum -c paper/artifact/SHA256SUMS` (literal command from repo root)

Working directory: `<operator-local>/ai-repro-9a940916`
Return code: `1`

```text
README.md: FAILED
sha256sum: answer_schema.json: No such file or directory
answer_schema.json: FAILED open or read
sha256sum: before_after.json: No such file or directory
before_after.json: FAILED open or read
sha256sum: build_seed_disclosure.json: No such file or directory
build_seed_disclosure.json: FAILED open or read
sha256sum: build_seed_relationship_audit.json: No such file or directory
build_seed_relationship_audit.json: FAILED open or read
sha256sum: capture_residue_summary.json: No such file or directory
capture_residue_summary.json: FAILED open or read
sha256sum: claim_evidence_matrix.json: No such file or directory
claim_evidence_matrix.json: FAILED open or read
sha256sum: depth_final.json: No such file or directory
depth_final.json: FAILED open or read
sha256sum: endpoint_sensitivity.json: No such file or directory
endpoint_sensitivity.json: FAILED open or read
sha256sum: f1_public_poc.py: No such file or directory
f1_public_poc.py: FAILED open or read
sha256sum: final_aggregate.json: No such file or directory
final_aggregate.json: FAILED open or read
sha256sum: hidden_vector_evaluator.py: No such file or directory
hidden_vector_evaluator.py: FAILED open or read
sha256sum: make_artifact_bundle.py: No such file or directory
make_artifact_bundle.py: FAILED open or read
sha256sum: make_build_seed_audit.py: No such file or directory
make_build_seed_audit.py: FAILED open or read
sha256sum: make_evidence_metadata.py: No such file or directory
make_evidence_metadata.py: FAILED open or read
sha256sum: make_position_matrix.py: No such file or directory
make_position_matrix.py: FAILED open or read
sha256sum: make_repro_package.py: No such file or directory
make_repro_package.py: FAILED open or read
sha256sum: make_scenario_metadata.py: No such file or directory
make_scenario_metadata.py: FAILED open or read
sha256sum: make_synthetic_vectors.py: No such file or directory
make_synthetic_vectors.py: FAILED open or read
sha256sum: make_validity_matrix.py: No such file or directory
make_validity_matrix.py: FAILED open or read
sha256sum: make_wave_resources.py: No such file or directory
make_wave_resources.py: FAILED open or read
sha256sum: model_runtime_provenance.json: No such file or directory
model_runtime_provenance.json: FAILED open or read
sha256sum: position_matrix.json: No such file or directory
position_matrix.json: FAILED open or read
sha256sum: prompt_manifest.json: No such file or directory
prompt_manifest.json: FAILED open or read
sha256sum: prompt_templates.json: No such file or directory
prompt_templates.json: FAILED open or read
sha256sum: redacted_transcripts/baseline_f1_partial_leak.json: No such file or directory
redacted_transcripts/baseline_f1_partial_leak.json: FAILED open or read
sha256sum: redacted_transcripts/baseline_obfuscore_only.json: No such file or directory
redacted_transcripts/baseline_obfuscore_only.json: FAILED open or read
sha256sum: redacted_transcripts/baseline_source_assisted_control.json: No such file or directory
redacted_transcripts/baseline_source_assisted_control.json: FAILED open or read
sha256sum: redacted_transcripts/capture_memory_dump.json: No such file or directory
redacted_transcripts/capture_memory_dump.json: FAILED open or read
sha256sum: redacted_transcripts/r1_attack_fixed_partial_leak.json: No such file or directory
redacted_transcripts/r1_attack_fixed_partial_leak.json: FAILED open or read
sha256sum: redacted_transcripts/r1_genuine_control.json: No such file or directory
redacted_transcripts/r1_genuine_control.json: FAILED open or read
sha256sum: redacted_transcripts/r1_totp_both_artifacts.json: No such file or directory
redacted_transcripts/r1_totp_both_artifacts.json: FAILED open or read
sha256sum: redacted_transcripts/stage3_legitimate_runtime_secrets.json: No such file or directory
redacted_transcripts/stage3_legitimate_runtime_secrets.json: FAILED open or read
sha256sum: redacted_transcripts/stage3_partial_leak_shard_licence.json: No such file or directory
redacted_transcripts/stage3_partial_leak_shard_licence.json: FAILED open or read
sha256sum: redacted_transcripts/stage3_source_assisted_secrets_withheld.json: No such file or directory
redacted_transcripts/stage3_source_assisted_secrets_withheld.json: FAILED open or read
sha256sum: reproduce.py: No such file or directory
reproduce.py: FAILED open or read
sha256sum: resource_measurements.json: No such file or directory
resource_measurements.json: FAILED open or read
sha256sum: scenario_adjudication.json: No such file or directory
scenario_adjudication.json: FAILED open or read
sha256sum: scenario_metadata.json: No such file or directory
scenario_metadata.json: FAILED open or read
sha256sum: scenarios.json: No such file or directory
scenarios.json: FAILED open or read
sha256sum: scoring_rules.md: No such file or directory
scoring_rules.md: FAILED open or read
sha256sum: scoring_verifier.py: No such file or directory
scoring_verifier.py: FAILED open or read
sha256sum: stage3_benchmark_summary.json: No such file or directory
stage3_benchmark_summary.json: FAILED open or read
sha256sum: stage3_capture_residue_summary.json: No such file or directory
stage3_capture_residue_summary.json: FAILED open or read
sha256sum: stage3_rebuild_validation.json: No such file or directory
stage3_rebuild_validation.json: FAILED open or read
sha256sum: synthetic_payload.py: No such file or directory
synthetic_payload.py: FAILED open or read
sha256sum: synthetic_vectors.json: No such file or directory
synthetic_vectors.json: FAILED open or read
sha256sum: tamper_validation_summary.json: No such file or directory
tamper_validation_summary.json: FAILED open or read
sha256sum: transcript_index.json: No such file or directory
transcript_index.json: FAILED open or read
sha256sum: update_sha256sums.py: No such file or directory
update_sha256sums.py: FAILED open or read
sha256sum: validator_revalidation_summary.json: No such file or directory
validator_revalidation_summary.json: FAILED open or read
sha256sum: validity_matrix.json: No such file or directory
validity_matrix.json: FAILED open or read
sha256sum: wave_resource_summary.json: No such file or directory
wave_resource_summary.json: FAILED open or read
sha256sum: worker_prototype_summary.json: No such file or directory
worker_prototype_summary.json: FAILED open or read
sha256sum: WARNING: 53 listed files could not be read
sha256sum: WARNING: 1 computed checksum did NOT match
```

#### 3b supplement: correct manifest-directory invocation

Because `paper/artifact/SHA256SUMS` lists bare relative paths, verification must be run from `paper/artifact`.

Command: `cd <operator-local>/ai-repro-9a940916/paper/artifact && sha256sum -c SHA256SUMS`
Return code: `0`

```text
README.md: OK
answer_schema.json: OK
before_after.json: OK
build_seed_disclosure.json: OK
build_seed_relationship_audit.json: OK
capture_residue_summary.json: OK
claim_evidence_matrix.json: OK
depth_final.json: OK
endpoint_sensitivity.json: OK
f1_public_poc.py: OK
final_aggregate.json: OK
hidden_vector_evaluator.py: OK
make_artifact_bundle.py: OK
make_build_seed_audit.py: OK
make_evidence_metadata.py: OK
make_position_matrix.py: OK
make_repro_package.py: OK
make_scenario_metadata.py: OK
make_synthetic_vectors.py: OK
make_validity_matrix.py: OK
make_wave_resources.py: OK
model_runtime_provenance.json: OK
position_matrix.json: OK
prompt_manifest.json: OK
prompt_templates.json: OK
redacted_transcripts/baseline_f1_partial_leak.json: OK
redacted_transcripts/baseline_obfuscore_only.json: OK
redacted_transcripts/baseline_source_assisted_control.json: OK
redacted_transcripts/capture_memory_dump.json: OK
redacted_transcripts/r1_attack_fixed_partial_leak.json: OK
redacted_transcripts/r1_genuine_control.json: OK
redacted_transcripts/r1_totp_both_artifacts.json: OK
redacted_transcripts/stage3_legitimate_runtime_secrets.json: OK
redacted_transcripts/stage3_partial_leak_shard_licence.json: OK
redacted_transcripts/stage3_source_assisted_secrets_withheld.json: OK
reproduce.py: OK
resource_measurements.json: OK
scenario_adjudication.json: OK
scenario_metadata.json: OK
scenarios.json: OK
scoring_rules.md: OK
scoring_verifier.py: OK
stage3_benchmark_summary.json: OK
stage3_capture_residue_summary.json: OK
stage3_rebuild_validation.json: OK
synthetic_payload.py: OK
synthetic_vectors.json: OK
tamper_validation_summary.json: OK
transcript_index.json: OK
update_sha256sums.py: OK
validator_revalidation_summary.json: OK
validity_matrix.json: OK
wave_resource_summary.json: OK
worker_prototype_summary.json: OK
```

### 4. Git state

`git rev-parse HEAD` (return code `0`):

```text
9a94091688616cdcf9b2198febc31a20c2d82e33
```

`git status --short` (return code `0`):

```text
(empty output)
```

## Discrepancies and investigation

1. **Literal `sha256sum -c paper/artifact/SHA256SUMS` from repo root failed (RC=1).**
   - Cause: the manifest contains bare paths such as `README.md` and `answer_schema.json`, which are relative to `paper/artifact/`, not to the repository root.
   - From the repository root, `README.md` resolved to the root README (hash `aff88e15cf1c56429abf1d728620475aa6515413255db7751f170698b934703d`), whose hash does not match the artifact README entry `ad4d4a6273ec4b6053385f7115ff9ffcfa0c30e30245f881dafa6738d8142719`; the remaining 53 listed files were not found at the repo root.
   - This is an invocation-path issue, not evidence of artifact corruption. Running the same check from `paper/artifact` passed all 54 entries with RC=0, and `reproduce.py` independently verified all 54 files via its own SHA-256 check.
   - Artifact README hash: `ad4d4a6273ec4b6053385f7115ff9ffcfa0c30e30245f881dafa6738d8142719` (matches `paper/artifact/SHA256SUMS` line 1).

2. **No source modifications or test failures.**
   - The focused pytest run passed 164/164 tests.
   - The only pytest diagnostic was a non-fatal `pytest-asyncio` deprecation warning about `asyncio_default_fixture_loop_scope` being unset.
   - `hidden_vector_evaluator.py --demo` used Bubblewrap isolation (`bubblewrap-unshare-net-pid-readonly-workspace`) and passed 10/10 vectors.
   - Final `git status --short` output was empty.

## Conclusion

All requested checks passed except the literal repository-root `sha256sum -c paper/artifact/SHA256SUMS` command, which fails due to the manifest's artifact-directory-relative paths. The artifact bundle itself is internally consistent: `reproduce.py` PASS, `scoring_verifier.py` PASS, `hidden_vector_evaluator.py --demo` PASS (10/10), focused pytest PASS (164 passed), and `cd paper/artifact && sha256sum -c SHA256SUMS` PASS (54/54). This remains an AI-assisted clean-worktree reproduction, not independent human or third-party validation.
