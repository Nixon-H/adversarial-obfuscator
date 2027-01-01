# Agent Notes

## Verification commands

- Focused pytest runs should use the fast local pytest installation and a writable temp directory:
  `TMPDIR=/home/nixon/absmax-tmp /home/nixon/.local/bin/pytest -q <tests> --tb=short -p no:cacheprovider`
- The full test tree is large. Use bounded partitions instead of a single serial run:
  `TMPDIR=/home/nixon/absmax-tmp TEST_PARTITION_PYTEST_RUNNER=/home/nixon/absmax-runner/run_pytest.py python3 scripts/run_test_partitions.py --timeout 1800 --test-timeout 120 --out-dir <output-dir>`
- Correction 2026-12-01: the crypto-container partition rc=1 was root-caused to in-process loader exec forking pytest (see the fork-guard note below), NOT the x7 fixture timeout. After the harness fix the partition passes rc=0 through the runner with the canonical `--test-timeout 120` (236s). The earlier ~130s fixture-setup measurement was itself inflated by the fork-cascade machine load.
- `scripts/run_pytest.py` is the spawn-safe pytest entry point used by the partition runner. It is tracked test infrastructure; if a long-running environment loses the working-tree file, copy it to `/home/nixon/absmax-runner/run_pytest.py` outside the pytest temporary root and set `TEST_PARTITION_PYTEST_RUNNER` for multi-partition runs.

## ABSOLUTE MAXIMUM benchmark evidence

- Do not modify the authoritative benchmark artifacts under `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/`; benchmark validity depends on their fixed SHA-256 identities.
- Provider, timeout, harness, malformed-answer, and over-tool-limit records are invalid evidence, not resistance evidence.
- Kern, OpenCode Go, and TokenHarbor benchmark lanes are separate model lanes. The operator-directed primary lane is `opencode-go/deepseek-v4.1-flash` with cache-hit telemetry. The prior Kern lane is `kern/inkling-2-mini`; TokenHarbor fallback lanes are `tokenharbor/deepseek-v4.1-flash`, `tokenharbor/deepseek-v4.1-flash:free`, and `tokenharbor/deepseek-v4.1-flash-1017`. The operator explicitly authorised the non-`:free` DeepSeek lane for cache-aware continuation on 2026-11-26; record cache-hit telemetry but never prompts, completions, or credentials. The retired OpenCode/Hy4 lane is not part of new benchmark campaigns unless the operator explicitly re-authorises it. Do not substitute unauthorized models. Use exactly one benchmark runner or multi-lane resume watchdog at a time.
- Benchmark secrets and licence-derived keys must remain outside agent sandboxes and must be redacted from provider-bound traffic.
- Evidence redaction verification uses `python3 re-bench/tools/redact_benchmark_credentials.py` followed by `python3 re-bench/tools/scan_secret_redaction.py`; the scanner covers raw results, live copied workspaces, OpenCode state, historical invalid/smoke roots, copied OpenCode home, action-verification output, scratch evidence, and proxy operational logs across exact/JSON/base64/hex representations and should report `credential_hits=0`.

## Matrix-runner hazards (found 2026-12-25 during the B11 campaign; FIXED in repo tooling same day)

- FIXED: `run_profile_matrix.py`'s resume/skip logic looked for records under the *requested* model filename, but failover lanes write their record under the *serving* model name (`ai_bench.one` rebinds `model` mid-lane), so a full-matrix relaunch could not see failover completions and re-ran every completed lane — quota burn and evidence churn. B10 never hit this because its retries were surgical single-lane invocations. The fix lives in `ai_bench.find_valid_record_for_cell` (any-serving-model lookup keyed on the record's `requested_model`, shared by the matrix runner and both shard runners) and is regression-pinned in `tests/test_ai_benchmark_harness.py`. CAMPAIGN caveat: long-running campaigns execute from their own frozen worktrees (B11 runs from `b11-build-wt` at a pinned commit), which never pick up repo fixes mid-campaign — the B11 watcher therefore still uses its external reference implementation `b11_preserve_and_remaining.py`, which remains correct.
- HARD CONSTRAINT — never mix requested lanes that collapse onto the same serving model in one matrix root. Records and workspaces are filed under the *serving* model's name, so the requested lane `tokenharbor/deepseek-v4.1-flash:free` (which fails over to `-1017`) and a direct `-1017` lane share one storage namespace: their records would preserve-and-evict each other every pass in a ping-pong (verified by adversarial review 2026-12-25). Campaigns request `:free` only; `-1017` serves exclusively via the operator-encoded failover. If a future design needs both as distinct requested lanes, the filename/workspace scheme must first gain a requested-lane discriminator.
- FIXED: `ai_bench.one` wrote the result record to a fixed per-lane path and replaced the prior attempt's copied workspace in place, so retrying a lane DESTROYED the invalid attempt's record and workspace evidence. Cherry-picking-defense provenance depends on preserving invalid records (`*.invalid-<ordinal>-pass.json` convention) BEFORE any retry pass. The fix is `ai_bench.preserve_prior_evidence`: prior record + workspace move aside with matching ordinal suffixes (`.invalid-<ordinal>-pass` / `.superseded-<ordinal>` for valid re-runs) and the preserved record's evidence paths are rewritten, regression-pinned in `tests/test_ai_benchmark_harness.py`. The same frozen-worktree caveat applies to B11.

