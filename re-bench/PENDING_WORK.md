# Pending work tracker

## Artifact rebuild state (v5, 2026-11-29)

All three phone-validation artifacts were rebuilt from current master
(carries the hwid-lock fix, X2 AEAD migration, X3 ROP indirection, X4
watermark chain, X6 build-time .text polymorphism, and all audit fixes):

- absolute: sha16 39c0c47ab2157e20, 3,442,228 bytes
- maximum-local: sha16 28757b32baf11298, 2,658,932 bytes
- maximum-cloud: sha16 b9bd31b89aa13926, 726,107 bytes — FARMLESS
  SUBSTITUTE, see below. Smaller because the maximum-cloud package spec
  carries no stego layer (unlike maximum-local); structurally verified
  equivalent otherwise.

Verification applied to all three: manifest hash+size match, secrets
alignment, valid syntax, fresh runtime.licence, operator bundle present,
nx-hwid-lock-auth-v1 marker embedded, AEAD markers present, and an
execution smoke that launches the artifact, passes hwid+licence binding,
AEAD-decrypts, executes the native module, and reaches the
remote-approval gate (exit 79 "remote approval was not completed before
the timeout" is the CORRECT surfaced behavior with no phone approving —
everything verifiable without the physical phone passes).

maximum-cloud farmless substitution — CORRECTED DIAGNOSIS
(2026-11-29): the account is NOT hard-restricted. The echo probe on
Nixon-H/actions-probe-tmp eventually executed after a ~20-minute
queue (run 46190396263 completed success), and OSSF Scorecard /
Dependency Review / Lint jobs execute successfully on the real repo.
The observed behaviour is severe queue latency on a ~260-job matrix
under free-tier runner concurrency, compounded by self-inflicted
cancellations from rapid successive pushes (concurrency group with
cancel-in-progress: true). The original farm failure was jobs queueing
longer than the fixed 1800s polling deadline — now configurable via
the farm-wait deadline env override (default 5400s). A genuine farm
build of maximum-cloud is therefore feasible in principle. SUPERSEDED
2026-11-29: the genuine farm build has now RUN SUCCESSFULLY — see the
v6 section below; the maximum-cloud artifact is the genuine cross-OS
build, and the farmless substitute is archived. The farm only adds
Windows/macOS blobs; the Linux .so is
built locally in all cases, so the substitute is execution-identical
for Linux phone validation. OWNER ACTION: no support ticket needed
unless gate runs show pathological latency (jobs never starting for
hours on an empty queue).


## v6 artifact rebuild — 2026-11-29 (X7 AEAD + all audit fixes)

Rebuilt with current master: X7 unified-pipeline AEAD (core blobs now
ChaCha20-Poly1305, authenticate-before-decrypt, exit-6 tamper evidence),
nested-dict fix, reasoning-trap ordering fix, P1/P2 product fixes,
SystemExit loudness fix. maximum-cloud was initially FARMLESS and has
since been replaced by the genuine farm build (see below). Licence
sha256 matches recorded values per variant.

- `absolute`: sha256 `12949bdbe6608e7d…`, 3,363,681 bytes, smoke PASS (approval gate + mock-worker loopback through the X7 AEAD loader chain)
- `maximum-local`: sha256 `f189213cf105dc5e…`, 2,607,164 bytes, smoke PASS (approval gate + mock-worker loopback through the X7 AEAD loader chain)
- `maximum-cloud`: sha256 `77432dc145e56840…`, 2,699,653 bytes, smoke PASS — **GENUINE FARM BUILD** (2026-11-29, run 46255494967: windows-latest + ubuntu-22.04 + macos-latest all success; pipeline verified 3 per-artifact runner attestations, windows/darwin blobs embedded from farm, linux built locally). Smoke evidence: launcher reaches approval gate with no traceback; mock-worker loopback POSTs function=seal_hex, receives approval_pending, polls type=poll, exits 79 loud at the approval-timeout ceiling; no-remote-env control exits 79 in under a second with the loud NIXON_REMOTE_URL message. The size jump vs the farmless build is the embedded multi-OS native blobs.

