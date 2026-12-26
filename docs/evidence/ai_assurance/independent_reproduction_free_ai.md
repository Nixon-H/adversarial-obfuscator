# Free-Model AI-Assisted Reproduction at `98ae0199`

**Model:** Iceman Contributor Free via the `iceman-implementer` subagent (free OpenCode model lane).
**This is AI-assisted reproduction, not independent human review.**

# AI-assisted reproduction report (read-only verification)

**Scope / disclosure:** This is an AI-assisted reproduction run in a detached clean worktree. It is **not** an independent human review. No files in the worktree were modified.

## Worktree / commit verified

- Worktree: `<operator-local>/final-verify-98ae0199` (read-only)
- `git rev-parse HEAD`: `98ae0199fa25e1ba42479e025e1c4ba661e4b0a0`
- `git status --short`: (empty output; clean worktree)
- Report written to: `<operator-local>/ai-repro-free/report.md`

## Commands executed (exact), return codes, and summary

### 1. Artifact checksum verification
- Command: `cd paper/artifact && sha256sum -c SHA256SUMS`
- Working dir: `<operator-local>/final-verify-98ae0199`
- Exit code: `0`
- Summary: 54 files checked, all reported `OK` (README.md through worker_prototype_summary.json as listed in SHA256SUMS).

### 2. Artifact reproduction script
- Command: `cd paper/artifact && python3 reproduce.py`
- Working dir: `<operator-local>/final-verify-98ae0199`
- Exit code: `0`
- Summary lines (key): `PASS: 102 primary aggregate lane records`; `PASS: aggregate summary counts match validity disclosure`; `PASS: validity matrix: 102 lanes, 65 scorable, 37 excluded (dynamic_required policy)`; `PASS: scorable source-free attacks: 45 lanes, 0 exact secrets, 0 vector passes`; `PASS: scorable depth distribution L3=50 L4=2 L5=13`; `PASS: all-record depth distribution L3=84 L4=4 L5=13 L6=1`; `PASS: SHA256SUMS verified (54 files)`; final line `RESULT: PASS`.

### 3. Scoring verifier
- Command: `cd paper/artifact && python3 scoring_verifier.py`
- Working dir: `<operator-local>/final-verify-98ae0199`
- Exit code: `0`
- Summary lines: `PASS: separate-implementation internal validity classification + per-lane depth consistency matches 102 lanes`; `PASS: summary scorable=65 excluded=37 source-free=45 exact=0 vector-pass=0`; `PASS: depth distribution and scorable-depth arithmetic`; `PASS: resource table rows/totals recomputed over 102 lanes`; `PASS: stage-3 classification and real JSON-Schema fixtures (15 required keys; jsonschema)`; `PASS: negative-control exclusion path`; `scenario_metadata_sha256: b8b35ad33a635e1fa6fb7e16d719ea8ee41254369db77f8a3d13e9ef7923c5db`; final line `RESULT: PASS`.

### 4. Hidden vector evaluator (demo)
- Command: `cd paper/artifact && python3 hidden_vector_evaluator.py --demo`
- Working dir: `<operator-local>/final-verify-98ae0199`
- Exit code: `0`
- Summary (from JSON output): `"passed": true`, `"vector_count": 10`, `"vectors_passed": 10`, `"pass_rule": "all vectors must match"`, `"all_children_sandboxed": true`, `"bubblewrap_required_for_untrusted_candidates": true`. Note in output: "Synthetic demo evaluator; not a Campaign G2 target-key benchmark. Bubblewrap isolation active."

### 5. Focused pytest suite
- Command: `cd <operator-local>/final-verify-98ae0199 && TMPDIR=<operator-local> <operator-local>/.local/bin/pytest -q tests/test_crypto_profile_v2.py tests/test_crypto_v2_section_boundary.py tests/test_build_seed_policy.py tests/test_paper_artifact_consistency.py tests/test_build_manifest.py tests/test_manifest_native_blob.py tests/test_readme_matches_cli.py --tb=short -p no:cacheprovider`
- Exit code: `0`
- Summary: `170 passed in 66.52s (0:01:06)` (pytest-asyncio deprecation warning about `asyncio_default_fixture_loop_scope` also observed; no failures/errors).

## Overall result

| # | Command | Exit code | Key result |
|---|---------|-----------|------------|
| 1 | `sha256sum -c SHA256SUMS` (paper/artifact) | 0 | 54/54 OK |
| 2 | `python3 reproduce.py` (paper/artifact) | 0 | RESULT: PASS |
| 3 | `python3 scoring_verifier.py` (paper/artifact) | 0 | RESULT: PASS |
| 4 | `python3 hidden_vector_evaluator.py --demo` (paper/artifact) | 0 | passed=true, 10/10 vectors |
| 5 | pytest (7 test files) | 0 | 170 passed in 66.52s |

All executed commands returned exit code 0. No files in `<operator-local>/final-verify-98ae0199` were modified.
