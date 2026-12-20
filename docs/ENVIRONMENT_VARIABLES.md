# Environment variables

Complete operator-facing catalog of `NIXON_*` environment variables, generated
from usage-site evidence (2026-12-02, extended 2026-12-20). Every entry is either verified against
its read site or explicitly marked — nothing here is guessed.

**client** = set in the operator's shell/environment where the obfuscator runs.
**worker** = Cloudflare Worker environment binding, set on the worker deployment (not the operator shell). 
**internal** = test/benchmark harness control; not part of the operator contract.

| variable | class | purpose |
|---|---|---|
| `NIXON_AI_TOOL_COST` | internal | AI-tool cost per benchmark run used by `scripts/benchmark/hybrid_bench.py` (research/benchmark accounting only; not a product control) |
| `NIXON_ALLOW_DEP_DRIFT` | client | escape hatch permitting builds despite dependency-version drift from the lockfile — weakenings are loud; prefer fixing the environment |
| `NIXON_ALLOW_SKIP` | client | CI/test-only escape hatch: emitted runtime gates open only when BOTH this AND NIXON_CI (or NIXON_ALLOW_SKIP pair) are set — prod artifacts hold the gate with SKIP alone. Never set on production machines |
| `NIXON_ANALYST_COST` | internal | Analyst-hour cost used by `scripts/benchmark/hybrid_bench.py` (research/benchmark accounting only; not a product control) |
| `NIXON_ARTEFACT_SIGN_KEY` | client | hex key for signing the protected artifact's provenance block at build time |
| `NIXON_ARTEFACT_SIGN_PUBKEY` | client | public key exported by the init wizard for the artifact signing identity (safe to publish/pin; not the release pin) |
| `NIXON_ARTIFACT_KEY_HEX` | client | hex form of the artifact encryption/signing key where the pipeline accepts direct key material |
| `NIXON_ARTIFACT_TTL` | client | Artefact sidecar TTL in seconds (default 30 days; 0 means no expiry) |
| `NIXON_ASCII_IDS` | client | forces ASCII-only identifiers in generated code — read at build time, deliberately scoped rather than process-global because env leakage measured 2026-11-20 |
| `NIXON_AUDIT_TIMING` | client | arms timing measurement inside the audit-hook detector payload (embedded in artifact; set at build time) |
| `NIXON_AUTHENTICODE_CERT` | client | path to the Authenticode signing certificate for Windows artifact signing |
| `NIXON_AUTHENTICODE_KEY` | client | path to the Authenticode signing private key |
| `NIXON_AUTHENTICODE_PASS` | client | password for the Authenticode key when encrypted |
| `NIXON_BUILD_ID` | client | Build identity recorded in the build manifest and used in derivation domains |
| `NIXON_BUILD_LOG_DIR` | client | Directory for untruncated failed-command logs (`failed-cmd-<pid>-<stream>.log`) written when a build stage subprocess fails; default is the stage working directory |
| `NIXON_BUILD_MANIFEST_KEY` | client | key seed for signing build manifests at build time |
| `NIXON_BUILD_MANIFEST_PUBKEY` | client | public key used to verify signed build manifests at retrieval |
| `NIXON_CI` | client | marks the CI environment; paired with NIXON_ALLOW_SKIP it permits runtime-gate bypasses that production artifacts refuse |
| `NIXON_DEPLOY_ALLOW_CHAIN_MISMATCH` | client | Opt-in `1` to proceed with licence-contract deployment when the RPC chain id does not match the expected deployment chain |
| `NIXON_DEPLOY_CHAIN` | client | Target chain name/identity for on-chain licence deployment (e.g. polygon, base, arbitrum, ethereum); never embedded in the artefact |
| `NIXON_DEPLOY_KEY` | client | Deployment wallet private key for on-chain licence deployment; environment-only, unset after deployment, never embedded |
| `NIXON_DEPLOY_OWNER` | client | Deployment wallet/customer owner address receiving the deployed licence token |
| `NIXON_DEPLOY_RPC` | client | RPC URL used for on-chain licence deployment (optional; preset RPC default) |
| `NIXON_DRIVER_CHECK` | client | arms the driver blocklist check in emitted artifacts |
| `NIXON_DUMP_RAW` | client | diagnostic: dump raw intermediate build artifacts (plaintext-adjacent — never enable outside analysis) |
| `NIXON_ED25519_PRIVATE_KEY_HEX` | client | Signing key for the signed build manifest (CI secret; never ship beside the artefact) |
| `NIXON_FARM_ID` | client | farm/builder identity tag recorded in the build manifest — identifies which farm member produced a binary |
| `NIXON_FARM_REPO_PUBLIC` | client | makes farm-created repositories public when 1 — default private |
| `NIXON_FARM_WAIT_DEADLINE` | client | seconds to wait for farm builds before giving up (default 5400) |
| `NIXON_KERNEL_FAST_DEBUG` | client | kernel fast-path diagnostic output control |
| `NIXON_KOD` | client | arms kill-on-debug behavior for VM-classified payloads (embedded in artifact at build time) |
| `NIXON_LADDER_DEBUG` | client | kill-ladder diagnostic verbosity inside artifacts |
| `NIXON_LICENCE` | client | path/name of the licence file the artifact or build consults |
| `NIXON_LICENCE_PRIVATE_KEY` | client | licence signing private key — operator-side licence issuance |
| `NIXON_LICENCE_PUBLIC_KEY` | client | licence verification public key embedded in artifacts |
| `NIXON_LLVM_SEED` | client | Pins the llvmgen pass-selection RNG for replaying a CI failure; normally set automatically from the build seed |
| `NIXON_LOG_REDIRECT` | client | build-log redirection control (default 1=redirect to build.log; 0 keeps console output — used by the CI harness) |
| `NIXON_MANIFEST_VALID_DAYS` | client | Build-manifest validity bound in days (default 180, hard-capped at 366); `valid_until` is inside the signed body |
| `NIXON_MEM_REPORT` | client | sensitive-memory diagnostic report control — which mlock/wipe operations the kernel accepted |
| `NIXON_MSVC_LOAD_CONFIG` | client | use MSVC load-config hardening path when building Windows native components |
| `NIXON_NATIVE_CC` | client | compiler selection override for native builds (gcc/clang preference) |
| `NIXON_PATH_MARKER` | client | runtime path-canary marker consulted by the artifact integrity layer |
| `NIXON_PROOF_HMAC_KEY` | client | HMAC key for the artefact proof channel |
| `NIXON_RELEASE_PIN` | client | Independent operator release secret: exactly 32 random bytes as 64 hex characters. Supplied at build time to embed `sha256(pin)` and (F-1 stage 3) the pin-mask binding, and at run time to satisfy the commitment gate and enter payload key derivation. Only the commitment and binding fact ship in the artefact, never the pin value; short, whitespace-padded, or malformed values are refused |
| `NIXON_PROVENANCE_PUBKEY` | client | Backwards-compatible run-time alias for `NIXON_RELEASE_PIN` on older artefacts; consulted only when `NIXON_RELEASE_PIN` is unset. New builds and operators should use `NIXON_RELEASE_PIN` |
| `NIXON_REMOTE_ALLOW_SHARED` | worker | explicit opt-in to legacy shared-secret mode — NOT recommended; customer-bound mode is the supported deployment |
| `NIXON_REMOTE_ANOMALY` | worker | approval-time anomaly detection master switch (1=on default, 0=off); emits warning signals (novel-function, high-velocity) on the approval page — never blocks execution |
| `NIXON_REMOTE_ANOMALY_MAX_APPROVALS` | worker | high-velocity anomaly threshold: approvals within the sliding window that trigger the warning (default 5) |
| `NIXON_REMOTE_ANOMALY_WINDOW_SECONDS` | worker | sliding-window length for the high-velocity anomaly signal (default 600) |
| `NIXON_REMOTE_APPROVAL_EXPIRY_SECONDS` | worker | how long a pending approval request stays valid server-side (default 120); the client-side wait bound NIXON_REMOTE_APPROVAL_TIMEOUT should exceed this |
| `NIXON_REMOTE_APPROVAL_MODE` | worker | passkey approval policy: enrolled (default, approve once a key exists) / required (fail closed until every customer enrols) / off (typed TOTP only) |
| `NIXON_REMOTE_APPROVAL_TIMEOUT` | client | seconds the client waits for phone approval before failing closed (default 150 — must exceed the server expiry) |
| `NIXON_REMOTE_AUTH_FAILURE_LIMIT_PER_MINUTE` | worker | authentication-failure velocity limit before throttling — brute-force protection on the worker |
| `NIXON_REMOTE_CUSTOMER_ID` | client | customer identity for remote-execution calls — binds keys, quotas and approvals to this customer |
| `NIXON_REMOTE_DISABLED_CUSTOMERS` | worker | comma-separated customer ids administratively disabled — kill switch per customer |
| `NIXON_REMOTE_MASTER_SECRET` | worker | master secret enabling customer-bound mode: per-customer keys are derived instead of one shared secret; recommended for all new deployments |
| `NIXON_REMOTE_MAX_PENDING` | worker | maximum simultaneous pending approval requests held per customer (default 8) |
| `NIXON_REMOTE_QUOTA_PER_DAY` | worker | per-customer remote-call daily quota |
| `NIXON_REMOTE_RATE_LIMIT_PER_MINUTE` | worker | per-customer remote-call rate limit (requests/minute) |
| `NIXON_REMOTE_RP_ID` | worker | WebAuthn relying-party id override; default derives from the request Host header — set when the worker is behind a custom domain |
| `NIXON_REMOTE_SECRET` | client | shared 64-hex HMAC secret for remote-exec authentication (customer-bound mode: derived per-customer secret) |
| `NIXON_REMOTE_TOTP` | client | the typed TOTP code presented for remote-exec authentication |
| `NIXON_REMOTE_TOTP2_SECRET` | worker | shared secondary TOTP seed — legacy shared-secret mode only |
| `NIXON_REMOTE_TOTP_PAIR_MAX_USES` | worker | how many times one paired TOTP presentation may be replayed before rejection (default 1 — single-use) |
| `NIXON_REMOTE_TOTP_PROMPT` | client | opt-in interactive TOTP prompt on the client for remote calls |
| `NIXON_REMOTE_TOTP_SECONDARY` | client | secondary TOTP code when dual-seed verification is configured |
| `NIXON_REMOTE_TOTP_SECRET` | worker | shared primary TOTP seed — legacy shared-secret compatibility mode only; customer-bound mode (NIXON_REMOTE_MASTER_SECRET) does not use it |
| `NIXON_REMOTE_TOTP_WITH_APPROVAL` | worker | defense-in-depth: require BOTH typed TOTP and passkey approval instead of either (set 1) |
| `NIXON_REMOTE_UNLOCK_ENROLL` | client | Remote-unlock enrolment artifact/value consumed by the remote-unlock path |
| `NIXON_REMOTE_UNLOCK_TRANSPORT` | client | Remote-unlock transport selection/value consumed together with `NIXON_REMOTE_UNLOCK_ENROLL` |
| `NIXON_REMOTE_URL` | client | the remote-execution worker endpoint URL |
| `NIXON_REPRODUCIBLE` | client | reproducible-build mode: deterministic timestamps/paths in output artifacts |
| `NIXON_REQUIRE_CFG` | client | require control-flow-guard checks on PE artifacts — verification hardening |
| `NIXON_REQUIRE_DEP_LOCK` | client | makes dependency-lock drift fatal instead of a warning — recommended for reproducible release builds |
| `NIXON_REQUIRE_HYBRID` | client | When `1`, the build refuses to ship a non-hybrid fallback artefact |
| `NIXON_REQUIRE_PACK_V2` | client | refuses artifacts not using the v2 sectioned pack format |
| `NIXON_REQUIRE_PROVENANCE` | client | refuses unsigned/unprovenanced binaries at retrieval — enforces the attestation requirement |
| `NIXON_SIGN_KEY` | client | alternate signing-key variable consulted alongside NIXON_ARTEFACT_SIGN_KEY |
| `NIXON_SOURCE_COMMIT` | client | override for the source-commit identity recorded in manifests — normally auto-detected from git |
| `NIXON_TIMING_BENCHMARK_PAYLOAD_2024` | internal | benchmark fixture control — timing-harness calibration constant, not operator-facing |
| `NIXON_TOR_PROXY` | client | SOCKS proxy address for tor-routed network calls |
| `NIXON_TRACEBACKS` | client | traceback visibility in artifacts (default suppressed; 1 keeps them for debugging) |
| `NIXON_UPX_SHA256` | client | pinned sha256 of the UPX binary the build is allowed to use — supply-chain pin |
| `NIXON_VAPID_PRIVATE` | worker | VAPID private key for Web Push notifications to enrolled phones |
| `NIXON_VAPID_PUBLIC` | worker | VAPID public key paired with NIXON_VAPID_PRIVATE — sent to the push service |
| `NIXON_VAPID_SUBJECT` | worker | VAPID subject contact (mailto: or https: URI) required by push services |
| `NIXON_VERIFY_SKIP_VERSION_CHECK` | client | skips the artifact interpreter-version verification gate — CI/test lane control; production runs verify |
| `NIXON_VM_DISPATCH` | client | VM-dispatch compilation opt-in selector |
| `NIXON_WATERMARK_SECRET_HEX` | client | Distribution-watermark embedding secret (hex); without it the secret is HKDF-derived from `NIXON_ED25519_PRIVATE_KEY_HEX`, and with neither the watermark is labelled build-validation-only |
| `NIXON_WEB3_PRIVATE_KEY` | client | Web3 deployer key for on-chain licence contract deployment; build-time only |
## Not yet documented

These vars exist and are read, but their behavior has not yet been written up
to the accuracy standard of this document — treat as internal until verified:


## Constants that are NOT environment variables

These names match the `NIXON_*` pattern but are embedded artifact constants or
globals — included here so greps do not mislead:

- `NIXON_ENC` — magic byte constant embedded in encrypted sections — not an environment variable
- `NIXON_HEADER` — artifact header constant — not an environment variable
- `NIXON_LAST_TRANSFORMS` — embedded artifact global recording the transform list — internal bookkeeping, not an environment variable
- `NIXON_LICENSES` — embedded license-record constant inside artifacts — not an environment variable
- `NIXON_PROTECTED` — protected-artifact marker constant — not an environment variable