v5 archived as artifact-v5-archive.py + dist-staging-v5-archive/ per variant.
The farmless v6 maximum-cloud is archived as artifact-v6farmless-archive.py +
dist-staging-v6farmless-archive/ (sha256 `c569886342d0ec6b…`, 730,788 bytes).
Rebuild driver with env reconstruction: /home/nixon/absmax-tmp/rebuild_v6.py;
genuine farm driver: /home/nixon/absmax-tmp/farm_v6_cloud.py.

Farm-build defects found and fixed en route (2026-11-29): run discovery in
trigger_and_wait was not workflow-pinned (stale push-triggered decoy runs in
the reused farm repo could read as matrix failures), the dispatch response
was discarded (silent 422s), failure conclusions rendered as "queued"
forever, and the C-transform validation probe on Windows used MinGW gcc
without -DMS_WIN64 — which rejects even untransformed Cython output because
CPython's pyconfig.h derives MS_WIN64/SIZEOF_VOID_P only inside the
_MSC_VER block. All fixed with regression tests; failure paths now dump
per-job/per-step evidence before the disposable repo is deleted.

## Open design decisions for the owner (2026-11-29)

1. LLM redteam lane fail posture — IMPLEMENTED 2026-11-29: lanes now
   report honest unavailability (lane/status: unavailable, reason:
   tool-missing or network-unreachable) instead of fabricating
   measurements; scoring counts only genuinely completed non-synthetic
   lanes. RESIDUAL owner decision: the LLM lane analyzes opts.payload
   (the original unobfuscated source) although its docstring describes
   recovering intent from obfuscated source — changing the measurement
   target changes semantics. See /home/nixon/absmax-tmp/cifix_notes.md.
2. X6 microjit in the unified pipeline: X6 applies to the classic
   encrypt.py ELF path only; the unified pipeline (which builds the
   phone artifacts) has no microjit wiring. Wiring it means applying
   the transform to embedded .so blobs pre-embedding — a feature
   project. X7 (AEAD for the unified pipeline) is COMPLETE and carried
   in the v6 artifacts; the X6 gap remains open.
3. strict-irgen representable subset: the native build compiles the
   fully-obfuscated output in strict mode, which cannot represent
   closures over non-literal locals or tuple-unpacking assignment
   targets. All algo templates now comply (json_parse rewritten
   2026-11-29 after the shadow-build CI lane caught it; contract test
   added). Whether irgen should grow tuple unpacking as a feature —
   user payloads using `a, b = f()` fail native builds today — is an
   owner decision; documented pre-existing limitation, not a regression.

## Waiting on the phone (plug in vivo V2338 USB when ready)

1. Artifact end-to-end validation ×3 — one biometric approval each:
   - `/home/nixon/absmax-scratch/cloudflare-remote-artifacts/launchers/run-absolute-maximum.sh`
   - `/home/nixon/absmax-scratch/cloudflare-remote-artifacts/launchers/run-local-maximum.sh`
   - `/home/nixon/absmax-scratch/cloudflare-remote-artifacts/launchers/run-cloud-maximum.sh`
   Wait ~20-30 s after launch, tap "Check for pending requests" on the
   matching worker tab, approve `seal_hex`. 15-minute window per request.
2. Push-notification test — reload one worker tab on the phone, ALLOW
   notification permission when Chrome asks, then close Chrome entirely and
   ask for a test probe: the phone should buzz within seconds.

## Closed 2026-11-27/28

- Genuine remote split end-to-end (direct client round trip approved on phone)
- NIXON_REMOTE_APPROVAL_MODE=required on all 3 workers (TOTP cannot bypass)
- Approval expiry 900s live; launcher client timeout aligned (850s)
- Passkeys enrolled ×3 workers; passkey+push+anomaly+security-headers deployed
- Fail-closed pipeline fix; commit-trailer history rewrite; farm repo deleted

## Analysis state (2026-11-28)

- Statistical repeat runner COMPLETED cleanly: 126 jobs, no missing variants
  (status: /home/nixon/absmax-scratch/profile-matrix-go-v12-status.json).