## Sparse-checkout staging footgun (bit twice 2026-12-31)

- This worktree uses sparse-checkout; a plain `git add <path>` for evidence paths outside
  the sparse patterns FAILS SILENTLY — the paths never stage, and the commit completes
  without them. Twice in one day integration commits omitted evidence files this way
  (scaling-pilot amendment-pass records repaired in 49bb06fc; beam-matrix scan artifacts
  repaired in f788c7db). For any evidence staging use `git add --sparse` and then verify
  `git diff --cached --name-only` actually lists the intended files before committing —
  count them against the source directory listing.

## Audit citation convention

- Audit documents that are explicitly dated snapshots (e.g. `audit/2026-11-*/`) are historical records: do not rewrite them to fix drift.
- For *current* documentation, cite code as repo-relative `path/to/file.py::symbol_name` (stable across edits) rather than bare `file.py:LINE`; line citations rot on the first edit above them and bare filenames do not resolve at all.
- Validate with `python3 scripts/verify/citation_check.py <doc.md>` — exit status is non-zero on broken citations, so it can gate CI for documents meant to stay current.

## Local environment caveat

- `/tmp` has been full on this host because of pre-existing data. Tests that hard-code `/tmp` can fail with `ENOSPC`; use pytest `tmp_path` in tests and `TMPDIR=/home/nixon/absmax-tmp` in commands.
- `/tmp` is also a SMALL tmpfs (a few hundred MB) on this host: anything writing large intermediates through `tempfile` defaults (llvmgen's `.ll`/`.s` assembly files reach hundreds of MB for full-size builds) must run with `TMPDIR=/home/nixon/absmax-tmp` or the failure is a misleading local `ENOSPC` artifact, not a product defect. Two investigation threads burned hours on exactly this confound before it was recognised.

## Commit message convention

- Do NOT add "Generated with ..." tool attribution lines or "Co-Authored-By:" agent trailers to commit messages. History was rewritten on 2026-11-27 to remove them project-wide at the owner's request; keep all future commits free of them.

## HARD RULE — no new CLI flags; protection is never optional (operator, 2026-12-06)

- NEVER add new CLI flags or switches. Protection features ship enabled at
  maximum, unconditionally. There is no opt-in and no opt-out for any
  security-relevant behavior: no `--trust-*`, `--no-*` weakening switches,
  no `--exclude-<shield>` dedicated flags, nothing that lets a build emit
  less than the maximum protection.
- Anything that reduces security must not exist as an option at all. If a
  behavior is dangerous, the fix is to not do it or to do it safely —
  never to gate it behind a flag. If a feature is worth having, it is on.
- This was enforced 2026-12-06 by removing every campaign-era flag:
  `--trust-launchers`, `--exclude-rea` + the three per-layer forms,
  `--section-split`/`--no-section-split`, `--stego`, `--keep-farm-repo`,
  `--non-interactive`, `--no-split-bootstrap`, `--no-anti-rea`,
  `--anti-rea`. Do not re-add them or anything like them.
  tests/test_loader_cli_flags.py and tests/test_regression_runner_lanes.py
  pin their absence.
- 2026-12-07 operator directive: the underlying features are gone too.
  The stego encoder/packaging is removed entirely (neither `--stego` nor
  `--package stego` exists). The trust-launcher feature is removed
  entirely -- it elevated to admin, installed a self-signed root cert
  into the user trust store, added a Defender exclusion path, and
  stripped the Gatekeeper quarantine attribute; nothing that weakens the
  end user's machine may exist in the product. The farm-repo retention
  escape hatch is removed; disposable farm repos delete unconditionally.
  tests/test_linefix_trust_launchers.py, tests/test_unified_flags.py,
  tests/test_regression_runner_lanes.py and tests/test_build_farm_network.py
  pin all of this.

## shadow_compiler config — consolidated single namespace (2026-12)

- The legacy three-namespace layout (`advanced_protection`/`phase2`/`phase2_extras`) was consolidated into one `advanced_protection` namespace with verbatim key spellings. The retired namespace keys must not come back; tests pin their absence.
- `shadow_config.py` (repo root) is the canonical resolution layer: master gate = `advanced_protection.enabled`; per-feature = union of the main features table and the nested `extras.features` table. Consumers must delegate via `_advanced_protection_enabled()`; do not reintroduce the raw chained `.get()` gate copy.
- `watermarking`/`vm` are deliberately ABSENT from the config, but NOT because the features are opt-in: VM dispatch is unconditional in every build since 2026-12-12 (operator decision: protection is not optional), delivered through the pipeline `vm_dispatch` lane (`NIXON_VM_DISPATCH`/seed-derived family), and `--watermark` is a parameterized operational input (it carries the per-build watermark message, so it cannot be a config boolean). Re-adding `vm`/`watermarking` to the config — or to the schema, which re-fills missing keys with default True — would instead arm the separate `vm_isa` compile stage / config-keyed watermark embedding through a second incoherent path. tests/test_config_resolution.py pins both the absence and the pipeline-merge answers.
- Legacy verbatim spellings (`mutating_isa`, `bitslicing`, `replay_poison`, `timing_traps`, `ledger_proof`, `tee`, `speculative_traps`, `transient_exec`, `crypto_cfg`, `port_entangle`) survive in the merged table but are inert: nothing reads them. Dropping them is a separate product decision, not a correctness issue.
- Dependency pin tests must be updated in the same commit as the pin bump (see py-solc-x 2.0.5/2.1.0 mismatch fixed in 7c9b0ef).

## Pre-push verification gate

- Before pushing, run `python3 scripts/verify/preflight.py` (`--quick` for the fast version). It exists because of a recurring failure pattern regression tests cannot catch: test-infrastructure drift (a test importing a module that does not exist), collection cascade (one bad import aborts collection of the whole 31k+ suite), and toolchain lint drift (CI compiles rust with warnings denied; local builds do not). The gate runs pytest collection integrity, ruff, and cargo check with `-D warnings` matching CI strictness in seconds-to-a-minute. Several commits in late November went red on master for exactly these classes while in-flight CI runs were being cancelled by rapid successive pushes.

## Structural naming convention — no vague ordinal or umbrella names

- The 2026-12 rename established descriptive structural names: pipeline stage modules are `scripts/stages/stageNN_<what-it-does>.py` with `stage_*` entry functions; verification reports live under `scripts/verify/` and the `--verify NAME` CLI namespace; the self-checker is `scripts/self_check/` (`SelfChecker`, `check_*` category methods); the independent reviewer is `scripts/independent_review/` (`IndependentReviewer`); claim scanning is `scripts/claim_verifier/`.
- Banned as structural names anywhere in code: `phase`/`phaseNN` module or directory names, a `phase2` config namespace, `audit`/`auditor` in module, directory, class, or function names. `tests/test_naming_convention.py` pins all of this — run it when adding modules.
- Legitimate exceptions: `sys.audit`/`sys.addaudithook` (Python stdlib APIs), PEP 578 audit-hook domain terminology in the hook-detection feature, audit *documents* (dated snapshots under `audit/`), and the English word in prose. The ban is on vague structural naming, not the security domain vocabulary.

## In-process loader exec must not run the fork-guard

- The emitted hybrid loader's bootstrap ends with the fork-guard invocation (`_NX_FORK_GUARD = _nx_fork_guard()`), which forks the calling process. Tests that `exec()` full loader text in-process to inspect wiring namespaces must neutralise that one line first (the established pattern: `.replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None")` on the compiled source). Un-neutralised in-process exec forks pytest itself: parent and child pytest generations continue the suite interleaved and die abruptly mid-file with exit 1 and no failure summary -- the CI linux-lane failure signature of 2026-12-01.
- The fork-guard's runtime behaviour is pinned by dedicated subprocess-based tests in `tests/test_memguard.py`; wiring tests only inspect namespaces. Loader text embedded in string literals for subprocess artifact execution must NOT be neutralised -- the guard is meant to run there.

## Shell-pipeline exit-status masking — preflight bypass hazard

- `python3 scripts/verify/preflight.py --quick 2>&1 | tail -1 && git commit ...` COMMITS EVEN WHEN PREFLIGHT FAILS: the pipeline exit status is `tail`'s (always 0), not preflight's. This masked a ruff failure into a commit on 2026-12-04 (caught and amended in-session). Use `set -o pipefail` first, or capture preflight output to a file and check it separately.
- Related build-infrastructure landmine fixed in 4af49110: the native pipeline's clang `-O3 -flto` compile+link step had `timeout=600`, but payload-scale links exceed 10 minutes on memory-constrained hosts — the timeout killed ld mid-write and the failure surfaced downstream as the misleading "no platform blob is a loadable object file" error. When a native build fails, read `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/<variant>/<target>/build.stderr.txt` BEFORE relaunching; the workspace object files (0-byte `lto-llvm-*.o` = link killed mid-write) corroborate the failure phase.