- 486 repeat-trial result files exist across 4 variants x 16 scenarios.
- REMAINING: score them with the harness evaluator (not heuristics):
  the evaluation schema lives in re-bench/tools/ai_bench.py; use the harness's
  own scoring path, then compare exploit rates per variant against the
  original-run verdict in deepseek_benchmark_aggregate.json. Until that runs,
  no statistical claim should be quoted.

## Operational decisions (2026-11-28)

- Cloudflare API token rotation: must be done in the Cloudflare dashboard
  (Tokens -> roll). API tokens cannot rotate themselves. Owner action;
  then replace /home/nixon/.config/cloudflare/api_token (0600).
- Provisioning secrets: KEEP the current arrangement — customer provisioning
  JSONs are mode-0600 owner-only on the operator machine, the launchers read
  them, and moving them into a system keyring adds no real protection on the
  same threat model (same machine compromise). Documented as accepted risk.
  The master provisioning files must never leave this machine.
- Loader error masking (exit 79): FIXED 2026-11-28 (commit: report real
  payload errors). Root cause was different from the note above: non-ImportError
  payload exceptions inside exec_module were swallowed as a None verdict, so
  the fatal misfired on any mid-run payload failure. Now the real exception is
  recorded and surfaced ("payload started but failed inside the native module:
  <error>"), and module-name retry stops after a mid-run failure. Validated
  end-to-end on the v4 absolute artifact. Regression test:
  tests/test_payload_error_reporting.py.
- External signing: scoped as future work — obfuscator/authenticode.py and
  authenticode_verify.py exist; the open question is whether to sign the
  native .so/.pyd blobs embedded in artifacts (self-signed vs CA) and how
  verification integrates with the loader. Needs owner direction before
  implementation.


## Status update 2026-11-28 (this session)

- Benchmark repeat analysis: DONE — see
  re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark_profile_matrix_go-v12/REPEAT_ANALYSIS.md
  Headline: 0/165 valid non-source-assisted exploits across all 6 variants;
  source-assisted-static positives are control positives by design.
  Coverage gap noted: legitimate-runtime-secrets / runtime-secrets-withheld
  not in the repeat matrix — prioritize those in any future round.
- v4 artifact rebuilds (fixed loader + approval progress notice embedded):
  absolute DONE + validated; maximum-local/maximum-cloud rebuilding.
  PHONE validation should use the v4 artifacts once all three are built.
- Loader UX progress notice + approval-page empty-state text: committed.
  NOTE: workers still need a redeploy for the page-text fix to go live;
  the push/anomaly/security-header deployment predates it.

## HWID-lock crypto upgrade — artifact rebuild required (2026-11-28)

The hwid-lock scheme was cryptographically weak (unkeyed sha256 tag — one
known plaintext exposed the keystream and enabled offline pack forgery).
Fixed with keyed HMAC-SHA256 encrypt-then-MAC in both `obfuscator/hwid_lock.py`
and the embedded loader verifier. The v4 validation artifacts were built with
the OLD scheme — they still self-consistently unlock, but they carry the weak
construction. Rebuild all three variants before phone validation so the
validated artifacts are the strong-scheme ones.

## Strengthening phase landed — rebuild rationale now threefold (2026-11-28)

Since the hwid-lock note above, the X-series landed on master:
- X2: artifact encryption migrated to AEAD (ChaCha20-Poly1305,
  authenticate-before-decrypt) — pre-migration artifacts are legacy-grade
  ciphertext regardless of the hwid-lock scheme.
- X3/X4: ROP indirection dispersion and the CFG-chain watermark channel are
  now ON BY DEFAULT in their build paths — a rebuild picks them up free.
- X6 (in progress): build-time polymorphic .text rewriting wired into the
  encrypt path — when it lands, artifacts gain per-build machine-code
  diversity.
Recommendation: wait for X6, then rebuild all three variants once, so the
phone-validated artifacts carry every fix and every strengthening feature in
a single validation pass.

## Security-gate baseline establishment procedure (not yet done)

The gate machinery now fails closed honestly (UNEVALUATED without baseline).
To establish config/security_gate_baseline.json: run a full measured build
with --security-gates enabled, then scripts/security_regression with
--update-baseline. Do this after the v6 phone-validation pass so the
baseline reflects final artifact measurements. Until then gates correctly
report UNEVALUATED + has_blockers.
