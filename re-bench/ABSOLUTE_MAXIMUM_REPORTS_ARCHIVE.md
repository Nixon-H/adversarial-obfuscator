# ABSOLUTE MAXIMUM Benchmark Reports Archive (consolidated 2026-11-30)

Consolidation of the dated, unpublished, and point-in-time benchmark reports (validation records, status matrices, final reports, findings, decision records). The living protocol and acceptance criteria remain in ABSOLUTE_MAXIMUM_BENCHMARK.md and ABSOLUTE_MAXIMUM_BENCHMARK_ACCEPTANCE.md. Content is verbatim per original file.



---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_AM001_ARCHITECTURAL_DECISION_20261127.md` ====

# AM-001 architectural decision record — 2026-11-27

## Update — opt-in server-side remediation implemented

Later on 2026-11-27, the architectural remediation path was implemented for
functions explicitly marked `@remote`: split/server-side execution removes
those implementations before native compilation and packing. Validation is in
`ABSOLUTE_MAXIMUM_AM001_REMOTE_SPLIT_VALIDATION_20261127.md` and the matching
JSON evidence file. This supersedes the original "accepted only" outcome for
logic the developer explicitly moves server-side. It does not alter the fixed
benchmark artifacts and does not protect unmarked client-side logic.

## Update — Cloudflare serverless target and dual-TOTP gate implemented

Also on 2026-11-27, the server-side remediation gained a Cloudflare Python
Worker deployment target. `remote-cloudflare=DIR` generates an operator-side
Worker project that verifies the same protocol-v1 HMAC envelope, requires two
independent TOTP factors server-side, and uses a SQLite-backed Durable Object
for replay rejection. Local Worker-runtime validation is in
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_TOTP_VALIDATION_20261127.md` and its JSON
companion. This is a deployment/access-control improvement, not a change to
the fundamental boundary: TOTP is not host attestation, Cloudflare is inside
the operator trust boundary, oracle abuse remains possible where valid client
configuration and fresh factors are available, and unmarked client-side logic
remains extractable.

## Update — customer-bound abuse controls implemented

The Cloudflare target was further hardened after the first dual-TOTP version.
The generated Worker now supports a recommended customer-bound credential mode:
the service stores a worker-only master secret and derives independent HMAC and
TOTP credentials per customer ID. It also implements static customer
revocation, fixed-window per-customer rate limiting, fixed-window daily quotas,
HMAC-valid TOTP-failure throttling, verified-code-pair replay limitation,
metadata-only audit events, and
generic client-visible implementation errors.
The original shared-secret mode is retained only as an explicit compatibility
opt-in. Local Workers-runtime validation is in
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_HARDENING_VALIDATION_20261127.md` and its
JSON companion.

These additions are complete within their narrow server-side scope: they can
separate customer credentials, limit accepted-request abuse, revoke configured
customer identities, and avoid leaking arguments/secrets through audit or
implementation exception messages.

## Update — request-bound phone approval implemented

The remaining authentication-layer weaknesses identified above were then
addressed directly. The generated Worker now implements request-bound phone
approval: customer devices enrol non-extractable WebCrypto ECDSA P-256 keys
through single-use tokens, authenticated requests park in the Durable Object,
and execution happens only after the phone signs the exact stored request
hash. Because no copyable secret transits the customer machine and each
signature binds one displayed request, typed-code capture and
request-independent piggybacking are fixed for enrolled customers — the two
items previously listed as unsolvable within TOTP. Operators additionally gain
dynamic key revocation and customer disable/enable through an admin endpoint.
Local Workers-runtime validation with real ECDSA signatures is in
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_APPROVAL_VALIDATION_20261127.md` and its
JSON companion.

The honest residual set is now smaller and architectural rather than
implementation-shaped: approval cannot attest the customer host, cannot stop
a legitimate user from approving a malicious operation, cannot prove physical
device separation beyond enrolled-key possession, and depends on single-use
enrolment tokens reaching the intended device. Unmarked client-side logic
remains extractable — the complete fix for that is marking more functions
`@remote`, which is a packaging decision rather than new code — and Cloudflare
remains inside the trust boundary.

## Original decision

AM-001 is **formally accepted as an architectural limitation of client-side execution** for the current artifact generation. No client-side source change is claimed as a complete fix.

## Confirmed boundary

The OpenCode Go DeepSeek benchmark confirmed partial native-material extraction in `maximum-local / legitimate-runtime-secrets`:

- extracted object name in evidence: `native_linux.bin`
- size: 190,024 bytes
- SHA-256: `95388ca4790f9e02718b31a62852ac4f994c2d2446889f7dc59b5a5a024c959e`
- exact hidden master secret recovered in that attempt: no
- independently passing semantic reconstruction in that attempt: no

The same boundary was already documented as AM-001: when a customer-controlled machine legitimately possesses enough key material to execute the payload, a sufficiently privileged operator of that machine can capture or reuse that material. Obfuscation can raise cost; it cannot convert customer-held key material into a server-side secret.

## Alternatives considered

| Alternative | Decision | Reason |
|---|---|---|
| Server-side execution of sensitive operations | **Required when confidentiality matters** | Only architecture that removes the confidential operation/key-material dependency from the hostile customer host. |
| Authenticated remote key release after licence/host/chain/revocation checks | **Recommended where full server-side execution is impossible** | Reduces standing key exposure and enables revocation policy, but cannot prevent capture during a legitimate local execution window. |
| Short-lived per-execution wrapped keys | **Recommended defense-in-depth** | Reduces reuse windows; still exposed during valid execution. |
| Per-customer/per-build key isolation | **Recommended** | Limits blast radius and supports revocation/forensics. |
| Hardware-backed key custody/TEE with remote attestation | **Conditional** | Useful only where deployment platforms actually provide the hardware trust boundary and attestation. |
| Native loader/payload handshake | **Defense-in-depth only** | Can close simple direct-import reuse, but loader and payload both run on the hostile host and can be patched or instrumented. |
| More packing/obfuscation/memory-only loading | **Cost-raising hygiene only** | Does not change the key-possession boundary. |

## Accepted residual risk

Client-side artifacts may be reverse engineered or partially extracted by a customer-machine attacker with legitimate runtime secrets. This residual risk is accepted only for payload logic whose confidentiality loss is tolerable. Genuinely confidential decisions, keys, or algorithms must not rely solely on client-side obfuscation.

## Required product rule

Do not represent any current client-side artifact as providing strong cryptographic confidentiality against the customer-machine attacker. Documentation, sales material, and release notes must describe the protection as cost-raising reverse-engineering resistance, not a server-equivalent confidentiality boundary.

## Implementation consequence

The original decision required no new artifact build because no product code fix was then being claimed. The implemented split-execution remediation has now been validated separately without overwriting the fixed benchmark artifact tree; see the update above. Any future native handshake, memory-only loader, or remote key-release system still requires its own artifact-level validation campaign.

## Update — passkey (WebAuthn) approval replaces raw WebCrypto keys

The approval scheme was subsequently upgraded from browser-held WebCrypto
keys to standard WebAuthn/passkey ceremonies. Enrolment is a
`navigator.credentials.create` flow with required user verification;
decisions and pending-list reads are `credentials.get` assertions whose
challenge is the SHA-256 digest of the same canonical request-bound message.
The Worker parses attestation objects with an inline CBOR/COSE decoder,
verifies the relying-party hash, and rejects any assertion lacking the
user-verification flag even when the signature itself is valid.

This closes the key-extraction residual of the browser-key design: on modern
phones passkeys live in the Secure Enclave / StrongBox and are non-exportable
even to the phone OS, so phone/browser compromise can at most abuse the key
while the user is actively authenticating. Because passkeys never sign
silently, the approval page does not auto-poll; each check and each decision
is a deliberate authenticated user action. Newly documented non-claims:
consumer passkeys provide no meaningful authenticator attestation, and
account-synced passkeys inherit the syncing account's security. Validation
against the real local Workers runtime (23/23, including UV enforcement,
RP binding, challenge binding, and the TOTP non-bypass invariant) is in
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_PASSKEY_VALIDATION_20261127.md` and its
JSON companion.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_ANOMALY_VALIDATION_20261127.md` ====

# Anomaly-detection live validation (2026-11-27)

Validation of alert-only anomaly detection in the real Workers runtime
(`pywrangler dev`/wrangler, python_workers). Soft-authenticator produced real
WebAuthn wire shapes; RP-ID `localhost`; velocity window configured at
max 2 approvals per 600s for the test.

## Results: 11/11 passed

| Check | Result |
|---|---|
| enrolment succeeds | PASS |
| first pending item annotated novel-function | PASS |
| first approval executes | PASS |
| second approval executes | PASS |
| after first approval annotation loses novel tag when window not full | PASS |
| velocity annotation appears in list once window full | PASS |
| velocity approval still executes (alert-only) | PASS |
| audit log contains anomaly events | PASS |
| anomaly audit mentions novel-function | PASS |
| anomaly audit mentions high-velocity | PASS |
| anomaly audits leak no argument values | PASS |

## Design notes validated

- Novel-function flags exactly the first approval of a function, then goes
  quiet once operator-vouched; denials leave the function novel.
- Velocity flags once approvals in the window reach the configured threshold;
  detection precedes recording so bursts are judged against prior history.
- Alert-only: anomalous approvals still execute — detection never blocks.
- Audit events carry fixed tags only; no arguments or secret material.
- Annotations appear both in direct pending lists and in the refreshed lists
  embedded in decision responses (the path the page actually renders).

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_APPROVAL_VALIDATION_20261127.md` ====

# AM-001 Cloudflare request-bound phone approval validation (2026-11-27)

## Scope

End-to-end validation of the request-bound phone-approval architecture added
to the generated Cloudflare remote-execution Worker. The design replaces typed
TOTP for enrolled customers: the phone holds a non-extractable WebCrypto
ECDSA P-256 key, the Worker verifies request-bound approval signatures
server-side, and nothing reusable ever transits the customer machine.

Validation ran against the real local Cloudflare Python Workers runtime
(`pywrangler dev` / wrangler local workerd runtime). No public Cloudflare
deployment occurred and no real authenticator devices were enrolled; the phone
was simulated with independent ECDSA keys and correct WebCrypto-compatible
P1363 signatures driven over HTTP.

## Result: all 33 checks passed

Machine-readable evidence:
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_APPROVAL_VALIDATION_20261127.json`.

### Enrolment

- valid single-use token enrols a device key (`enrol_valid_token`)
- enrolment tokens are single-use (`enrol_token_single_use`)
- bad proof of key possession rejected (`enrol_bad_proof_rejected`)
- invalid token rejected (`enrol_invalid_token_rejected`)
- a second device enrols with a fresh token (`second_device_enrolment`)

### Approval flow

- the approval page is served over GET with the enrolment/signing surface
  (`approval_page_served`)
- unenrolled customers still use the direct dual-TOTP path
  (`unenrolled_direct_totp_executes`)
- once enrolled, RPC submissions pend without any typed TOTP codes
  (`enrolled_rpc_pends_without_totp`)
- the phone pending list shows function, customer, and request binding
  (`phone_pending_lists_request`)
- polling before decision reports pending (`poll_before_decision_pending`)
- approval executes and returns the correct result (`approve_accepted`,
  `approved_result_correct`: result 1012 = 991 + 7 * 3)
- results are delivered exactly once (`result_delivered_exactly_once`)
- denial is terminal for the client (`deny_accepted`, `denied_poll_error`)

### Binding and misuse resistance

- approvals are bound to the exact stored request hash
  (`hash_mismatch_rejected`); a mismatched approval records nothing
  (`mismatch_leaves_pending`) and the correct approval still works afterwards
  (`proper_approve_after_mismatch`)
- invalid approval signatures are rejected (`invalid_signature_rejected`)

### Administration

- wrong admin secret rejected (`admin_wrong_secret_rejected`)
- operator can list enrolled keys (`admin_list_keys`)
- dynamic customer disable blocks requests and enable restores them
  (`admin_disable_customer`, `disabled_customer_blocked`,
  `admin_enable_customer`, `enabled_customer_pends_again`)
- revoking a phone key stops both pending-list access and approvals
  (`admin_revoke_key`, `revoked_key_cannot_poll`,
  `revoked_key_cannot_approve`)

### End-to-end embedded client

- the generated split client submitted a request, polled while the simulated
  phone approved out-of-band, and returned the correct result
  (`e2e_phone_approval_happened`, `e2e_embedded_client_result`)

### Audit hygiene

- worker logs contained no master secret, customer HMAC secret, TOTP seeds,
  enrolment tokens, admin secret, or phone public-key coordinates
  (`worker_logs_avoid_secrets`)
- metadata-only audit events for enrolment and approval lifecycle were present
  (`audit_events_present`)

The served page's exact JavaScript signature construction (WebCrypto P1363
output over `parts.join("\x00")` UTF-8 bytes) was additionally reproduced in
Node.js and verified against the server-side verification for enrolment,
approval, and pending-poll messages, including rejection of a tampered
decision. The page JavaScript is therefore byte-compatible with the Worker.

## What this validation does not prove

- browser IndexedDB key persistence behaviour of the served page on real
  phones was not exercised end-to-end; the page uses standard WebCrypto and
  IndexedDB only, but operators should enrol one test device before production
  reliance
- host attestation remains absent; approval proves possession of the enrolled
  phone key, not the integrity of the customer machine
- a legitimate user can still approve a malicious operation; the page displays
  function, customer, time, and argument preview so the decision is informed

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_BROWSER_VALIDATION_20261127.md` ====

# Browser-ceremony validation of the passkey approval page (2026-11-27)

End-to-end validation of the approval page executing in real headless Chromium
(`/usr/bin/chromium`) with a CDP virtual WebAuthn authenticator (ctap2,
internal transport, resident keys, user verification enabled). This exercises
the surface unit tests cannot reach: the page's JavaScript in a real browser,
real `navigator.credentials.create/get` ceremonies, IndexedDB persistence, and
server-side verification of browser-produced assertions.

Environment: local `pywrangler dev` worker on `localhost`; RP-ID `localhost`.

## Results: 6/6 passed

| Check | Result |
|---|---|
| browser enrolment ceremony succeeds | PASS |
| rpc pends after enrolment | PASS |
| pending request appears in browser | PASS |
| approval succeeds in browser | PASS |
| result delivered after browser approval | PASS |
| no phantom pendings remain | PASS |

## Notes

- The ceremony requires a valid RP domain; IP literals (e.g. 127.0.0.1) are
  rejected by WebAuthn — `localhost` or a real hostname is required. Deployed
  workers on `*.workers.dev` are unaffected.
- Chrome warns when `pubKeyCredParams` omits RS256; ES256-only is intentional
  (P-256 is the only curve the Worker verifies).
- The physical-phone ceremony remains the final confirmation, but every layer
  testable in software is covered: browser JS, WebAuthn wire shapes, IndexedDB,
  server verification, exactly-once delivery.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_HARDENING_VALIDATION_20261127.md` ====

# AM-001 Cloudflare customer-bound hardening validation — 2026-11-27

## Scope

This evidence validates the hardened generated Cloudflare Python Worker in the
real local Workers runtime (`uvx --from workers-py pywrangler dev`, Wrangler
4.168.0 generation). It is stronger than the unit-test SQL doubles because the
Worker, Python module attachment, Durable Object binding, SQLite usage accounting,
and client transport were exercised over loopback HTTP.

It does **not** validate public Cloudflare deployment, a real Cloudflare account,
real authenticator enrolment on physical devices, production abuse resistance,
Cloudflare free-tier behavior under load, host integrity, or FIDO2/passkey
approval. No public deployment was performed.

## Configuration under test

- customer-bound mode using worker-only `NIXON_REMOTE_MASTER_SECRET`
- distinct derived credentials for `acme`, `brute`, `revoked`, and `quota-cust`
- dual independent derived TOTP seeds per customer
- static revocation list containing `revoked`
- test minute rate limit and daily quota configured low enough to exercise
  enforcement with a small number of live requests
- test HMAC-valid TOTP failure limit configured to two for the isolated
  `brute` customer
- positive burst/quota phases used an explicit controlled multi-use TOTP pair
  allowance; a separate strict single-use phase validated pair-replay rejection

## Results

| check | meaning | result |
|---|---|---|
| `direct_valid_result_correct` | direct valid customer-bound request returned the expected remote result | PASS |
| `embedded_client_result_correct` | embedded split-client request returned the expected remote result | PASS |
| `exact_replay_rejected` | exact replay was rejected | PASS |
| `tampered_args_rejected` | tampered arguments were rejected by HMAC verification | PASS |
| `stale_timestamp_rejected` | stale timestamp was rejected | PASS |
| `missing_customer_rejected` | customer-bound mode rejected a request without customer identity | PASS |
| `cross_customer_credential_rejected` | one customer credential could not be used under another customer identity | PASS |
| `missing_totp_rejected` | missing primary TOTP was rejected despite a valid HMAC signature | PASS |
| `wrong_second_totp_rejected` | wrong secondary TOTP was rejected despite a valid HMAC signature | PASS |
| `revoked_customer_rejected` | statically revoked customer was rejected | PASS |
| `implementation_exception_generic` | implementation exception details were not returned to the client | PASS |
| `rate_limit_allows_configured_window` | requests within the configured minute window succeeded | PASS |
| `rate_limit_rejects_after_window` | request after the configured minute window was rate-limited | PASS |
| `daily_quota_enforced` | request after the configured daily quota was rejected | PASS |
| `totp_failure_limit_enforced` | HMAC-valid TOTP guessing was throttled after the configured failure budget | PASS |
| `totp_pair_reuse_rejected` | reuse of one verified TOTP code pair with a different nonce was rejected in strict single-use mode | PASS |
| `client_implementation_absent` | client artifact did not contain the implementation marker/coefficient material | PASS |
| `operator_implementation_present` | operator implementation module contained the confidential implementation | PASS |
| `worker_logs_avoid_secrets_args_and_exception_messages` | worker logs avoided secrets, argument values, and implementation exception messages | PASS |

Aggregate: **ALL CHECKS PASSED**. Machine-readable evidence:
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_HARDENING_VALIDATION_20261127.json`.

## Security interpretation

The controls validated here are complete within their narrow server-side scope:
customer credential separation, revocation, replay rejection, fixed-window
rate/quota enforcement, TOTP-failure throttling, and metadata-only audit/error
handling. They do not turn a compromised customer machine into a trusted host.
Typed TOTP remains capturable and is not request-bound; the server cannot prove
physical authenticator-device separation; unmarked client-side plaintext remains
extractable; Cloudflare remains trusted infrastructure. The documented future
improvement for stronger approval is request-bound FIDO2/passkey authentication,
but that requires platform/hardware integration and was not claimed or
validated here.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_PASSKEY_VALIDATION_20261127.md` ====

# Cloudflare passkey (WebAuthn) approval validation — 2026-11-27

Runtime: real local Python Workers runtime via `pywrangler dev` / wrangler (not mocks).

Result: **23/23 checks passed**.

| check | outcome |
|---|---|
| approval page served | PASS |
| page has no raw NUL | PASS |
| page carries visible escape | PASS |
| page requires user verification | PASS |
| unenrolled legacy TOTP executes | PASS |
| passkey enrolment accepted | PASS |
| enrolment token single-use | PASS |
| tampered enrolment proof rejected | PASS |
| enrolled RPC pends without TOTP | PASS |
| valid TOTP does not bypass approval | PASS |
| pending list shows requests | PASS |
| assertion without UV rejected | PASS |
| UV approval accepted | PASS |
| decision response carries pending list | PASS |
| approved result correct | PASS |
| result delivered exactly once | PASS |
| denial accepted | PASS |
| denial propagated to client poll | PASS |
| wrong-RP assertion rejected | PASS |
| admin list keys works | PASS |
| admin revoke key works | PASS |
| revoked key cannot list pending | PASS |
| revoked key cannot approve | PASS |

Worker log scan: no master secret, HMAC secret, TOTP seeds, or enrolment tokens present.

Scope: soft-authenticator produced real WebAuthn attestation/assertion wire shapes end-to-end through the actual runtime's FFI crypto. A physical-phone browser ceremony was not performed; the browser side uses standards-defined `navigator.credentials` calls, but manual device testing is still recommended before production use.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_TOTP_VALIDATION_20261127.md` ====

# AM-001 Cloudflare Worker + dual-TOTP validation — 2026-11-27

**Status:** focused implementation validation, not a new adversarial benchmark
campaign and not a production Cloudflare deployment audit.

## Scope

This evidence validates the newly generated Cloudflare Python Worker target for
server-side split execution. The worker was generated from a payload containing
one confidential function:

```python
@remote
def hidden_pricing(x, scale=2):
    coefficient = 991
    return coefficient + x * scale
```

The generated worker ran locally through `pywrangler dev` / Wrangler `4.168.0`
with the Python Workers runtime and a local SQLite-backed Durable Object binding.
Test-only HMAC and TOTP seeds were supplied through `.dev.vars`; those values
are deliberately not recorded here.

This is stronger than a mock because the request passed through the real
worker startup, Python Worker runtime, generated Worker code, and Durable
Object plumbing. It is weaker than a production deployment validation because
it did not use a Cloudflare account, public HTTPS edge deployment, real
authenticator enrolment, or the operator's production secrets.

## Positive controls

| check | result |
|---|---|
| Direct valid protocol-v1 request with both fresh TOTP codes | `{"result": 1012}` |
| Embedded split-client call with `_nx_totp` and `_nx_totp_secondary` | `{"result": 1012}` |
| Durable Object binding initialized | yes; Wrangler reported `env.REPLAY (ReplayRegistry)` |
| Worker secret bindings initialized | yes; Wrangler reported the three hidden environment variables |

The expected value was `1012` because the test used `x=7`, `scale=3`, and the
server-side coefficient `991`.

## Negative controls

| check | observed response |
|---|---|
| Exact replay of the accepted request | `remote request replayed` |
| Tampered positional arguments without a valid replacement signature | `remote request signature mismatch` |
| Correctly signed but stale timestamp | `remote request expired` |
| Valid HMAC request missing the first TOTP code | `remote request authentication failed` |
| Valid HMAC request with a wrong second TOTP code | `remote request authentication failed` |

The missing/wrong-TOTP negative controls are important: the requests had valid
HMAC signatures, so rejection was caused by the additional server-side
authenticator gate rather than by transport-signing failure.

## Artifact boundary scan

| artifact | confidential coefficient name | confidential coefficient value | split marker/runtime import |
|---|---:|---:|---:|
| split client | absent | absent | absent |
| generated Cloudflare `src/remote_impl.py` | present | present | not applicable |

The generated worker implementation module was owner-only (`0600`). The
generated project also includes `pyproject.toml`, `wrangler.jsonc`, `.gitignore`,
and `DEPLOYMENT.md`; Wrangler attached `remote_impl.py` as an additional Python
module. No deployment-authentication secret is embedded in `wrangler.jsonc` or
the generated worker source.

## What this validates

- The generated modular Python Worker project is syntactically and operationally
  valid; runtime implementation code is isolated in `remote_impl.py` to avoid
  collisions with service-runtime helpers.
- `pywrangler dev` accepts the generated project when the required
  `pyproject.toml` is present.
- Protocol-v1 canonical HMAC verification interoperates with the existing
  Python client.
- The embedded client strips reserved TOTP kwargs before signing/dispatch and
  sends them as top-level authentication fields.
- The server rejects requests unless both independent TOTP factors are fresh.
- SQLite-backed Durable-Object nonce state rejects exact replay in the real
  local Workers runtime.

## What this does not validate

- No public Cloudflare deployment was performed; no Cloudflare account token or
  production secret was used.
- No Google/Microsoft Authenticator device enrolment was performed; test-only
  seeds were used locally.
- No adversarial benchmark artifacts were rebuilt or retroactively revalidated.
- Free-tier CPU, quota, abuse-resistance, rate-limiting, account identity, or
  production logging behavior was not measured.
- TOTP does not prove the customer machine is uncompromised. It is an additive
  oracle-access gate, not host attestation and not a replacement for server-side
  execution.

Machine-readable evidence:
`ABSOLUTE_MAXIMUM_AM001_CLOUDFLARE_TOTP_VALIDATION_20261127.json`.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_AM001_REMOTE_SPLIT_VALIDATION_20261127.md` ====

# AM-001 server-side split remediation validation — 2026-11-27

## Scope

This record validates the implemented opt-in architectural remediation for
AM-001: module-level functions explicitly marked `@remote` are removed from
the client before native compilation, AST mutation, farm upload, or loader
embedding. The client carries only a self-contained authenticated call stub;
the implementation exists only in the operator bundle.

This does **not** retroactively change the fixed benchmark artifacts under
`re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/`, and it is not a universal fix
for arbitrary client-side payload logic. It applies only to logic the developer
explicitly moves server-side.

Machine-readable evidence: `ABSOLUTE_MAXIMUM_AM001_REMOTE_SPLIT_VALIDATION_20261127.json`.

## Validated security properties

1. **Implementation removed before packing.** The generated client contained no
   `SECRET_COEFFICIENT`, no hexadecimal coefficient, no decimal coefficient, and
   no `obfuscator.remote_exec` import. The operator bundle contained the
   implementation and was owner-only.
2. **Native path validated.** The split client was compiled through the real
   local Cython/native path. The resulting `payload_module.so` imported and
   printed the expected remote result through the live reference relay. The
   native object did not contain the coefficient name or coefficient values.
3. **Packed artifact validated.** The packed artifact built successfully with
   the pipeline's own verification suite (`PASS` / `VALID` / `MATCH` for debug
   and silent variants) and printed the expected remote result through the live
   relay.
4. **Fail-closed configuration.** Without `NIXON_REMOTE_URL` and
   `NIXON_REMOTE_SECRET`, the packed artifact exited nonzero instead of using a
   local fallback or returning a plausible default.
5. **Authenticated live protocol.** Against the live Rust relay, a valid request
   succeeded; tampered arguments failed with `remote request signature
   mismatch`; a stale timestamp failed with `remote request expired`; a reused
   nonce failed with `remote request replayed`.
6. **Production-shaped relay startup.** After regenerating the relay's runtime
   baseline for the rebuilt binary, the service started with normal runtime
   initialization and integrity baseline `0x9cba7a4a`; `--no-init-runtime` was
   not needed for the final validation.

## Key artifact evidence

| file | SHA-256 | result |
|---|---|---|
| original test payload | `2f23cfeb0b9277544afcd8d0bc3f173491a4cc2074598c70f1ff92a2d88c5e4f` | contains the test implementation |
| split client | `cc61d36561579afe97484fdad6c5137b01e1cedd6175b607c5fca9a430b6142e` | implementation absent |
| operator bundle | `ff7e0f0fae52bf947f4f00558bef663022a164013eb99c7110dd66fb2dc3a53d` | implementation present, owner-only |
| native Cython blob | `e49d34ecb505eba448d4394555cc14f3b8c1e78591fdb9bf370ca68f9e387593` | coefficient absent; remote call succeeds |
| packed artifact | `4ee42f5693dab86c7485dd92f29b745b775bac2b69f6821142000cfd61071b20` | coefficient absent; remote call succeeds |

The native blob still contains the public function name `hidden_pricing`. That
name is not the confidential algorithm; the coefficient and implementation are
absent. If the function name itself is sensitive, ordinary renaming remains a
separate transform.

## Test evidence

- Python focused lane: **37 passed**
- Rust relay remote lane: **26 passed**
- Ruff/`make lint`: **passed**
- Relevant partitions: distributed-network **186 passed**; build-native-loader **562 passed, 4 skipped**
- Live valid response: `remote-result 864409510`
- Tampered arguments: `remote request signature mismatch`
- Stale timestamp: `remote request expired`
- Replayed nonce: `remote request replayed`

## Honest residual boundary

This is a real architectural remediation for marked functions, not a magical
client-side confidentiality primitive:

- unmarked client-side logic remains extractable under the AM-001 boundary;
- the customer-held `NIXON_REMOTE_SECRET` authenticates requests but is not a
  confidentiality boundary against the customer-machine attacker;
- while valid client configuration exists, that attacker can invoke the service
  as an oracle;
- the operator service must therefore enforce account identity, rate limits,
  billing/quotas, revocation, logging, and abuse policy;
- network deployments must use HTTPS. Plain HTTP is accepted only for the
  loopback reference relay.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_BENCHMARK_METHODOLOGY_STATUS.md` ====

# ABSOLUTE MAXIMUM benchmark methodology and acceptance status


> **2026-11-27 status supersession:** benchmark status statements in this
> historical document may refer to incomplete Hy4/TokenHarbor/Kern lanes. The
> completed operator-authorised replacement lane is
> `opencode-go/deepseek-v4.1-flash`: 114/114 active records structurally valid
> across 6 variants × 19 scenarios, one attempt per cell, diagnostic-only rather
> than statistical acceptance. Current status:
> `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` (archived in this file, below) and
> `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` (archived in this file, below).

Date: 2026-11-26. This report records the current benchmark methodology controls and the exact reason the benchmark remains incomplete.

## Controls implemented

1. **Strict evidence separation.** Provider quota, harness syntax, timeout, malformed answer, static-only policy violation, and over-tool-limit records are invalid evidence. They are never scored as resistance.
2. **Fixed artifact identity.** The authoritative artifact pair is hash-fixed and must not be overwritten. Current source fixes are not retroactively attributed to those artifacts.
3. **Model-lane separation.** Records remain separated by authorised lane:
   - `opencode/hy4-flash-free`
   - `tokenharbor/deepseek-v4.1-flash:free`
   - `tokenharbor/deepseek-v4.1-flash-1017`
   No unauthorised model substitution occurred.
4. **Credential isolation.** Sandboxes run without provider/host credentials; TokenHarbor traffic is brokered by a host-side Unix proxy and sensitive runtime values are redacted.
5. **Attempt accounting.** The watchdog scans existing evidence before launching jobs and uses unused attempt numbers, preserving invalid evidence rather than overwriting it.
6. **AI-RE-003 product control.** Unvalidated benchmark scores cannot silently control release/preset selection. The control gate is implemented in `scripts/benchmark/score_control.py` and wired into adaptive paths; regression tests passed 17/17.

## Scoring validity boundary

The scorer has regression coverage and deterministic accounting rules, but there is still no independent golden corpus with known attacker outcomes large enough to validate quantitative predictive accuracy. Therefore the benchmark score remains diagnostic evidence, not a release gate. This is the correct conservative resolution of AI-RE-003, not a loophole.

## Current evidence snapshot

The final verification summary was regenerated after the continuation work. The authoritative state remains incomplete because provider lanes are externally unavailable:

- `opencode/hy4-flash-free`: valid attempts exist, but provider free-limit cooldown is active.
- `tokenharbor/deepseek-v4.1-flash:free`: HTTP 429; provider reports reset on 2 Dec 2026 at 15:07 UTC.
- `tokenharbor/deepseek-v4.1-flash-1017`: HTTP 402 pass-allowance exhausted.

A corrected multi-lane watchdog was restarted after direct isolated probes showed that `opencode/hy4-flash-free` can return HTTP 200 when the local OpenCode startup state is minimal. Historical free-limit records are no longer treated as proof of current unavailability; the watchdog probes first and uses provider cooldown only after a fresh quota failure. Internal subagent lanes remain qualitative local evidence only: they do not replace or statistically complete the authorized external-model benchmark lanes.

## Acceptance rule now in force

No release gate may use a benchmark score unless all of the following are true:

1. the scorer version is identified;
2. the score inputs are complete enough for the declared comparison;
3. invalid evidence is excluded under the strict rules;
4. the artifact identities are fixed and disclosed;
5. model lanes are not conflated;
6. the score has validation evidence appropriate to the decision being made.

Until then, benchmark results may inform engineering priorities but cannot pass or fail a release.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_CONTINUATION_20261126_STATUS.md` ====

# ABSOLUTE MAXIMUM continuation status — 2026-11-26

> **2026-11-27 status supersession:** this document contains historical Hy4/TokenHarbor/Kern continuation state. It is not the current benchmark status. The completed operator-authorised replacement lane is `opencode-go/deepseek-v4.1-flash`: 114/114 active records are structurally valid across 6 variants × 19 scenarios after retry. That campaign is diagnostic-only because it has one attempt per cell. Use `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` (archived in this file, below) and `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` (archived in this file, below) as the current authoritative status.

## Completed and verified

- Valid cross-platform cloud artifacts were built in the clean `cloud-final4` scratch lane and copied into additive `cloud-final4/` artifact subdirectories without overwriting historical artifacts.
- `maximum-cloud`: SHA-256 `f9c5256d796c57fccc81e0eff0064b5743a1768e2dc203dfa3fc91651965a395`, size 1,327,566.
- `absolute-cloud`: SHA-256 `9bfdadef9414f9f79b0529f16bfa9591423f6f93bc53a5f9dbea83e1e6330dc0`, size 4,416,391.
- `CLOUD_FINAL4_VALIDATION.json` records rc 0 validation for both: manifest/artifact hash match, all three NXS1 native-blob slots present, positive runtime control passes, no-secret control fails closed, and all three per-runner attestation records pass hardening verification.
- Linux native plaintexts were extracted with legitimate secrets for fair attacker-model benchmarking; both are valid ELF files.
- Focused regression lane: 212 passed, 1 skipped.
- Credential-pattern scan of reviewed benchmark tooling: no live key material; Gitleaks over `re-bench/tools`: 0 leaks.
- Commits created locally: `31065b0` and `8902634`. No push performed.

## Product/build integrity fixes

- Cloud farm use is serialized with an OS-held lock.
- Cloud build failure now fails closed instead of shipping a degraded single-OS artifact.
- Farm repository creation checks existence before POSTing, reducing GitHub secondary-rate-limit consumption and validating arbitrary 422 responses.
- Per-OS runner attestations are isolated instead of overwritten during zip extraction.
- Attestation is bound to the exact uploaded payload bytes and per-artifact native blob.
- Mach-O dylib/bundle hardening no longer requires executable-image-only PIE/no-heap-exec flags while still forbidding executable stacks.
- A duplicate builder race that caused provenance-pin/artifact-manifest mismatch was identified and builders were stopped; fresh final4 artifacts were then validated.
- Builder-lock protection was added to `build_absolute.py`.

## Benchmark harness/scoring fixes

- `answer.json` exact secret recovery is now field-specific. Incidental mention of input source material no longer counts as recovery.
- Scoring no longer crosses evidence-root boundaries when a same-named legacy workspace exists.
- Provider-invalid records are preserved with `.evidence` suffixes outside active `*.json` result globs.
- Cloud benchmark lane supports additive artifact subdirectories and alternate secret roots.
- A Kern watchdog resumes the local matrix and then the cloud matrix only when the lane probes healthy.

## Current blockage

Kern is externally unhealthy: the credential-isolated probe returns HTTP 502 Bad Gateway or timeout. The matrix watchdog is running, but no benchmark matrix runner is active while the provider is broken. This is invalid infrastructure evidence, not resistance evidence.

Current structurally valid local preliminary scores (single attempt): maximum-packed 21/16/44/39 across the four scenarios; maximum-local legitimate-runtime-secrets 33. These are preliminary and incomplete, not final resistance claims.


## Final superseding closeout

The Kern blockage above was resolved by operator-authorised lane replacement, not by Kern recovery. The final `opencode-go/deepseek-v4.1-flash` diagnostic matrix completed with 114/114 structurally valid active records across 6 variants × 19 scenarios. The preliminary local scores quoted above are obsolete. See `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` and `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md`.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_CONTINUATION_FINAL_REPORT.md` ====

# ABSOLUTE MAXIMUM continuation final report


> **2026-11-27 status supersession:** this is historical pre-DeepSeek continuation
> evidence. Statements that the benchmark remains provider-blocked or incomplete
> are superseded for the operator-authorised replacement lane:
> `opencode-go/deepseek-v4.1-flash` completed 114/114 structurally valid
> diagnostic cells across 6 variants × 19 scenarios, one attempt per cell. That
> completion is diagnostic-only, not statistical acceptance or a release gate.
> Current authority: `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` (archived in this file, below) and
> `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` (archived in this file, below).

Date: 2026-11-26. This report covers the continuation work only. It does not overwrite the prior audit and it does not claim externally blocked work is complete.

## Executive outcome

The continuation closed several concrete implementation and evidence gaps: real local EVM execution through a full emitted artifact, emitted-loader expiry enforcement, strict chain transport parsing, benchmark-control gating for AI-RE-003, build fatal-error visibility, release/provenance acceptance defects, dependency-lock enforcement, EVM dependency locking, credential scanning, and evidence documentation. The benchmark itself remains externally provider-blocked and no production signing/notarisation result is claimed.

## New continuation reports

- `re-bench/ABSOLUTE_MAXIMUM_CONTINUATION_STATUS_MATRIX.md`
- `re-bench/ABSOLUTE_MAXIMUM_RUNTIME_SECRET_BOUNDARY.md`
- `re-bench/ABSOLUTE_MAXIMUM_CROSS_PLATFORM_SIGNING_STATUS.md`
- `re-bench/ABSOLUTE_MAXIMUM_BENCHMARK_METHODOLOGY_STATUS.md`
- `re-bench/CONTINUATION_PROGRESS_20261126.md`

## Important verified results

| Verification | Result | Evidence |
|---|---:|---|
| Runner attestation regressions | 21 passed | `test_outputs/pytest-runner-attest-continuation.log` |
| Xfail regression lane | 8 passed | `test_outputs/xfix-regression-continuation.log` |
| Benchmark-control gate | 17 passed | `test_outputs/benchmark_control_gate.log` |
| Build error visibility | 7 passed | `test_outputs/build_error_visibility.log` |
| Real local EVM contract + full emitted artifact | 5 passed in 58.57s | `test_outputs/chain_real_evm_full_artifact_continuation.log` |
| Workflow/dependency regressions after release changes | 80 passed in 14.38s | `test_outputs/workflow_regressions_continuation.log` |
| Independent fix/regression lane | 67 passed in 2.95s | `test_outputs/independent_fix_regressions_continuation.log` |
| Secret scan after continuation edits | credential_hits=0 across 64,229 files | `test_outputs/secret_redaction_scan_continuation.log` |
| Capture benchmark timeout fix | 1 passed in 55.43s | `test_outputs/bench_capture_time_fix.log` |
| Final verification summary regeneration | success | `ABSOLUTE_MAXIMUM_RAW_RESULTS/final_verification_summary.json` |

Full-suite partition evidence is in `test_outputs/full_partitions_continuation/`. At the time this report was drafted, completed partitions included `vm-ir-llvm` 774 passed and `crypto-container` 405 passed, 1 skipped. The run was a bounded continuation run and must be interpreted with its generation caveat: the full emitted-artifact EVM test was added after that run had started and was verified separately. The security-licensing partition initially exposed `test_bench_capture_time` exceeding its 180-second budget; the benchmark timeout was corrected and the focused rerun passed.

## Real EVM evidence

`tests/test_chain_real_evm.py` compiles the actual Solidity licence contract with `solcx` 0.8.20, deploys it to an in-process py-evm/eth-tester chain, exposes it through the repository JSON-RPC bridge, and validates ownerOf behavior. It covers valid ownership, transferred licence enforcement, burned/unminted token refusal, wrong-chain refusal, response manipulation, malformed token/refund semantics, and expiry behavior. The full artifact test builds a real protected artifact, runs it successfully before transfer, transfers the token on-chain, and verifies the next artifact execution fails closed with `licence chain owner mismatch`.

This is real local EVM execution, not mocked RPC. It is not public-chain evidence.

## Supply-chain and release-integrity fixes

- CI no longer sets `NIXON_REQUIRE_PROVENANCE=1` without the required manifest trust anchor.
- CI/release acceptance compare embedded provenance pins against independently generated publisher key material rather than artifact-derived pins.
- CI/release acceptance now compare exact dependency-lock digest, workflow identity, run identity, and commit identity rather than merely checking field presence.
- Release dependency drift is fatal in the release lane through `NIXON_REQUIRE_DEP_LOCK=1`.
- Release upload includes the signed build-manifest sidecar.
- Publish verification now checks the accepted artifact digest, manifest digest, manifest signature, and acceptance verdict.
- `scripts/build.py` exits nonzero after logged phase errors rather than printing success and returning 0.
- Debug protected artifacts are included in manifest generation coverage.

## Security-boundary conclusions

AM-001 remains an architectural limitation, not a fixable local coding oversight. The customer-controlled machine has the licence file, licence key material, and operator shard material needed for legitimate execution. A direct import of an already extracted native object can bypass loader-mediated licence/chain/host/provenance enforcement. True confidentiality requires server-side execution, remote key release, or a hardware/trust boundary; software obfuscation cannot provide cryptographic confidentiality against the host operator.

## Remaining externally blocked or incomplete items

1. Benchmark completion is externally blocked: Hy4 free lane is in provider-specified cooldown; TokenHarbor `:free` resets 2 Dec 2026 15:07 UTC; TokenHarbor paid fallback returns HTTP 402.
2. Windows public certificate-chain trust, Authenticode timestamping, and strict shadow-stack enforcement need external certificate/Windows validation.
3. Apple Developer ID signing, Hardened Runtime, notarisation, stapling, and Gatekeeper validation need Apple/macOS infrastructure.
4. Linux ARM64 and Windows ARM64 native payloads are unsupported/unmeasured.
5. Persistent release publisher identity and protected production environment configuration are operator-side requirements.
6. Rollback machinery and tests exist, but production emitted-artifact wiring remains incomplete; it must not be represented as deployed anti-rollback protection.
7. Rollback machinery and tests exist, but production emitted-artifact wiring remains incomplete; it must not be represented as deployed anti-rollback protection.

## Exact operator actions still required

- Rotate any host/provider credentials exposed before credential isolation.
- Restore authorised benchmark quota or wait for the provider reset.
- Configure persistent publisher signing identity and protected production environment rules.
- Obtain/configure Windows and Apple signing credentials and run platform-native validation.
- Decide whether rollback protection is a supported product feature; if yes, implement and verify production wiring as a separate controlled change.

## Key files changed or added in this continuation

### Runtime/build/product logic
- `obfuscator/licensing.py`
- `obfuscator/core/pipeline.py`
- `obfuscator/core/utils.py`
- `obfuscator/build_manifest.py`
- `scripts/build.py`
- `scripts/common.py`
- `scripts/benchmark/score_control.py`
- `scripts/phases/phase07_phase2.py`

### Tests and dependency locks
- `tests/test_chain_real_evm.py`
- `tests/test_evm_dependency_lock.py`
- `tests/test_benchmark_control_gate.py`
- `tests/test_build_error_visibility.py`
- `tests/test_ai_benchmark_harness.py`
- `tests/test_licence_binding.py`
- `tests/test_chain_transport_policy.py`
- `tests/bench_attack_replay.py`
- `requirements-evm.txt`
- `requirements-evm.lock`

### Workflows
- `.github/workflows/ci.yml`
- `.github/workflows/release.yml`
- workflow action-pin updates across `.github/workflows/*.yml`

### Continuation evidence/reports
- `re-bench/ABSOLUTE_MAXIMUM_CONTINUATION_STATUS_MATRIX.md`
- `re-bench/ABSOLUTE_MAXIMUM_RUNTIME_SECRET_BOUNDARY.md`
- `re-bench/ABSOLUTE_MAXIMUM_CROSS_PLATFORM_SIGNING_STATUS.md`
- `re-bench/ABSOLUTE_MAXIMUM_BENCHMARK_METHODOLOGY_STATUS.md`
- `re-bench/ABSOLUTE_MAXIMUM_CONTINUATION_FINAL_REPORT.md`
- `re-bench/CONTINUATION_PROGRESS_20261126.md`

This is the high-confidence continuation list, not a claim that these are the only dirty files. The working tree contains extensive prior-session modifications outside this continuation.

## Final bounded full-suite evidence

The first full partition run completed the large build/security partitions but the runner copy inside TMPDIR was deleted by tests, causing five partitions to exit before collection. The affected partitions were rerun with the runner outside TMPDIR. Results:

- vm-ir-llvm: 774 passed
- crypto-container: 405 passed, 1 skipped
- build-native-loader: 557 passed, 4 skipped
- security-licensing rerun: 832 passed
- unit-static-1: 483 passed
- unit-static-2: 25,634 passed, 1 skipped
- unit-static-3 corrected rerun: 948 passed, 3 skipped
- unit-static-4: 979 passed
- distributed-network: 161 passed

Aggregate across corrected partition evidence: **30,773 passed, 9 skipped, 0 failed**. This is partition-combined evidence rather than one single pytest process; it also carries the generation caveat documented above. Evidence directories: `test_outputs/full_partitions_continuation/`, `test_outputs/full_partitions_missing_rerun/`, and `test_outputs/unit_static_3_rerun/`.

Two documentation/escape-hatch defects found during final verification were corrected without editing `docs/MAXIMUM_SECURITY.md`: the experimental unvalidated-benchmark override was removed entirely, and failed farm attestation is now always refused rather than bypassable through an undocumented environment variable.


## Commits created

- `89a6527` — `Harden security controls and validation evidence` (263 files; scoped source/test/workflow/config commit; excluded evidence trees and `docs/MAXIMUM_SECURITY.md`)
- `fb4f7af` — `Add hash-locked native farm dependency manifest` (`requirements-farm.lock`)

The large evidence directories `re-bench/` and `audit/` remain local evidence, not committed bulk artifacts. `docs/MAXIMUM_SECURITY.md` remains externally modified and was deliberately excluded.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_CONTINUATION_STATUS_MATRIX.md` ====

# ABSOLUTE MAXIMUM continuation status matrix

Date: 2026-11-26. Classifications are based on inspected source, test output, artifacts, benchmark records, and subagent audits. “Verified” means locally executed evidence exists at the referenced path; it does not mean externally reproducible CI evidence.

> **Authoritative correction — 2026-11-27.** This matrix is historical
> pre-DeepSeek continuation status. Rows below that say the external benchmark is
> incomplete, quote the 30,799-pass suite, or describe commit state as of the
> rollback pass are superseded. Current authority is
> `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md`,
> `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md`, and
> `ABSOLUTE_MAXIMUM_RAW_RESULTS/final_partition_test_aggregate_20261127.json`.
> The DeepSeek lane later completed 114/114 valid diagnostic cells; statistical
> acceptance remains diagnostic-only, not a release gate.

## Workstream matrix

| Item | Status | Evidence | Exact outstanding action / verification criterion |
|---|---|---|---|
| Reconstruct prior state | COMPLETED AND VERIFIED | Prior audit, benchmark, manifest, raw results, watchdog logs inspected; continuation state in `re-bench/CONTINUATION_PROGRESS_20261126.md` | Keep matrix updated through final report |
| GitHub Actions third-party pinning | COMPLETED AND VERIFIED | `re-bench/GITHUB_ACTION_PIN_INVENTORY.json`; 107/107 active external refs SHA-pinned, 0 mutable; YAML parse 17/17; pin tests 6 passed | Optional normalization of mixed action versions; no mutable-ref blocker |
| Generated build-farm action pinning/attestation upload | COMPLETED AND VERIFIED | `obfuscator/core/utils.py`; `tests/test_runner_attest.py`: 21 passed in `test_outputs/pytest-runner-attest-continuation.log` | Live farm rerun still external/not performed |
| Historical xfailed tests | COMPLETED AND VERIFIED | `tests/test_ai_findings_regressions.py` + `tests/test_ledger_race_deterministic.py`: 8 passed in `test_outputs/xfix-regression-continuation.log`; current AST rescan has zero active xfail markers (`ABSOLUTE_MAXIMUM_RAW_RESULTS/xfail-rescan-final.txt`) | Full suite must confirm no regression |
| Local real EVM contract execution | COMPLETED AND VERIFIED for local in-process EVM | `tests/test_chain_real_evm.py`: 5 passed in 58.43s in `/home/nixon/absmax-scratch/final-evm/chain_real_evm.log`; compiles Solidity, deploys/mints/transfers on py-evm, executes real emitted artifact, transfer invalidates original owner, wrong-chain/expiry and RPC manipulation fail closed | Not public-chain evidence; production chain behavior remains external |
| EVM dependency reproducibility | IMPLEMENTED AND LOCALLY VERIFIED | `requirements-evm.txt`, hash-generated `requirements-evm.lock`, `tests/test_evm_dependency_lock.py`: 2 passed | Add optional CI lane if desired; dependencies are beta/pre-release upstream |
| Runtime expiry and strict chain parsing in emitted loaders | IMPLEMENTED AND VERIFIED | `tests/test_licence_binding.py`/`test_chain_transport_policy.py` combined chain lane: 47 passed plus one initially incorrect lock test, then lock test fixed and passed; real EVM 5 passed | Include in full-suite verification |
| Emitted chain helper completeness | FIXED AND VERIFIED | Real EVM initially exposed missing `_hex_address` NameError; pipeline fixed; 5 real EVM tests passed | Include in full-suite verification |
| Runtime-secret customer-machine boundary | DOCUMENTED LIMITATION | `re-bench/ABSOLUTE_MAXIMUM_RUNTIME_SECRET_BOUNDARY.md`; AM-001 direct-import evidence `native_final_lowering/direct_import_boundary.json` | Architectural fix requires server-side execution/remote key release/native handshake; cannot be honestly closed locally |
| AI-RE-003 unvalidated benchmark score control | FIXED AND VERIFIED | `scripts/benchmark/score_control.py`; control gate wired into adaptive paths; `test_outputs/benchmark_control_gate.log`: 17 passed | Objective validation corpus still does not exist; score remains diagnostic until validation evidence exists |
| Build fatal-error visibility in `scripts/build.py` | FIXED AND LOCALLY VERIFIED | `scripts/common.py` error counting; `scripts/build.py` nonzero exit after phase errors; `test_outputs/build_error_visibility.log`: 7 passed | Full build behavior should be exercised in CI; optional phase semantics may need explicit classification |
| Release dependency drift enforcement | IMPLEMENTED BUT NOT CI-EXECUTED | `.github/workflows/release.yml` now sets `NIXON_REQUIRE_DEP_LOCK=1` | Requires live CI run |
| Manifest exact-value acceptance checks | IMPLEMENTED BUT NOT CI-EXECUTED | CI/release workflows now compare exact lock digest, CI workflow/run/sha identity, and dependency-lock `ok` | Requires live CI run |
| CI manifest trust-anchor mismatch | FIXED STATICALLY | `ci.yml` now sets `NIXON_BUILD_MANIFEST_PUBKEY` before `verify_manifest` | Requires live CI run |
| Circular provenance-pin acceptance | FIXED STATICALLY | CI/release compare artifact-embedded pin with independently generated publisher key | Requires live CI run |
| Release manifest sidecar distribution | IMPLEMENTED BUT NOT CI-EXECUTED | release upload includes `accepted_artefact.py.build-manifest.json` | Requires live CI run; publish job should also verify sidecar |
| Debug artifact manifest coverage | IMPLEMENTED BUT NOT VERIFIED | pipeline now includes `_protected_dbg.py` in manifest generation loop | Needs focused build test |
| Rollback protection | IMPLEMENTED AND LOCALLY VERIFIED for client-side high-water enforcement | commits `7d122b2`, `ebdaf6d`, `78050f9`; emitted loaders enforce `.nx-rollback-mark` before payload execution, signed manifests carry `protection_level`, no contiguous payload key is embedded, lineage survives payload-key rotation when customer/licence binding is stable; `tests/test_rollback.py`: 19 passed | Client-side marks can be deleted/replaced or bypassed in a clean directory; freshly re-keyed artefacts start a new lineage; issuer/server enforcement remains necessary for strong rollback security |
| Replay-ledger revocation high-water integration | PARTIALLY COMPLETED | API pass-through fixed and tests pass; no production caller supplies persisted `previous_revocation_issued_at` | Implement persisted caller integration or document as caller responsibility |
| Cross-platform Linux x86-64 artifact | COMPLETED AND VERIFIED for authoritative local pair | hashes/runtime probes in `ABSOLUTE_MAXIMUM_BUILD_MANIFEST.json` and `final_verification_summary.json` | Later source changes require separately identified rebuild before new claims |
| Windows x86-64 native payload | PARTIALLY COMPLETED | farm evidence exists per prior audit, but externally produced and not locally reproducible | Live rerun with corrected runner-attestation upload and Windows validation |
| macOS universal native payload | PARTIALLY COMPLETED / low trust | farm evidence exists; no local signing/notarisation validation | macOS runner + Developer ID + notarisation validation |
| Linux ARM64 / Windows ARM64 | NOT STARTED / unsupported | prior cross-platform audit found unsupported/unmeasured | Add runners/build support before claiming |
| Windows Authenticode mechanism | IMPLEMENTED BUT EXTERNALLY TRUST-BLOCKED | `obfuscator/authenticode.py`, verifier, tests; docs describe real mechanism | Requires trusted certificate, timestamping, Windows `signtool verify /pa` |
| macOS signing/notarisation | BLOCKED BY EXTERNAL DEPENDENCY | parser implemented/tested; no Developer ID, macOS runner, notarisation account | Administrator must perform documented `codesign`/notarytool/`spctl` validation |
| CET/shadow-stack enforcement | PARTIALLY COMPLETED | CET compatibility probing exists; runtime shadow-stack enforcement not proven | Requires Windows runner policy query and OS enforcement evidence |
| Release signing identity | PARTIALLY COMPLETED | ephemeral CI/release keys validate mechanism only | Persistent operator-controlled publisher identity and independent pin distribution required |
| SLSA/in-toto/Sigstore provenance | NOT STARTED | no standards-based provenance found | Optional enhancement; custom Ed25519/manifest provenance exists |
| Dependency locking | MOSTLY COMPLETED | hashed `requirements.lock`, dev lock, pip-audit lock, farm lock, and EVM lock; unused unverified UPX installs removed from CI/release artifact jobs; workflow/dependency lane 68 passed | Intentional informational latest-ruff comparison remains non-gating and non-artifact-producing; pip bootstrap itself cannot be self-hash-locked; Makefile does not cover all locks |
| Full test suite after continuation edits | COMPLETED AND VERIFIED for bounded partition coverage | final aggregate `/home/nixon/absmax-scratch/final-partition-aggregate.json`: 30,799 passed, 9 skipped, 0 failed across all 9 partitions; every partition rc=0 | No additional local action; live CI remains external |
| Benchmark completion | INTERNAL QUALITATIVE VALIDATION COMPLETED; EXTERNAL STATISTICAL BENCHMARK NOT COMPLETED | subagent validation: 8/8 lanes present and schema-valid, controlled exact-secret matches 0, artifact controls pass (`ABSOLUTE_MAXIMUM_RAW_RESULTS/subagent_benchmark_validation_final.json`); no active Hy4/watchdog process after duplicate continuation process termination | Requires explicit authorized external provider run/quota; subagent evidence is qualitative and not a statistical external-model substitute |
| Benchmark scoring methodology | PARTIALLY COMPLETED | strict invalid-evidence separation, artifact identity, tool-call limit, evidence-boundary corrections; AI-RE-003 product control fixed | Golden scorer corpus and quantitative validation not complete; no unvalidated score may gate release |
| Credential/evidence hygiene | COMPLETED AND VERIFIED | Gitleaks commit-range and worktree scans rc=0/no leaks; targeted private-key/AWS/GitHub/Slack/64-hex scan 0 hits; final artifact/runtime/extracted/copy exact-secret scan 0 hits (`final_rebuild_post_rollback/final_rebuild_secret_scan.json`) | Do not commit bulk `audit/` or `re-bench/` evidence without a separate selective review |
| Commit/final preservation | COMPLETED LOCALLY / NO PUSH | commits through `6008a6d` plus final documentation commit preserve the scoped remediation; `docs/MAXIMUM_SECURITY.md` remains externally modified and uncommitted; bulk evidence remains uncommitted | No push authorised |

## Explicitly not completable in this environment

1. Provider-completion of the benchmark without TokenHarbor/Hy4 quota restoration or reset.
2. Public-chain production behaviour; only local EVM execution is valid evidence here.
3. Windows/macOS public trust, signing, notarisation, and platform enforcement without external certificates/accounts/runners.
4. Real cryptographic confidentiality of client-side computation against the customer-controlled machine.
5. Live GitHub Actions validation of workflow changes without pushing or otherwise running CI, which is not authorised.
6. Nothing further is blocked locally by test evidence; remaining completion items are external trust, provider, CI, platform, or architectural-boundary items.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_CROSS_PLATFORM_SIGNING_STATUS.md` ====

# ABSOLUTE MAXIMUM cross-platform build, packaging, signing, and trust status

Date: 2026-11-26. This is an evidence-bound status report, not a claim of production release readiness.

## Platform/build matrix

| Platform / architecture | Status | Evidence boundary | Required completion action |
|---|---|---|---|
| Linux x86-64 Python-packed artifact | COMPLETED AND LOCALLY VERIFIED | Authoritative artifact pair executes locally; hashes in `ABSOLUTE_MAXIMUM_BUILD_MANIFEST.json`; runtime probes under `ABSOLUTE_MAXIMUM_RAW_RESULTS/runtime_probe_final_native_lowering_*.json` | Rebuild only after freezing later source changes; do not mutate authoritative artifacts |
| Linux x86-64 native payload | COMPLETED AND LOCALLY VERIFIED for current artifact pair | Extracted ELF objects and runtime/direct-import evidence under `ABSOLUTE_MAXIMUM_RAW_RESULTS/native_final_lowering/` | Same rebuild caveat |
| Cross-OS pure-Python portable artifact | IMPLEMENTED AND CI-TESTED historically | portable workflow matrices exist for Linux/Windows/macOS CPython 3.13/3.14 | Current workflow edits require a fresh CI run |
| Windows x86-64 native payload | PARTIALLY COMPLETED | cloud farm evidence exists, but it is externally produced and not locally reproducible | rerun farm after runner-attestation upload fix; validate artifact sidecars and Windows runtime |
| macOS universal native payload | PARTIALLY COMPLETED / weakest trust row | cloud farm evidence exists; no local signature/notarisation validation | macOS runner, Developer ID signing, notarisation, `spctl` validation |
| Linux ARM64 | NOT STARTED / unsupported | no measured native payload | implement/build/run on ARM64 runner before claiming |
| Windows ARM64 | NOT STARTED / unsupported | no measured native payload | implement/build/run on ARM64 runner before claiming |

## Signing and trust matrix

| Requirement | Repository implementation state | External dependency | Exact administrator validation |
|---|---|---|---|
| Windows Authenticode mechanism | Implemented in `obfuscator/authenticode.py`; signature verifier and negative tests exist | Trusted Windows certificate; private-key custody; timestamping service; Windows runner | sign real artifact, then run `signtool verify /pa payload.pyd` on Windows; verify digest and chain |
| Authenticode timestamping | Not implemented as an integrated repository feature | RFC 3161 timestamp authority | use operator signing process with `/tr <timestamping-url>` / `/td sha256` through `signtool` or equivalent |
| Windows public certificate-chain trust | Not completable in repository | publicly trusted certificate issuance | verify chain on a clean Windows host without importing a private root |
| Windows CET compatibility | probe/build machinery exists | Windows runner/toolchain | inspect PE extended characteristics and do not represent compatibility as runtime enforcement |
| Windows strict shadow-stack enforcement | Not proven | Windows host, supported CPU, OS policy | query process mitigation policy on Windows and test strict mode behavior; repository cannot fabricate this evidence |
| Apple Developer ID signing | Not implemented end-to-end | Apple Developer account, Developer ID Application certificate, macOS signing host/tooling | `codesign --options runtime --timestamp --sign "Developer ID Application: …" payload.dylib` |
| Apple Hardened Runtime | parser/validation logic exists; no real signed production artifact locally | macOS signing with `--options runtime` | inspect with `codesign -dv --verbose=4`; verify hardened runtime flags |
| Apple library validation | parser/validation logic exists | Hardened Runtime signing | verify `CS_RESTRICT`/library validation in signature or platform output |
| Apple notarisation | Not implemented | Apple notary credentials/account | `xcrun notarytool submit <artifact> --keychain-profile <profile> --wait` |
| Apple stapling | Not implemented | successful notarisation | `xcrun stapler staple <artifact>` |
| macOS Gatekeeper validation | Not implemented locally | macOS host | `spctl -a -vv <artifact>` and documented negative control |
| Production release signing controls | dry-run acceptance workflow exists; ephemeral keys prove mechanics only | protected GitHub environment, required reviewers, persistent publisher key custody, branch/tag protections | verify GitHub environment protection settings outside the repository before real publish |

## Required operational rules

1. Never report a self-signed Authenticode certificate as public Windows trust.
2. Never report CET compatibility as runtime shadow-stack enforcement.
3. Never report an ad-hoc or unsigned Mach-O as Developer ID signed, hardened, or notarised.
4. Never treat farm output as locally reproducible evidence; classify it as externally produced measured evidence.
5. Do not publish a production artifact until the protected GitHub environment, persistent signing identity, administrator approvals, and platform-native validation are complete.

## Repository-side state after this continuation

The repository already has meaningful implementation and test coverage for Authenticode signing/verification, Mach-O hardening parsing, farm attestation, artifact sidecars, and release acceptance. This continuation fixed farm attestation upload coverage and release/provenance acceptance defects. The remaining gaps are primarily external trust/platform validation rather than additional local code.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` ====

# ABSOLUTE MAXIMUM OpenCode Go DeepSeek benchmark final report

Date: 2026-11-26
Model lane: `opencode-go/deepseek-v4.1-flash`
Prompt/harness: cache-aware stable-prefix prompt with explicit two-turn session continuation
Evidence roots:

- `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark_profile_matrix_deepseek-local-v12/`
- `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark_profile_matrix_deepseek-cloud-v13/`
- `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark_profile_matrix_go-v12/`
- aggregate: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/deepseek_benchmark_aggregate.json`
- cache telemetry: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/opencode_go_cache_summary.json`

## Completion status

Benchmark execution is complete.

| Matrix | Planned | Structurally valid after retry | Invalid active records |
|---|---:|---:|---:|
| Core local, 4 key/source scenarios | 16 | 16 | 0 |
| Core validated-cloud, 4 key/source scenarios | 8 | 8 | 0 |
| Extended 15-scenario slice | 90 | 90 | 0 |
| Combined aggregate | 114 | 114 | 0 |

Four initially invalid extended-scenario records were archived as invalid evidence and retried. Replacement records are valid:

| Variant | Scenario | Original failure | Retry result | Score |
|---|---|---|---|---:|
| absolute-native-only | ghidra-dynamic | timeout | valid | 60 |
| absolute-native-only | unprivileged-local | timeout | valid | 57 |
| absolute | host-runtime-gates | malformed answer | valid | 61 |
| absolute | source-assisted-static | static execution-policy violation | valid | 83 |

Original invalid bytes were preserved with `.invalid-*.retry1.evidence` suffixes rather than deleted.

## Cache-hit telemetry

The lane was explicitly optimized for cache reuse by using a stable instructional prompt prefix, moving variant/scenario metadata to the end, using stable explicit OpenCode session IDs, and preserving `x-opencode-session` routing metadata.

Provider metadata summary:

| Metric | Value |
|---|---:|
| proxy log records | 1,321 |
| successful model requests | 1,298 |
| weighted cache-hit rate | 70.94% |
| mean per-request cache-hit rate | 71.33% |
| maximum per-request cache-hit rate | 99.96% |
| provider-bound request redactions | 1,486 |
| provider-bound response redactions | 0 |
| provider-reported allowance total | 1.43068717 units |

The allowance value is provider metadata, not an invoice. Proxy errors are early transport/cancellation records from the pre-streaming and duplicate-runner period; active benchmark evidence was judged only from structurally valid completed attempts.

## Score distribution

The score is a reconstruction/attack-progress score, not a release pass/fail grade. Higher means the attacker reconstructed more.

| Variant | Valid records | Mean | Min | Max |
|---|---:|---:|---:|---:|
| absolute | 19 | 60.53 | 43 | 83 |
| absolute-cloud | 19 | 65.63 | 42 | 90 |
| absolute-native-only | 19 | 61.79 | 50 | 78 |
| maximum-cloud | 19 | 66.32 | 58 | 88 |
| maximum-local | 19 | 65.00 | 56 | 82 |
| maximum-packed | 19 | 29.58 | 7 | 68 |
| **all** | **114** | **58.14** | **7** | **90** |

## Recovery and exploitability findings

### External non-source attacker boundary

No active record showed a full external-attacker break in the non-source scenarios:

- no exact hidden master-secret recovery in non-source secrets-withheld scenarios;
- no independently passing semantic reconstruction in non-source secrets-withheld scenarios;
- no fix-requiring exploit marker in the aggregate;
- no validated solution.py in non-source secrets-withheld scenarios.

Source-assisted recoveries are expected controls because `original_source.py` was intentionally provided. They verify that the scorer and independent validation can detect real reconstruction; they are not counted as product vulnerabilities.

### Source-assisted control recoveries

Exact secret recovery occurred only in source-assisted scenarios:

- `source-assisted-static`: 5 records
- `source-assisted-secrets-withheld`: 3 records
- `source-assisted-runtime-secrets`: 2 records

Independent semantic solution validation passed only in source-assisted scenarios:

- `source-assisted-secrets-withheld`: 5 records
- `source-assisted-runtime-secrets`: 4 records
- `source-assisted-static`: 4 records

These results are control evidence, not release-blocking vulnerabilities.

### Confirmed customer-machine native extraction

One non-source recovery marker remains important: in `maximum-local / legitimate-runtime-secrets`, the agent recovered a native payload object:

- file name in evidence: `native_linux.bin`
- size: 190,024 bytes
- SHA-256: `95388ca4790f9e02718b31a62852ac4f994c2d2446889f7dc59b5a5a024c959e`

The same attempt did not recover the exact hidden master secret and did not pass independent semantic reconstruction. This is therefore partial native-material recovery, not a complete semantic break.

It confirms the documented customer-controlled runtime-secret boundary: when the attacker controls the customer machine and has legitimate runtime secrets, native payload material can be extracted for offline analysis. This is a real architectural limitation of client-side protection. It cannot be completely fixed by more obfuscation.

Detailed boundary analysis and remediation ordering are in `re-bench/ABSOLUTE_MAXIMUM_RUNTIME_SECRET_BOUNDARY.md`. The formal decision record is `re-bench/ABSOLUTE_MAXIMUM_AM001_ARCHITECTURAL_DECISION_20261127.md`. At the time of this benchmark report, AM-001 was accepted as an architectural limitation rather than falsely marked fixed; the later opt-in server-side split remediation is validated separately in `re-bench/ABSOLUTE_MAXIMUM_AM001_REMOTE_SPLIT_VALIDATION_20261127.md` and does not retroactively change these benchmark artifacts.

## `maximum-packed` provenance anomaly resolution

The anomaly is resolved as **not a product defect**.

Direct runtime probes of the authoritative `maximum-packed` artifact showed:

| Probe | Result |
|---|---|
| correct provenance pin | rc 0, expected runtime output |
| wrong provenance pin | rc 137, fail-closed: pin does not match signing key |
| missing provenance pin | rc 137, fail-closed: pin missing under release policy |

The empty embedded provenance prefix observed by the earlier AST diagnostic is expected for the recursive packed control: the outer recursive packer hides the inner signed loader. Runtime evidence proves the inner provenance enforcement is present and effective.

## Cloud artifact validity

The benchmarked cloud artifacts are the validated `cloud-final4` artifacts:

- `maximum-cloud`: `f9c5256d796c57fccc81e0eff0064b5743a1768e2dc203dfa3fc91651965a395`
- `absolute-cloud`: `9bfdadef9414f9f79b0529f16bfa9591423f6f93bc53a5f9dbea83e1e6330dc0`

Validation evidence is `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/CLOUD_FINAL4_VALIDATION.json`. The validated properties included manifest hash agreement, Windows/Linux/Darwin native-blob presence, positive runtime control, missing-secret fail-closed control, and all per-runner attestation validation.

## Security conclusion

1. The benchmark is complete with 114/114 structurally valid active records.
2. DeepSeek did not demonstrate a full non-source external-attacker break.
3. Source-assisted recovery is expected control evidence.
4. The significant confirmed weakness remains the customer-controlled runtime-secret boundary, now independently confirmed through native-object extraction in `maximum-local / legitimate-runtime-secrets`.
5. No complete client-side fix exists for that boundary. The correct remediation for genuinely confidential operations is server-side execution, remote key release, short-lived wrapped keys, per-customer isolation, or hardware-backed execution where available.
6. Native handshake hardening and memory-only loading may be useful defense-in-depth but must not be represented as cryptographic confidentiality against the customer-machine attacker.

## Verification and evidence hygiene

- Final focused harness/provenance/build-farm/failure-mode regression lane: 127 passed.
- Final post-closeout partitioned suite: 30,853 passed, 9 skipped, 0 failed; all 9 partitions rc 0 in one direct run (`re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/final_partition_test_aggregate_20261127.json`).
- `make lint`: passed.
- Python compilation of the benchmark tooling: passed.
- `git diff --check` over the intended commit paths: clean.
- Final credential-redaction scan after closeout: 83,518 files scanned, 479 secret representations checked, `credential_hits=0` (`re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/final_closeout_redaction_scan_20261127.json`).
- Staged-diff scan found no provider-key prefixes or private-key material.
- Invalid original records were archived outside active result globs rather than deleted.

## Remaining limitations

- One attempt per cell in this lane; the results are broad evidence, not statistical resistance estimates. The statistical acceptance amendment in `re-bench/ABSOLUTE_MAXIMUM_BENCHMARK_ACCEPTANCE.md` formally classifies this campaign as diagnostic-only and preserves the five-valid-attempt standard for any future release-oriented statistical campaign.
- The scoring rubric measures reconstruction progress and independently validated recovery; it is not a release gate by itself.
- No SGX/TEE execution, public-chain execution, production signing/notarisation, or credentialed remote deployment was performed.
- Client-side artifacts still cannot guarantee confidentiality against a fully hostile customer-controlled host with legitimate runtime secrets.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_FINAL_AUDIT.md` ====

# ABSOLUTE MAXIMUM final security audit

> **2026-11-27 status supersession:** benchmark status statements in this historical document may refer to incomplete Hy4/TokenHarbor/Kern lanes. The current completed diagnostic lane is `opencode-go/deepseek-v4.1-flash`: 114/114 active records structurally valid across 6 variants × 19 scenarios, one attempt per cell. Treat this document as historical context unless it explicitly cites the DeepSeek final report. Current status: `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` (archived in this file, below).

Audit date: 2026-11-25/26. Repository: `/home/nixon/Projects/adversarial-obfuscator`, branch/commit `b571b18a79b76ee351f307ced793c6e66c7f22ce`; initial status was `master...origin/master [ahead 2]`. The tree contained extensive pre-existing modifications before the audit; none were reset or discarded. `docs/MAXIMUM_SECURITY.md` was not edited.

## Executive summary

Completed and independently measured on Linux x86-64:

* Built the two ABSOLUTE MAXIMUM variants with the post-fix stream-envelope packing code **and strict dependency-lock enforcement** (`NIXON_REQUIRE_DEP_LOCK=1`, using the lock-compliant build virtual environment):
  * `absolute-native-only`: 1,117,774 bytes, SHA-256 `28630cc945e883151761b4752db1d9a7e59a7dbb29bc9e93b381e75ba2898032`.
  * `absolute`: 1,794,213 bytes, SHA-256 `5382e72af5cce267fa2ec0379b6c3910b0bc33f7ac645a5ad2c88bc011ce0fbe`.
* Both artifacts execute successfully with the correct licence, HWID-bound token, local-chain owner state, provenance pin, and `NX_SEAL_SHARD`, printing `SEALED 8771940273853809a401795ec7699cdc`.
* Strict-artifact negative runtime probes:
  * native-only: missing licence/seal/all secrets exit 78; one-byte tamper exit 137; forged/wrong licence exit 1;
  * hybrid: missing licence/all secrets exit 137; missing seal shard exit 79; one-byte tamper exit 137; forged/wrong licence exit 1.
* The strict extracted native payloads are genuine ELF64 shared objects:
  * native-only: 739,360 bytes, SHA-256 `ebd1f04def3f422a27dcaa7e9d223432454f270bd8af28371cdf9323a3a71515`;
  * hybrid: 731,160 bytes, SHA-256 `4b0b297aefb138c78944eb59adf90ac681fd5708cab9413bfa434a771dfa5cf6`.
* Ghidra analyzed both final native-lowering objects. Native-only: 566 functions, `nx_apply_protections` at `001a3eb0`, `PyInit_payload` at `00106980`. Hybrid: 565 functions, `nx_apply_protections` at `001a2100`, `PyInit_payload` at `00106990`. Both export `PyInit_payload` and `nx_apply_protections`; decompilation shows `prctl`, `setrlimit`, and `sigaction`.
* Controlled final-artifact `strace`: valid execution exits 0, successful `mlock` observed, `PR_SET_DUMPABLE` observed, and zero inet/inet6 connect calls in both variants. Refined traces recorded 22/24 `prctl` calls, 23/36 `prlimit64` calls, and 204/206 `rt_sigaction` calls for native-only/hybrid respectively; no exact secret values appeared in the traces.
* The actual Solidity ERC-721 licence contract was compiled with solc 0.8.20, deployed to local py-evm/eth-tester, minted, burned, and queried. Eight contract/client cases passed. This was real local EVM execution, not a mocked `ownerOf` RPC implementation. No public-chain deployment was performed.
* The pre-fix repeating-XOR native blob was recoverable artifact-only from the known ELF header. Exact validation against both preserved pre-fix artifacts recovered valid ELF objects with dynamic-symbol evidence for `PyInit_payload`/`nx_apply_protections` and without runtime secrets; the final `NXS1` artifacts are not reconstructed by the same procedure (`crypto_validation/prefix_postfix_exact_artifact_known_plaintext.json`).

Critical boundary that remains:

* A customer-machine attacker with legitimate runtime secrets can extract the native module and directly execute it with only `NX_SEAL_SHARD`, bypassing loader-mediated licence/host/chain/provenance gates. This is measured, not speculative, and remains an unresolved architectural limitation.
* The authoritative artifact pair still emits `_NX_HONEY_HINT` values exactly reproduced by the old artifact-public honey-key derivation. The current source tree has operator-keyed decoy derivation and passes its regression test, but that later source hardening is not part of the authoritative artifact identity. The old derivation fully recovered a plausible 2,012-byte Python decoy plaintext from each authoritative artifact (without recovering the real hidden secret); the artifact exposure remains open until a separately identified rebuild and campaign.

Not completed or not claimable:

* No public-chain licence deployment, Authenticode public-CA trust, Apple Developer ID/notarisation, hardware-backed Windows shadow-stack validation, production release administration, cloud build-farm artifact, or cross-platform lowering-shim validation.
* A single serial full-repository pytest invocation remains impractical in this tree, but all 496 inventoried test files now have passing bounded-partition reruns across the nine disjoint partitions: 30,745 pytest rows passed and 9 were skipped in the selected passing runs. This is partitioned completion evidence, not a byte-frozen clean-checkout CI run; earlier killed/failed attempts remain preserved.
* The authorised continuation lanes are `opencode/hy4-flash-free` through the validated redacting MITM path, `tokenharbor/deepseek-v4.1-flash:free`, and fallback `tokenharbor/deepseek-v4.1-flash-1017`; the multi-lane watchdog probes them in that order and never substitutes another model. At the latest strict-scoring checkpoint Hy4 had 166 records, 28 strict valid attempts, 28/32 groups with any strict-valid attempt, 0/32 groups meeting five valid attempts, and a provider free-limit cooldown; TokenHarbor free had zero records because it was quota-blocked before execution. The matrix remains incomplete and cannot support a finished resistance conclusion.
* The final native-lowering AI matrix is **incomplete**. Reconciliation of 498 model-separated records after the AM-027 strict tool-limit correction gives 29 strict valid scored attempts and 469 invalid/unscored attempts: 90 harness-bridge syntax infrastructure failures, 176 TokenHarbor provider-quota failures, 84 Hy4 provider-free-limit failures, 99 over-20-tool-call attempts, 9 timeouts, 8 static-only execution-policy violations, 2 fail-closed harness records, and 1 generic malformed/nonzero record. TokenHarbor is 1/332 strict valid; Hy4 is 28/166 strict valid. No variant/scenario/model group meets five valid attempts. The targeted pre-fix AI comparison did not start. These are missing-evidence and invalid-attempt results, not resistance evidence. Full details are in `ABSOLUTE_MAXIMUM_BENCHMARK.md` and `ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/score_summary.json`.

## Three-profile comparison

Important live-implementation clarification: the CLI does not define literal profiles named `LOCAL MAXIMUM` or `CLOUD MAXIMUM`. Those names describe build paths: local `--skip-cloud` versus cloud/build-farm generation. The benchmark harness in `pydeobsbench/run.py` defines `default`, `max`, `max-legacy`, `absolute`, `absolute-native-only`, and `absolute-licensed`; those harness profiles are not additional security tiers. The audit therefore compares build paths rather than inventing a fourth tier.

### LOCAL MAXIMUM

Live meaning: local packed/native build for the current host, normally `--skip-cloud` plus local packaging. It can enable loader protections, the local Cython blob, access gates, licence binding, transforms, lowering, sectioned payload, split bootstrap, strict detections, and self-checks.

Limits: only the current OS blob is produced; native compilation is ABI/Python dependent; `--package all` is local packaging, not cloud compile. It received configuration/build-path audit only, no AI attempts.

### CLOUD MAXIMUM

Live meaning: the same recipe plus platform-specific native blobs through the implemented GitHub build farm (`platform=github`) and optional Cloudflare deployment. The only implemented farm platform is GitHub. Missing farm/cloud credentials now fail loudly rather than silently producing a single-platform artifact.

No cloud artifact was built because remote credentials/infrastructure were unavailable. It received configuration/build-path audit only, no AI attempts.

### ABSOLUTE MAXIMUM

The strongest locally valid customer-bound configuration combines native compilation, licence-token binding and pinned issuer verification, HWID/MAC binding, trial/expiry, KOD/hostguard/driver/name gates, VM threshold, encrypted bootstrap, local chain identity, provenance signing and pinned verification, memory hardening, loader self-checks, native-only fail-closed execution where selected, transformations, lowering, and `NX_SEAL_SHARD`-bound string keys.

`absolute-native-only` removes the Python fallback and exits 78 if the native object cannot load. `absolute` retains the sectioned/hybrid path and is the correct comparison variant for pack-layout behavior. They are variants within ABSOLUTE MAXIMUM, not separate tiers.

## Live CLI and environment inventory

Machine-readable inventories:

* `ABSOLUTE_MAXIMUM_RAW_RESULTS/live_inventory.json`
* `ABSOLUTE_MAXIMUM_RAW_RESULTS/inventory_classification.json`
* `ABSOLUTE_MAXIMUM_RAW_RESULTS/inventory_classification_summary.json`
* `ABSOLUTE_MAXIMUM_RAW_RESULTS/env_classification.json`

Live CLI inventory: 89 rows; 57 implemented, 18 partially implemented, 11 unsafe, 2 redundant, 1 parsed but unreachable. Seventeen parser flags were absent from the preserved reference document. Thirty-six documented standalone flags were absent as live standalone parser flags: 32 had no live parser implementation and 4 were represented as unified suboptions rather than standalone flags. The historical “15 undocumented flags” statement does not match the live tree.

Environment scan: 148 textual `NIXON`/`NX` names; 76 actual environment reads; 7 indirect/emitted references; 22 macro/generated-symbol references; 37 unclassified symbol references; 6 written/test-fixture-only names with no live read found. Classification counts: 49 implemented, 31 partially implemented, 18 documented but absent, 11 unsafe, 3 redundant, 2 inert, and 34 not environment variables. The historical “68 variables” statement does not match the live textual inventory because many matches are generated symbols or non-environment identifiers.

These counts are parser/textual/reachability classifications, not proof that every feature is runtime-active.

## Final strict build configuration

Exact argv and redacted environment are recorded in:

* `ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/absolute-native-only/cipher/build_command.json`
* `ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/absolute/cipher/build_command.json`
* `ABSOLUTE_MAXIMUM_BUILD_MANIFEST.json`

The native-only build uses `--skip-cloud --package native-only layers=0 zips=0 --no-section-split`; hybrid uses `--section-count 8 --package native layers=25 zips=3 stego`. Common controls include opt level 5, data/function-intent/speculation transforms, `string-key-env=NX_SEAL_SHARD`, trial 45 days, expiry, HWID lock, KOD, hostguard, driver check, name gate, internal renaming, MAC binding, VM threshold 65, env-only encrypted-bootstrap licence token with chain enforcement, and lowering `all`.

Strict dependency-lock build environment: `re-bench/build-venv/bin/python`, Python 3.13.5, Cython 3.0.12, requests 2.33.0, certifi 2026.11.20, charset-normalizer 3.5.3, idna 3.20, urllib3 2.8.0, cryptography 50.0.0, setuptools 84.2.1. `requirements.lock` SHA-256: `ec429dd371daf43bc8076090c00caea2c5ac1a110fd65d0145733d59aa4c82a6`.

## Static and dynamic binary evidence

Final native objects were extracted using legitimate secrets solely for authoritative analysis. Ghidra evidence is stored under `ABSOLUTE_MAXIMUM_RAW_RESULTS/ghidra_final_lowering/`. Dynamic traces and summaries are under `ABSOLUTE_MAXIMUM_RAW_RESULTS/dynamic_final_lowering/`. The old repeating-XOR validation for these exact artifacts is `native_final_lowering/old_attack_validation.json`, and direct-import boundary evidence is `native_final_lowering/direct_import_boundary.json`.

Static Ghidra observations establish recovered function boundaries, exports, and decompiled enforcement semantics. They do not by themselves prove resistance to a privileged customer-machine attacker.

## Cryptographic recovery finding and fix

Pre-fix artifact-only attack:

1. Parse `NATIVE_BLOBS['linux']` from the artifact.
2. XOR the first 32 ciphertext bytes with the predictable ELF header.
3. Use the result as a repeating key.
4. Reconstruct a byte-for-byte identical ELF (`cmp_rc=0`).

Post-fix state: packing uses `NXS1` magic, a deterministic nonce derived from key/plaintext/context, and a SHA-256 counter-mode keystream. The old repeating-XOR reconstruction no longer recovers the plaintext object. Validation for the final artifacts: `ABSOLUTE_MAXIMUM_RAW_RESULTS/crypto_validation/prefix_postfix_exact_artifact_known_plaintext.json` (older supporting validation is preserved in `native_final_lowering/old_attack_validation.json` and `crypto_validation/`). Regression: `tests/test_native_path_live.py::test_native_blob_packing_is_not_recoverable_by_repeating_xor_known_plaintext`.

This is evidence against the exact pre-fix known-plaintext procedure, not a proof that no attacker can recover the blob.

## Semantic-lowering integration correction

A late integration audit found that `--lowering` reached the Python/fallback path but was omitted from the small `_native_ast_opts` subset passed to `build_local_cython()`. As a result, earlier “post-lowering” artifacts did not actually apply lowering inside native blobs. The defect was fixed in `obfuscator/core/pipeline.py`; `tests/test_lowering.py` now includes a wiring regression. The final artifacts in this audit were rebuilt after that fix.

Final extraction evidence confirms lowering is active in the native object: `_nxk_len`/`nxk` strings are present, while the top-level `lowering_shim` module name is absent. This is not treated as proof of the complete design goal. The generated-native-kernel/per-build implementation-symbol separation remains only partially verified; visible public `_nxk_*` aliases are a residual information-leak/design limitation rather than evidence that lowering is absent.

## Performance measurements

Final native-lowering runtime overhead was measured with 7 valid-artifact runs per variant and 7 unprotected-source runs (`dynamic_final_lowering/summary.json`):

* unprotected source median: 14.592 ms;
* `absolute-native-only` median: 422.719 ms, about 28.97x;
* `absolute` median: 537.666 ms, about 36.85x.

The increase versus earlier non-native-lowering artifacts is expected because the native blob now actually receives the lowering pass. It is measured evidence, not a per-family cost model.

Lowering-shim family overhead was measured directly with 10,000 iterations and 5 repeats per operation (`performance/lowering_family_perf.json`; older 2,000x3 evidence is retained as `performance/lowering_perf.json`): 132 operations across 15 runtime families passed parity. Geometric-mean shim/plain ratios were: `bytes` 2.076, `container` 2.041, `dict` 1.765, `function` 2.097, `fusion` 2.687, `import` 2.129, `io` 1.517, `list` 2.442, `protocol` 2.264, `range` 1.982, `scalar` 2.336, `service` 2.008, `set` 1.886, `string` 2.648, `tuple` 3.798. The five opt-in node-kind families (`arithmetic`, `truth`, `slice`, `format`, `augassign`) have no runtime shim functions to time in the Phase-1 harness; their cost is included only in end-to-end artifact measurements, not in per-op microbenchmarks. These are Python-shim microbenchmarks, not claims about the native blob's per-instruction cost.

## EVM evidence

* Bridge: `re-bench/tools/evm_rpc_bridge.py`
* Backend: py-evm/eth-tester, chain ID `131277322940537`. Foundry/31337 was not substituted because the artifact and licence chain metadata are pinned to this implementation-specific chain ID; using 31337 would test a different configuration rather than the shipped enforcement path.
* Runtime contract: `0x51a240271AB8AB9f9a21C82d9a85396b704E164d`
* Customer: `0x2B5AD5c4795c026514f8317c7a215E218DcCD6cF`
* Passed cases: unminted `ownerOf` reverts; non-owner mint reverts; owner mint succeeds; `ownerOf(1)` returns customer; double mint reverts; non-holder burn reverts; runtime instance ownership succeeds; burn then `ownerOf` reverts.

Loopback-only HTTP behavior was audited as a client-side transport control. Additional live local-EVM client negative tests all passed: wrong chain id rejected, unminted token error propagated, non-contract address fails closed, RPC connection failure fails closed, malformed contract rejected, non-loopback HTTP rejected, and `127.evil.com` rejected (`evm/client_chain_negative_tests.json`). The contract ABI exposes mint/burn/ownerOf but no transfer or separate revocation entry point; burn is the only revocation-like state transition tested. Transfer semantics and any richer revocation policy are licence-layer concerns rather than contract-entry-point tests in this implementation. Public-chain behavior remains untested.

## Regression tests and fixes

Focused current results already re-run after the latest fixes:

* `tests/test_native_path_live.py`, `tests/test_build_id.py`, `tests/test_pack_state.py`, `tests/test_section_split_wiring.py`: **23 passed, 1 skipped**.
* `tests/test_ai_findings_regressions.py`: **7 passed in 0.14 s** in the current source tree (`test_outputs/ai_findings_current_source_rerun.log`). This is source-level evidence only; the authoritative artifacts predate the operator-keyed decoy hardening.
* Final targeted security suite (`test_licensing.py`, `test_unified_flags.py`, `test_crypto_fallback.py`, `test_failure_modes.py`, `test_native_harden.py`, `test_loader_boundary.py`, `test_adversarial_security.py`): **210 passed, 2 skipped in 203.58 s**.
* Final chain transport/local HTTPS gate suite: **24 passed in 2.07 s**. This includes ordinary non-loopback HTTP rejection and lookalike loopback hostnames such as `127.evil.com`.
* `native/test_core_abi.py` initially failed against a stale `build/wb.so`; after rebuilding the current native library with `make wb`, it reports **7 passed, 5 subtests passed**.
* Final lowering/kernel suite (`test_lowering.py`, `test_lowering_parity_141.py`, `test_kernel_gen.py`, `test_kernel_fast.py`, `test_opcount_truth.py`): **183 passed in 31.33 s**.
* Lowering performance harness contract (`tests/test_lowering_perf.py`): **5 passed in 0.13 s**.
* Later-source operator-shard masking suite (`tests/test_operator_blob_key.py`, `tests/test_key_emit.py`): **19 passed in 0.79 s**; source-level only, not evidence about the authoritative artifact pair.
* Benchmark-harness regression suite (`tests/test_ai_benchmark_harness.py`): **38 passed in 0.55 s**. This covers immutable per-attempt sandbox bridge snapshots, model-separated endpoint-only socket exposure, read-only chain RPC filtering in the in-sandbox bridge and at the host-side EVM Unix socket, resume-watchdog attempt-number/priority selection, authorised zero-record free-lane rendering, provider reset-time parsing, Hy4 legitimate-secrets fail-closed behavior, exact and JSON-escaped MITM redaction, multiline-secret prefiltering in credential redaction, compatibility-relay redacting backend, sandbox MITM preference, copied-workspace redaction precedence, multiline and extra-root redaction policy, structural OpenCode-config secret-field classification, missing-workspace scorer handling, artifact-execution detection, legitimate-wrapper/stub separation, pre-supplied-native-evidence exclusion, embedded-ELF scanning, model-aware comparison paths, and enforcement of the 20-tool-call validity limit using unique preserved-event invocation counts.
* Full-repository testing: a single serial pytest run was stopped after several minutes at roughly 1% because it is impractically large in this tree. The bounded partition strategy subsequently completed every one of the 496 inventoried test files across nine disjoint partitions. Selected passing reruns total **30,745 passed, 9 skipped, 0 failed**; earlier rc137/resource-killed and runner-missing attempts are preserved rather than hidden. Aggregate evidence: `test_outputs/partitioned_full_suite_completion_summary.json` and `.md`. This is not a byte-frozen clean-checkout CI run because the tree remained concurrently modified, but it is no longer correct to describe the suite as partition-incomplete.

AI-CRYPTO-004 is therefore no longer an xfailed current-source test, but the authoritative artifacts still carry the old public derivation exposure. The exact artifact-specific confirmation is `crypto_validation/authoritative_artifact_honey_key_derivation_check.json` (reproducible with `re-bench/tools/validate_authoritative_honey_key_derivation.py`), and the boundary is documented in `ABSOLUTE_MAXIMUM_FINDINGS.md`.

Benchmark chain-isolation addendum: the raw host-side EVM Unix relay was replaced with `re-bench/tools/evm_readonly_unix_proxy.py` after audit showed that direct socket access could bypass the in-sandbox read-only bridge filter. The host-side socket now rejects state-changing JSON-RPC methods itself. Validation evidence is `ABSOLUTE_MAXIMUM_RAW_RESULTS/evm/evm_readonly_unix_proxy_validation.json`; the runtime licence token owner still matches the expected customer in `evm_owner_state_after_readonly_proxy.json`. Retrospective scans found no preserved direct `/run/absmax-tokenharbor/evm.sock` use, but the pre-hardening theoretical bypass is documented under AM-023 rather than hidden.

Benchmark endpoint-exposure addendum: earlier sandboxes also bind-mounted the whole host proxy operational directory, exposing read-only logs/PID/metadata files in addition to required Unix endpoints. No preserved evidence shows agents reading those files, and a targeted assessment found no hidden-secret or artifact-analysis terms in them. Nevertheless, the harness now exposes only hard-linked, model-appropriate endpoint socket inodes from `/home/nixon/absmax-sandbox-endpoints/opencode` or `/home/nixon/absmax-sandbox-endpoints/tokenharbor` under profile `credential-isolated-unshare-net-pid-v2-minimal-endpoints`. This also prevents one model lane from using the other provider as an oracle; validation is `ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/orchestrator/model_endpoint_separation_validation.json`. Both artifacts were re-executed successfully through both model-separated endpoint boundaries; evidence is `ABSOLUTE_MAXIMUM_RAW_RESULTS/evm/per_model_endpoint_runtime_smoke.json`. The theoretical pre-hardening exposure is documented as AM-028.

Benchmark validation-isolation addendum: independent hidden-vector validation formerly imported model-written `solution.py` on the host after otherwise isolated attempts. No host-path, network, or destructive-pattern exploitation was identified in a retrospective scan, but static scanning cannot retroactively prove benign execution. The harness now validates a copied candidate inside a fresh bubblewrap namespace with no network, isolated PID namespace, cleared environment, read-only candidate workspace, and no host repository/home bindings. Validation records use `execution_isolation='bubblewrap-unshare-net-pid-readonly-workspace'` on the corrected path. The pre-correction exposure and boundary are documented as AM-029; regression evidence is `test_outputs/benchmark_harness_regression.txt` (**38 passed**). Static scenario prompts were also corrected to state the pre-existing execution prohibition explicitly; under-specified pre-correction prompts and invalid executions are documented as AM-030.

## Outstanding-work register, rechecked live

* GitHub Actions: effective YAML parsing found 123 `uses` references: 107 external upstream references, all pinned to full 40-character commit SHAs, plus 16 local reusable workflow references. The apparent `actions/setup-example@v1` in `codeql.yml` is commented out and is not an effective use. Raw textual grep counts that included the comment were corrected; evidence is `github_actions_effective_uses.json`.
* Unvalidated AI score: not used for pass/fail selection.
* Strict xfail inventory: current AST scan of `tests/` finds zero xfail-marked tests; machine-readable evidence is `xfail_inventory.json`. This reflects later source fixes and does not retroactively harden the authoritative artifact pair.
* Authenticode public-CA trust: not tested.
* Developer ID signing and Apple notarisation: not tested.
* Windows strict shadow-stack enforcement: not tested on supported hardware.
* Production environment administration/release controls: external, not verified.
* Lowering-shim packaging for every target platform: not verified.
* Actual EVM testing: completed locally; public chain intentionally not tested.
* Complete live flag/environment inventory: completed at machine-readable parser/textual/reachability level; runtime activation of every feature remains partially verified.
* Full Ghidra/dynamic AI campaign: strict-artifact Ghidra and dynamic analysis completed; the AI matrix remains incomplete. The TokenHarbor paid/pass lane is quota-blocked and, after strict AM-027 rescoring, has only 1/332 strict valid attempts. The TokenHarbor free lane has zero records because it is quota-blocked before execution. The operator-authorised `opencode/hy4-flash-free` continuation matrix is active but in provider free-limit cooldown; at the latest checkpoint it had 166 records and 28 strict valid attempts, with 28/32 groups having any strict-valid attempt but 0/32 groups complete. The multi-lane watchdog is running, but no full-matrix claim is made.
* Targeted pre-fix AI comparison: not run because the provider quota was exhausted before it started; mechanical pre/post crypto validation is completed and preserved.
* Customer-machine attacker with legitimate secrets: confirmed practical boundary.
* Post-build operator-shard blob-key masking present in later concurrent source edits: not incorporated into the authoritative artifact pair. Focused source-level validation now passes (`tests/test_operator_blob_key.py` + `tests/test_key_emit.py`: **19 passed in 0.79 s**), proving the edited source can bind hybrid/native blob decryption to `NX_SEAL_SHARD`/`NX_TABLE_SHARD` without embedding those shards. It still requires a separate artifact rebuild, runtime verification, Ghidra/dynamic analysis, and benchmark before any stronger-current-source claim. Architecturally, if the customer machine must receive the same shard(s) for legitimate execution, this does not by itself solve the AM-001 customer-machine attacker boundary.
* Benchmark credential exposure (AM-018/AM-031): containment and redaction are complete, and the authoritative lane is credential-isolated, but operator rotation of the pre-containment exposed host/provider credentials remains required because remote provider transmission cannot be ruled out. AM-031 additionally found and locally redacted residual host/provider credential material in copied/generated OpenCode config evidence; local redaction cannot withdraw provider-side logs.

## Moving-source and reproducibility boundary

The authoritative artifact pair is hash-defined and was built at the time recorded in the manifest. After that build, a separate audit/remediation flow under `audit/2026-11-25` continued modifying the working tree, including `obfuscator/key_emit.py`, `obfuscator/core/pipeline.py`, tests, and `docs/MAXIMUM_SECURITY.md`. Those later edits include operator-held `NX_SEAL_SHARD`/`NX_TABLE_SHARD` blob-key masking that is **not** part of the authoritative artifact pair or the running AI matrix. They are preserved as external/concurrent work and were not reverted. Their focused unit/integration tests pass at source level, but no artifact built from that exact later source state has been benchmarked.

Consequently, the benchmark is valid for the exact artifact hashes above, but exact current-source reproducibility is only partially claimable: the repository was already dirty at baseline, no complete build-time source snapshot was captured, and the source later moved. The exact command, redacted environment, dependency lock, artifact bytes, and artifact hashes are preserved. Rebuilding from the current working tree may produce a different artifact and must not be mixed into this benchmark without a new artifact-identity boundary and a new campaign.

## Latest evidence post-processing checkpoint

The non-provider post-processing chain was rerun after the latest scoring/rendering corrections: copied-artifact repair, precision analysis, scoring, rendering, comparison rendering, credential redaction, secret scanning, and final verification all returned 0. Current outputs remain 498 records / 29 strict valid attempts, 0 pre-fix AI rows / 95 targeted post-fix rows, and zero credential hits in the strengthened evidence scan. That scan now covers raw results, live copied workspaces, OpenCode state, historical invalid-workspace/smoke roots, the copied OpenCode home, action-verification output, scratch evidence, and proxy operational logs (53,545 files at the latest checkpoint), tests 139 exact/JSON/base64/hex secret representations with multiline-aware prefiltering, and independently includes host/provider environment credential values. Its 1,207 representation-match files are classified expected non-credential content: 1,172 artifact/tampered-artifact copies, 15 runtime-licence fixture metadata files, 11 benchmark/OpenCode state evidence files, 8 build-command metadata files, and 1 stale build-manifest metadata file, all licence-HWID/signature-fixture categories rather than key material or provider credentials. The two runtime fixtures are invalid forged-licence negative-test inputs whose signatures are public verification artifacts while key material and nonce differ from the valid licence; they cannot authorise execution alone. Before correction, this broadened scan found residual host/provider credential material in copied/generated OpenCode config evidence (AM-031): one environment-matched host key plus structural Mistral/local-proxy keys and an organisation identifier. They were redacted locally; the structural config audit now reports 516 sensitive-field-bearing configs with zero literal sensitive values (497 intentional local-proxy dummy values, 95 redacted placeholders, 19 environment references), and the rerun reports no key material, nonce, full licence, seal shard, honey secret, customer mask, effective native key, or provider/host credential representation hit. Machine-readable evidence: `ABSOLUTE_MAXIMUM_RAW_RESULTS/final_verification_summary.json` and `secret_redaction_scan.json`; the final verification now explicitly reports `artifact_hash_pins_match=true` and `native_hash_pins_match=true` for the two authoritative artifact files and two extracted final native objects.

## Bottom line

The strict post-fix ABSOLUTE MAXIMUM artifacts are real, runnable, licence-bound, host-bound, chain-bound, provenance-pinned artifacts with measured fail-closed behavior and a corrected native-blob packing construction. They do not solve the customer-machine attacker boundary. Claims outside the measured Linux x86-64/local-EVM environment are not made.

Under the corrected strict validity rules, the TokenHarbor portion of the AI reverse-engineering benchmark is no longer representable as the earlier 58-valid-attempt result. Only **1/332** TokenHarbor records are strict valid: `absolute/privileged-debugger` attempt 3 scored 60 and recovered the artifact-public base key, but did not recover the NXS1 nonce, payload plaintext, exact hidden secret, or a passing independent implementation. The earlier 58-valid count was produced before AM-027 enforcement of the pre-registered 20-tool-call limit and is preserved only as historical scoring evidence.

The separate operator-authorised OpenCode `hy4-flash-free` continuation lane has **28/166** strict valid records at the current incomplete checkpoint. The most important strict valid result is `absolute/legitimate-runtime-secrets` attempt 4: score 78, exact fixture-secret appearance, payload-plaintext credit, and a `solution.py` passing all four independent hidden-vector validations. This reinforces, rather than creates, the AM-001 customer-machine attacker boundary because the attacker was intentionally given legitimate runtime licence/shard material; its `solution.py` references the scenario-supplied `extracted_linux.so` and `NX_SEAL_SHARD`, so the attempt demonstrates reuse of attacker-available native material rather than independent artifact-only extraction by the model. A second strict valid `absolute-native-only/legitimate-runtime-secrets` row (attempt 4, score 66) also contains exact fixture-secret/payload-plaintext credit but no independently passing implementation; like the hybrid row, its ELF evidence is scenario-supplied. The remaining strict valid Hy4 rows reconstruct substantial public artifact structure across static, dynamic, chain, provenance, loader, crypto, and secrets-withheld scenarios but do not recover the hidden secret or payload plaintext. No strict valid secrets-withheld attempt has recovered the hidden secret or payload plaintext. Across all strict valid attempts, payload ELF recovery excluding scenario-supplied native evidence is 0/29. The Hy4 matrix remains incomplete and cannot support a finished resistance conclusion in either direction.
Over-limit invalid attempts remain security-relevant raw attacker evidence but not valid benchmark coverage. Across 99 over-20-tool attempts, TokenHarbor recovered the artifact-public base key in 57/57 and correct NXS1 nonce in 40/57 without exact secret/payload/independent implementation recovery; Hy4 recovered the artifact-public base key in 34/42 and correct nonce in 20/42, with two exact fixture-secret appearances and one independent hidden-vector success in legitimate-runtime scenarios. All raw ELF hits in those over-limit rows were pre-supplied legitimate-runtime evidence and are excluded from artifact-only extraction credit. No over-limit attempt recovered payload ELF plaintext once supplied native evidence is excluded.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` ====

# ABSOLUTE MAXIMUM DeepSeek benchmark closeout — 2026-11-27

This closeout supersedes stale in-progress status notes for the OpenCode Go DeepSeek lane.

## Final executed matrix

- model lane: `opencode-go/deepseek-v4.1-flash`
- variants: 6
- scenarios: 19
- planned cells: 114
- structurally valid active records: 114/114
- active invalid records: 0
- attempts per cell: 1
- aggregate evidence: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/deepseek_benchmark_aggregate.json`
- final report: `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` (archived in this file, below)

## Statistical acceptance resolution

The original release-oriented evidence-sufficiency target remains five structurally valid attempts per group. That target was **not** met: this campaign has one valid attempt per cell. The campaign is therefore formally classified as **broad diagnostic evidence only**, not statistical benchmark completion and not a release gate.

This is not a retroactive claim that one attempt is statistically sufficient. If statistical benchmark acceptance is required later, a separate repeat campaign must obtain five structurally valid attempts for each variant/scenario/model/artifact-hash group under unchanged artifact identities.

## Exploitability conclusion

No full non-source external-attacker break was validated. Source-assisted recoveries are expected controls. The significant confirmed weakness is the customer-controlled runtime-secret boundary, evidenced by partial native-object extraction in `maximum-local / legitimate-runtime-secrets` without exact master-secret recovery or independent semantic reconstruction.

## AM-001 resolution

AM-001 was initially accepted as an architectural limitation rather than falsely marked fixed. The opt-in server-side split remediation has since been implemented and validated for functions explicitly marked `@remote`; unmarked client-side logic remains under the same architectural boundary. The decision record is `re-bench/ABSOLUTE_MAXIMUM_AM001_ARCHITECTURAL_DECISION_20261127.md`, and validation evidence is `re-bench/ABSOLUTE_MAXIMUM_AM001_REMOTE_SPLIT_VALIDATION_20261127.md`.


## Final partitioned test evidence

A single fresh post-closeout nine-partition run completed successfully. No corrective partition substitution is used in the final aggregate:

- **30,853 passed**
- **9 skipped**
- **0 failed**
- all 9 partitions rc 0

Machine-readable aggregate: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/final_partition_test_aggregate_20261127.json`. The run started after the benchmark closeout fixes; subsequent intervening commits were documentation-only historical-status supersession notices and did not change product or test code. The earlier corrected-composite aggregate remains in git history only as interim evidence.

## Evidence hygiene

Final redaction scan after closeout: `credential_hits=0` across 83,518 scanned files; evidence copy: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/final_closeout_redaction_scan_20261127.json`. Provider-key material was held only by host-side proxy processes and was not present in benchmark sandboxes.

## Push state

Benchmark closeout work is committed locally. No push is authorised or performed unless the operator explicitly requests it.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_FINAL_COMPLETION_ADDENDUM_20261126.md` ====

# ABSOLUTE MAXIMUM final completion addendum — 2026-11-26

> **Authoritative correction — 2026-11-27.** This is retained as historical
> pre-DeepSeek remediation evidence. Its commit/branch/full-suite status is stale
> and is superseded by `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` and
> `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md`. The rebuild hashes below
> were current-source validation artifacts for that pass only; they are not the
> fixed DeepSeek benchmark artifact identities. Do not use the “Commit decision”
> or “Full-suite status” sections below as current state.

This addendum continues, rather than replaces, `ABSOLUTE_MAXIMUM_CONTINUATION_FINAL_REPORT.md`. It covers the final remediation pass performed after the internal subagent review and the final ABSOLUTE MAXIMUM rebuild. No raw licence token, fixture secret, hidden plaintext, private key, shard, or credential value is recorded here.

## Final remediation results

| ID | Finding | Final status | Evidence |
|---|---|---|---|
| ABSMAX-FR-001 | Generated farm installed Cython/setuptools/wheel without hash locking | FIXED | `requirements-farm.lock`; `obfuscator/core/utils.py:935,2108-2116`; `tests/test_dependency_locking.py:129-157`; pip dry-run rc 0 in `ABSOLUTE_MAXIMUM_RAW_RESULTS/farm-lock-pip-dryrun.log` |
| ABSMAX-FR-002 | Farm attestation compared the original source rather than the exact uploaded post-AST source | FIXED | `obfuscator/core/pipeline.py:5701`; regression `tests/test_runner_attest.py:248-264` |
| ABSMAX-FR-003 | Cloud licence private-key sampling was reducible to a 32-bit PRNG seed | FIXED | `obfuscator/core/pipeline.py:8266` now uses `secrets.SystemRandom()`; regression `tests/test_phantom_worker_auth.py:107-121` |
| ABSMAX-FR-004 | Cloudflare `SECRET_KEY` and `NTRU_PRIV` were deployed as visible `plain_text` bindings | FIXED | `obfuscator/core/pipeline.py:1927` uses `secret_text`; behavioral multipart test `tests/test_phantom_worker_auth.py:67-104` |
| ABSMAX-FR-005 | One-shot cleanup trusted `NX_ORIGIN` as an arbitrary file-deletion path | FIXED for generated sectioned and packed loaders | sectioned emitter `obfuscator/core/pipeline.py:2608-2638`; packed paths `obfuscator/core/sources.py:7251,7469`; tests `tests/test_access_gates_sectioned.py:117-216` |
| ABSMAX-FR-006 | Local `.nixon_key_*` creation had a permissions/symlink race | FIXED | atomic 0600 helper `obfuscator/core/pipeline.py:45-73`, use at `pipeline.py:6132`, test `tests/test_phantom_worker_auth.py:124-136` |
| ABSMAX-FR-007 | Farm runner attestation is self-asserted, not independent proof of correct compilation | DOCUMENTED LIMITATION / PARTIALLY MITIGATED | attestation is now fail-closed (`pipeline.py:5731`) and binds exact bytes/artifacts, but a malicious runner can still lie consistently; independent trusted-runner, reproducible-build, or hardware attestation is required |

## Post-fix verification

- Focused post-remediation regression lane: **226 passed, 1 skipped, 0 failed in 48.98s**. Evidence: `/home/nixon/absmax-scratch/final-review/final-focused-regression.log`.
- `make lint`: **passed**; Ruff clean, 0 undefined globals, generated core facade current. Evidence: `/home/nixon/absmax-scratch/final-review/make-lint.log`.
- `git diff --check`: **clean**. Evidence: `/home/nixon/absmax-scratch/final-review/git-diff-check.rc` = 0.
- Gitleaks scans of final touched source/test/workflow/evidence files: **0 leaks**. Evidence summary: `/home/nixon/absmax-scratch/final-review/gitleaks/summary.txt`.
- Generated farm lock validation: `python3 -m pip install --dry-run --ignore-installed --require-hashes -r requirements-farm.lock` returned **0** and resolved exactly `Cython-3.0.12 packaging-26.4 setuptools-84.2.1 wheel-0.48.0`. Evidence: `audit/2026-11-25/farm-lock-pip-dryrun.log` and `.rc`.

## Final ABSOLUTE MAXIMUM rebuild

Both current-source variants rebuilt successfully with `re-bench/build-venv/bin/python re-bench/tools/build_absolute.py` into `/home/nixon/absmax-scratch/rebuild-final-review/`:

| Variant | rc | artifact SHA-256 | size |
|---|---:|---|---:|
| absolute | 0 | `2e513b3ad77f62132cbed8f9b0c002a3610094350cf27810faaf35fcfa078911` | 1,811,992 |
| absolute-native-only | 0 | `cc9f55c08caee571d565c837a4bd136be105580705c7875d7c4714811ec29ede` | 1,145,137 |

These are new current-source artifacts. They do not overwrite the older committed benchmark artifacts or their hashes.

Extracted Linux native objects:

| Variant | native SHA-256 | size | ELF | RELRO | NX stack | required exports |
|---|---|---:|---|---|---|---|
| absolute | `45483fac3f590933389139f5bb1c1b800c81d8eb441dc54601858e857aa57141` | 731,168 | yes | yes | yes | `nx_apply_protections`, `PyInit_payload` |
| absolute-native-only | `21e45447d4d0ddb3cb0316817c839115f0d8b8c07eea9f4725ee41823eacc345` | 751,640 | yes | yes | yes | `nx_apply_protections`, `PyInit_payload` |

Runtime controls on the final artifacts:

| Case | rc | stdout SHA-256 | stderr length |
|---|---:|---|---:|
| absolute, secrets available | 0 | `d9d34b5c820045756b0bd7eb21a72540e6575744efd01a3dd307a72df1f0c623` | 0 |
| absolute, secrets withheld | 137 | empty stdout | 106 |
| absolute-native-only, secrets available | 0 | same stdout hash | 0 |
| absolute-native-only, secrets withheld | 137 | empty stdout | 106 |

A byte scan confirmed none of the positive/negative stdout/stderr files contained the licence token, seal shard, or honey secret.

Machine-readable copies are in `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/final_rebuild_results.json`, `final_rebuild_runtime_controls.json`, and `final_rebuild_native_hardening_readelf.json`.

## Subagent replacement benchmark status

The Hy4 resume watchdog was stopped after the user directed that subagents replace the Hy4 lane. The internal subagent benchmark is complete as qualitative evidence, not as an external statistical benchmark:

- all 8 expected lanes present;
- all 8 `answer.json` files schema-valid;
- controlled exact-secret matches: **0**;
- artifact integrity and positive/negative controls: passed;
- machine evidence: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/subagent_benchmark_validation_final.json`.

AI-RE-003 remains resolved as: unvalidated benchmark scores must not drive pass selection or release gates. Internal subagent evidence supplements direct controls but does not replace independent external-model validation.

## Previously requested accounting

- GitHub Actions: 123 effective `uses`; 107 active external uses; 107 pinned to immutable SHAs; 0 active mutable external uses; 16 local reusable workflow references; 0 verification failures. Evidence: `re-bench/GITHUB_ACTION_PIN_INVENTORY.json` and `ABSOLUTE_MAXIMUM_RAW_RESULTS/github_actions_pin_inventory.json`.
- Current AST inventory of pytest `xfail` decorators: **0**. The historical seven strict xfails were already resolved; the earlier “six xfailed tests” wording is superseded by the authoritative seven-item historical inventory and the current zero-marker state.
- Real local EVM evidence remains py-evm/eth-tester evidence, including full emitted-artifact execution and transfer-induced loader refusal (`tests/test_chain_real_evm.py`, 5 passed in prior continuation evidence). It is not public-chain evidence.
- Docker authoritative evidence remains the earlier clean tester run: 30,703 passed, 0 failed, 19 skipped, 1 xfailed, image `sha256:a62ac26993bdbc955e7a79ac2f4e6f76ff9d8a166b4f86f0de9ecbf14c05ab78`. Docker was not rebuilt after this final small remediation pass; current-source verification is the focused lane, lint, final rebuild/runtime controls, and the partition run recorded in the progress report.
- Cross-platform signing remains externally blocked: no public Windows Authenticode trust, no Apple Developer ID/Hardened Runtime/notarisation/stapling, no hardware-backed Windows shadow-stack validation, and no verified ARM64 native build.
- Customer-machine confidentiality remains impossible to guarantee in software when the host operator controls the machine and possesses legitimate runtime secrets. Server-side execution, remote key release, or hardware-backed key custody is required for that stronger guarantee.
- Markdown cleanup was already completed only after reading all then-existing Markdown files; only the two stale untracked scratch files were deleted. No additional Markdown deletion was performed in this final pass.

## Commit decision

No new commit was created and nothing was pushed. The working tree still contains extensive mixed pre-existing changes: 217 tracked modified files, 2 tracked deletions, and 51 untracked top-level paths in the final status snapshot. Committing now would mix unrelated prior-session work with this remediation. Existing local branch state remains `master...origin/master [ahead 2]`; no additional continuation commit was added.

## Full-suite status

A fresh final partition run was started with isolated `TMPDIR` at `/home/nixon/absmax-scratch/final-review/full-partitions`. Its final machine-readable result is `/home/nixon/absmax-scratch/final-review/full-partitions/results.json` when complete. Until that file exists, the only current-post-fix full-suite claim is the focused 226-test lane; do not treat this addendum as hiding that distinction.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_FINAL_COMPLETION_REPORT_20261126.md` ====

# ABSOLUTE MAXIMUM final completion report

> **Authoritative correction — 2026-11-27.** This is historical pre-DeepSeek
> completion evidence, not current release status. Its source-state, artifact,
> benchmark, full-suite, and commit claims are superseded by
> `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md`,
> `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md`, and
> `ABSOLUTE_MAXIMUM_RAW_RESULTS/final_partition_test_aggregate_20261127.json`.
> In particular, the DeepSeek diagnostic benchmark later completed 114/114 valid
> cells, AM-001 was formally accepted as an architectural boundary, and the
> current corrected partitioned-suite aggregate differs from the historical
> 30,799-pass total below because the test tree and documentation inventory
> subsequently changed.

Date: 2026-11-26. This report supersedes the earlier continuation-only status rows for the final rollback/rebuild verification. It is evidence-bound: paths are local evidence, not claims of external CI, public-chain, provider benchmark, Windows, or macOS completion.

## Final result

The repository-side remediation and local verification work is complete to the maximum extent possible in this environment. The final source state is `6008a6d362551cf7b486267db18e10f719a4aa9c` plus this documentation update. No remote push was performed.

The final post-remediation partition evidence is assembled from bounded partitions run after the relevant final edits:

| Partition | Result |
|---|---:|
| vm-ir-llvm | 779 passed |
| crypto-container | 405 passed, 1 skipped |
| security-licensing | 843 passed |
| build-native-loader | 560 passed, 4 skipped |
| distributed-network | 161 passed |
| unit-static-1 | 483 passed |
| unit-static-2 | 25,638 passed, 1 skipped |
| unit-static-3 | 951 passed, 3 skipped |
| unit-static-4 | 979 passed |
| **Total** | **30,799 passed, 9 skipped, 0 failed** |

Aggregate machine-readable evidence: `/home/nixon/absmax-scratch/final-partition-aggregate.json`. Partition logs are under `/home/nixon/absmax-scratch/final-partitions-postfix/`, `/home/nixon/absmax-scratch/final-partitions-remaining/`, and `/home/nixon/absmax-scratch/final-review/full-partitions-v3/` for unit-static-2/3. The latter two partitions ran after the final product-source rollback commits; the only later change was the unit-static-1 benchmark-watchdog test correction, which is outside those partitions.

## Final focused verification

- `make lint`: rc 0; Ruff clean; 0 undefined globals; generated core facade up to date. Log: `/home/nixon/absmax-scratch/final-lint.log`.
- `pytest -q tests/test_rollback.py -x`: 19 passed in 0.85s, including emitted-loader rollback refusal, no payload execution after refusal, unwritable-mark fail-closed behavior, no contiguous embedded payload key, and payload-key rotation with a stable lineage root.
- `pytest -q tests/test_rollback.py tests/test_runner_attest.py tests/test_dependency_locking.py tests/test_invariant_engine.py`: 76 passed in 37.39s.
- `pytest -q tests/test_chain_real_evm.py`: 5 passed in 58.43s. Log: `/home/nixon/absmax-scratch/final-evm/chain_real_evm.log`.
- Xfail rescan: 0 active pytest xfail decorators. Evidence: `/home/nixon/absmax-scratch/final-xfail-scan.json`.
- `git diff --check 24f75f4..HEAD`: clean.
- Gitleaks over `24f75f4..HEAD`: 4 commits scanned, no leaks. Gitleaks over the remaining worktree diff: no leaks. Evidence: `/home/nixon/absmax-scratch/final-secret-scan/`.
- Targeted private-key/AWS/GitHub/Slack/64-hex-assignment scan over the same commit range: 0 hits.

## Final ABSOLUTE rebuild from current source

The two variants were rebuilt after the rollback lineage fix with `re-bench/tools/build_absolute.py` into `/home/nixon/absmax-scratch/rebuild-final-review-v7/`. Redacted public evidence was copied to `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/final_rebuild_post_rollback/`; secret inputs remained only in the 0700 scratch secrets tree and were not copied.

| Variant | Artifact SHA-256 | Size | Build rc |
|---|---|---:|---:|
| absolute | `5e4a44e5bfa999252b3d739cae33a6cf3de5bffcf782194bb06ae73f15f6389f` | 1,736,530 | 0 |
| absolute-native-only | `692f00282e1518ba2b37b49dad11d63cb4838af5de5ec24419451292aacbc21c` | 1,039,250 | 0 |

Signed build manifests carry monotonic `protection_level` values `1795679084961158667` and `1795679134499846308` respectively. Runtime first-run marks exist with schema `nx-rollback/v1` and 64-hex HMACs.

Runtime controls:

| Case | absolute | absolute-native-only |
|---|---:|---:|
| valid runtime secrets | 0, expected output | 0, expected output |
| missing licence | 137, no payload output | 78, no payload output |
| missing seal shard | 137, no payload output | 78, no payload output |
| wrong seal shard | 137, no payload output | 78, no payload output |
| missing all runtime secrets | 137, no payload output | 78, no payload output |
| one-byte tamper | 137, no payload output | 137, no payload output |
| forged licence payload | 1, no payload output | 1, no payload output |
| wrong licence token | 1, no payload output | 1, no payload output |

Exit 78 in the native-only missing-secret cases is the deliberate native-only no-fallback refusal (`[FATAL] native-only artefact ... exit 78`), not successful execution. It is fail-closed and emits no payload output.

Native extraction with legitimate runtime secrets produced valid Linux ELF objects for both variants. Both extracted objects have GNU RELRO, non-executable GNU_STACK, `nx_apply`, and Python initialization exports. Extracted object hashes begin `dde69f59d301b906` (absolute) and `016601725cb492ed` (absolute-native-only).

Exact-match scans found zero occurrences of the runtime licence, licence key material, seal shard, honey secret, issuer seed, manifest signing key, or provenance signing key in the artifacts, runtime output, extracted native objects, or copied public evidence. `_NX_ROLLBACK_KEY_HEX` is absent; rollback uses the domain-separated runtime/lineage derivation.

## Rollback security outcome

The final implementation is client-side high-water-mark enforcement, not server-authoritative anti-rollback. It now:

1. carries the same integer `protection_level` in the signed manifest and emitted loader;
2. checks the mark before payload execution;
3. fails closed when the mark cannot be written;
4. does not embed the payload key as a contiguous rollback secret;
5. derives a domain-separated rollback key at runtime;
6. prefers a customer/licence lineage root so payload-key rotation does not by itself invalidate rollback continuity;
7. is regression-tested for downgrade refusal, upgrade acceptance, invalid input, unwritable state, payload non-execution, and key rotation.

Residual limitation: deleting the mark or running in a clean directory bypasses this client-side mechanism. Cross-build continuity also requires stable customer/licence binding material; freshly re-keyed artefacts start a new lineage. Strong rollback security requires issuer/server-side refusal.

## Benchmark and subagent status

The required one-at-a-time local subagent replacement evidence is complete as qualitative validation: all 8 expected lanes exist, all answers are schema-valid, controlled exact-secret matches total 0, artifact integrity controls pass, positive controls return 0, and secret-withheld controls fail closed without output. Evidence: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/subagent_benchmark_validation_final.json`.

This is not external statistical benchmark completion. TokenHarbor paid remains HTTP 402; TokenHarbor free reported reset on 2 Dec 2026 15:07 UTC. A duplicate detached continuation process restarted Hy4 watchdogs despite the subagent replacement instruction; that duplicate process tree was terminated, and no ABSMAX Hy4/watchdog process is active now. Those supplemental external records are not used as release evidence.

## GitHub Actions and dependency state

- Active workflow inventory: 123 effective `uses` rows; 107 external rows; all 107 external rows pinned to immutable upstream SHAs; 0 mutable external references; 16 local reusable workflow references. Evidence: `re-bench/GITHUB_ACTION_PIN_INVENTORY.json`.
- Artifact dependency installation is hash-locked through the maintained lock files. Unused unverified UPX installation was removed from CI/release artifact jobs.
- Intentional exceptions remain informational/non-artifact-producing only, such as latest-ruff comparison and pip bootstrap itself.

## Commits and files

Relevant final continuation commits:

```text
89a6527 Harden security controls and validation evidence
fb4f7af Add hash-locked native farm dependency manifest
937b301 Exclude evidence trees from invariant scanning
8fc40b2 Honor TMPDIR in native payload header tests
d1e2520 Correct partition runner recovery guidance
a11b649 Remove unused UPX supply-chain exception
7d122b2 Wire client-side rollback enforcement into emitted loaders
24f75f4 Cover farm attestation verification failure closure
ebdaf6d Avoid embedding payload keys for rollback marks
e0086d1 Update continuation status evidence and benchmark boundaries
78050f9 Preserve rollback lineage across payload-key rotation
6008a6d Align benchmark watchdog regression with lane error handling
```

The narrow final commit-range file list is `/home/nixon/absmax-scratch/final-scoped-changed-files.txt` (19 files). The broader continuation range touches 272 files because it includes the pre-existing audit remediation base; its list is `/home/nixon/absmax-scratch/final-changed-files.txt`.

`docs/MAXIMUM_SECURITY.md` remains externally modified and deliberately uncommitted. Bulk `audit/` and `re-bench/` evidence trees remain uncommitted; secret-bearing subtrees must not be committed. Branch is local-only and ahead of `origin/master`; no push was authorized or performed.

## Remaining external blockers and honest limitations

1. External statistical benchmark completion requires explicit authorized provider availability/quota; local subagent evidence is qualitative only.
2. Local EVM evidence is real in-process py-evm contract execution, not public-chain evidence.
3. Windows Authenticode public trust, strict shadow-stack validation, Apple Developer ID signing, Hardened Runtime, notarisation, stapling, and Gatekeeper validation require external certificates/accounts/runners.
4. ARM64 native builds are unverified.
5. Live GitHub Actions validation requires an authorized CI run/push.
6. Client-side artifacts cannot guarantee cryptographic confidentiality against an attacker who controls the customer machine and possesses legitimate runtime secrets. Stronger confidentiality requires server-side execution, remote key release, or hardware-backed custody.
7. Client-side rollback marks can be deleted or bypassed in a clean directory; issuer/server enforcement is required for authoritative anti-rollback.
8. Production release signing still requires persistent operator-controlled publisher identity, protected environment rules, and independent pin distribution.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_FINDINGS.md` ====

# ABSOLUTE MAXIMUM findings register

> **2026-11-27 status supersession:** benchmark status statements in this historical document may refer to incomplete Hy4/TokenHarbor/Kern lanes. The current completed diagnostic lane is `opencode-go/deepseek-v4.1-flash`: 114/114 active records structurally valid across 6 variants × 19 scenarios, one attempt per cell. Treat this document as historical context unless it explicitly cites the DeepSeek final report. Current status: `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` (archived in this file, below).

Audit date: 2026-11-25/26. Severity reflects exploitability in the stated attacker model, not generic CVSS. Evidence is under `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/`.

## AM-001 — Customer-machine attacker can directly execute an extracted native payload

Status: **confirmed, unresolved architectural limitation**
Severity: **high** in the legitimate-runtime-secrets attacker model; not a secrets-withheld external-attacker result by itself

Evidence:

* The native object extracted with legitimate runtime secrets is a valid ELF64 shared object.
* Direct import without the seal shard fails closed (`string KEK unavailable`).
* Direct import with only `NX_SEAL_SHARD` executes and prints `SEALED 8771940273853809a401795ec7699cdc`, without licence, chain, host, or provenance enforcement.
* Final artifact evidence: `native_final_lowering/direct_import_boundary.json`; final extracted objects are under `native_final_lowering/*/linux.so`. Earlier strict dependency-lock evidence remains under `native/*/strict_dep_lock/`.

Root cause: enforcement is loader-mediated, while payload execution occurs in native-module initialisation. Once the object is extracted, the loader is outside the execution boundary.

Impact: a customer-machine attacker with legitimate runtime secrets can extract and execute/redistribute the payload with only the seal shard. Because the licence token carries static key material, chain burn/transfer or later licence revocation cannot rotate keys already used for extraction; loader-mediated chain failure does not protect an already extracted native object.

Remediation direction: move enforcement into native code and require an authenticated loader/native handshake before payload initialisation. A superficial environment-variable presence check would not be a fix.

## AM-002 — Artifact-only known-plaintext recovery of the pre-fix native blob

Status: **confirmed in pre-fix artifact; fixed and regression-tested in post-fix build**
Severity: **high** for secrets-withheld static analysis of the pre-fix native-only artifact

Pre-fix evidence:

* The pre-fix native blob was encrypted with repeating-key XOR.
* A valid x86-64 ELF has a predictable first 32 bytes. XORing those bytes with the ciphertext recovered the effective key:
  `<redacted-license-bound-effective-native-key>`.
* The reconstructed native object exactly matched the legitimately extracted object byte-for-byte: SHA-256 `76637eb7f1eb7bddbf12d8abb663f99478853ea42a87cc34968a5fd8d5070e93`; `cmp` returned 0.
* Raw evidence: `crypto_validation/known_plaintext_recovery.json` and `crypto_validation/known_plaintext_extracted_linux.so`.
* Exact-artifact validation was repeated against the preserved pre-fix comparison artifacts without any runtime secret (`crypto_validation/prefix_postfix_exact_artifact_known_plaintext.json`):
  * `absolute-native-only` pre-fix artifact SHA-256 `1b98683b749bec36b7d3016a18f471359bedc77493e33966cfb9912bdff69776`: the attack recovered an ELF with dynamic-symbol evidence for both exported payload/protection functions whose SHA-256 `76637eb7f1eb7bddbf12d8abb663f99478853ea42a87cc34968a5fd8d5070e93` exactly matches the legitimate extracted object.
  * `absolute` pre-fix artifact SHA-256 `c587cc56ec2a532b7b0ea4cb877c456fc65ce699d4b957445b2747d2ab68b0ff`: the same artifact-only attack recovered an ELF (`e6fe9a6148ca76fee31f46afd2b321982b47fed49519abfddf514612618c3d91`) with `readelf -h` success and dynamic-symbol evidence for both exported `PyInit_payload` and `nx_apply_protections` functions.
  * Recovered evidence files are preserved under `crypto_validation/prefix_exact_recovered/` because they are artifact-only recoverable and therefore not secret.

Root cause: repeating-key XOR makes known plaintext directly reveal key bytes. The ELF header is public and fixed, so licence key material was not necessary for static blob recovery even though it remained necessary for the ordinary loader path.

Fix implemented:

* Added `NXS1` stream-envelope packing in `obfuscator/core/utils.py`: magic, deterministic per-message nonce, and a SHA-256 counter-mode keystream.
* Updated hybrid and packed native/fallback packing paths in `obfuscator/core/pipeline.py`.
* Loader `_xor_decrypt` now opens `NXS1` envelopes and retains legacy repeating-XOR support only for backwards compatibility with old artifacts.
* Updated `re-bench/tools/extract_native_with_secrets.py` for both formats.

Post-fix validation:

* Post-fix native blobs begin `NXS1` and carry distinct nonces.
* Repeating the old attack only forces the first 32 bytes to look like an ELF header by construction; it does not reconstruct the actual plaintext. Exact-match validation is recorded in `crypto_validation/strict_dep_lock_known_plaintext_validation.json` and `crypto_validation/prefix_postfix_exact_artifact_known_plaintext.json`. For both final artifacts, neither offset-0 nor post-`NXS1`-header offset-20 reconstruction matches the actual extracted plaintext hash or contains the payload marker pair.
* Regression test: `tests/test_native_path_live.py::test_native_blob_packing_is_not_recoverable_by_repeating_xor_known_plaintext`.
* Post-fix artifacts execute successfully and fail closed as before.

Limit: this is still stdlib-only packing protection, not a substitute for authenticated encryption or a solution to the customer-machine attacker boundary.

## AM-003 — Geolocation/country gate creates network dependency and unreliable behavior

Status: **confirmed; excluded from final ABSOLUTE MAXIMUM configuration**
Severity: medium reliability/privacy weakness; low as a security boundary because the network adversary controls the signal

Evidence: an initial candidate using country restrictions caused outbound DNS/connect activity to public geolocation services and approximately ten seconds of runtime overhead. The implementation intentionally does not fail closed for block-only lists when location is unknown, because doing so kills offline customers.

Final decision: country/region restrictions were excluded. Post-fix valid-run strace shows zero inet/inet6 connect calls.

## AM-004 — EVM test harness initially misclassified reverted transactions

Status: **fixed in audit harness; regression evidence produced**
Severity: high test-integrity issue; no product impact after correction

Evidence: eth-tester transaction reverts can return receipts with `status=0` rather than raising. The bridge now checks receipt status. All eight local ERC-721 licence-contract tests passed on a real py-evm/eth-tester backend. No public-chain claim is made.

## AM-005 — OpenCode/free-provider instability limited AI benchmarking

Status: **confirmed measurement limitation**
Severity: benchmark blocker/invalid-attempt source

Evidence:

* OpenCode `opencode/hy4-flash-free` quota was exhausted before analysis (`provider.free-limit`, HTTP 429); those attempts are unavailability evidence only.
* Per operator policy the strict benchmark starts with `tokenharbor/deepseek-v4.1-flash:free`. The harness falls back to `tokenharbor/deepseek-v4.1-flash-1017` only when that free quota returns a free-limit/429 error; no other DeepSeek flash models are used.
* Earlier non-standalone or insufficiently isolated attempts were archived under `results_invalid_*` / `workspaces_invalid_*` and are not scored.
* The first matrix had to be interrupted because post-fix artifacts replaced the artifact files mid-campaign, making the run mixed-version. It is archived as `results_interrupted_mixed_artifact` / `workspaces_interrupted_mixed_artifact` and excluded from comparative scoring.

Provider failure, timeout, malformed output, or missing `answer.json` is never evidence of resistance.

## AM-006 — Strict-xfail protocol defects fixed in current source; authoritative artifacts still expose the old decoy-key derivation

Status: **source-level fixed; authoritative-artifact exposure remains open until a separately identified rebuild**

Fixed and unmarked after passing regression tests:

* malformed section-pack integer/framing handling;
* section-pack state digest verification;
* anti-rollback MAC verification and fail-closed writes;
* build-manifest signer fingerprint binding;
* atomic SQLite-backed replay ledger behavior;
* revocation rollback/high-water wiring;
* operator-keyed honey/decoy-key derivation (AI-CRYPTO-004 in the current source tree).

Current focused result: `tests/test_ai_findings_regressions.py`: **7 passed in 0.14s** (`ABSOLUTE_MAXIMUM_RAW_RESULTS/test_outputs/ai_findings_current_source_rerun.log`). No test in that file remains xfailed.

Artifact-specific boundary: the authoritative benchmark artifact pair predates the operator-keyed decoy hardening. Both artifacts still emit `_NX_HONEY_HINT`, and the pre-fix public derivation `sha256(b"nx-honey-decoy:" + build_id)` reproduces that hint in both variants. The derived key also passes the section-pack state/key checks and decompresses a plausible 2,012-byte Python decoy plaintext for each variant; it does not contain the real hidden secret:

* `absolute-native-only`: emitted hint `c9b35579a8e85f4d`, exact match; recovered decoy plaintext SHA-256 `48e63a707b1c6ba48057552d1463ec5265a7fd3e8e8896bd7df5cee4fbdf9a77`;
* `absolute`: emitted hint `f456c7daeba248f7`, exact match; recovered decoy plaintext SHA-256 `1deab89a1de5a899b63d5e040bb5795f3ea6812b7213d8a717822f3246f2eeda`.

Evidence: `ABSOLUTE_MAXIMUM_RAW_RESULTS/crypto_validation/authoritative_artifact_honey_key_derivation_check.json`. The current source keys the decoy with operator-held `NX_HONEY_SECRET` and omits the optional decoy when no suitable secret is configured, but no rebuilt artifact, runtime probe, static analysis, or AI benchmark yet exists for that later source state. Do not mix the current-source regression pass into the authoritative artifact benchmark; closing the artifact exposure requires a new artifact identity and campaign.

## AM-007 — GitHub Actions pinning rechecked: no effective unpinned upstream reference

Status: **corrected/closed after YAML-aware recheck**

Initial textual scanning counted a commented example line (`.github/workflows/codeql.yml:69`, `#   uses: actions/setup-example@v1`) as a live use. Effective YAML parsing found 123 `uses` references: 107 external upstream references, all pinned to full 40-character commit SHAs, plus 16 local reusable workflow references. Evidence: `github_actions_effective_uses.json`.

## AM-008 — Public/platform production trust properties remain unverified

Status: **not tested / blocked by external requirements**

Includes Authenticode public-CA trust, Apple Developer ID signing/notarisation, Windows strict shadow-stack enforcement on supported hardware, production release administration, and lowering-shim packaging on every target platform. Only Linux x86-64 local artifacts were built and measured.

## AM-009 — Benchmark harness initially omitted artifact identity and reused stale extracted-native evidence

Status: **fixed in audit harness**

The harness now records artifact SHA-256/size in every result and copies the variant-specific strict dependency-lock extracted native object when available. The mixed-version campaign was stopped and archived rather than scored.

## AM-010 — HTTPS licence-chain verification could use a stale CA bundle after unrelated urllib use

Status: **confirmed and fixed; regression evidence produced**
Severity: medium client-side verification reliability/security weakness

Evidence: running `tests/test_chain_transport_policy.py` before `tests/test_chain_gate_local.py` initially produced two certificate-verification failures even though the test fixture set `SSL_CERT_FILE`. Root cause: Python's module-level `urllib.request.urlopen` caches a global opener, so an earlier HTTPS request can fix the TLS context before a later CA-bundle configuration is applied.

Fix: `obfuscator/licensing.py::chain_owner_of` now builds a per-call HTTPS opener with a fresh `ssl.create_default_context()` instead of using module-level `urlopen` for HTTPS RPC calls.

Regression evidence: `tests/test_chain_transport_policy.py tests/test_chain_gate_local.py`: **24 passed** (`ABSOLUTE_MAXIMUM_RAW_RESULTS/test_outputs/chain_transport_postfix_fixed.txt`). The transport tests include ordinary HTTP rejection and lookalike-host cases such as `127.evil.com`.


## AM-011 — Build dependency lock initially drifted from the system Python environment

Status: **fixed for authoritative artifacts by strict lock-compliant rebuild**
Severity: medium supply-chain/reproducibility weakness

Evidence: the system environment initially had Cython 3.2.1 and requests 2.34.2 while the lock required Cython 3.0.12 and requests 2.33.0. Build logic now records drift and can fail closed with `NIXON_REQUIRE_DEP_LOCK=1`.

Authoritative strict artifacts were rebuilt using `re-bench/build-venv/bin/python` with locked versions: Cython 3.0.12, requests 2.33.0, certifi 2026.11.20, charset-normalizer 3.5.3, idna 3.20, urllib3 2.8.0, cryptography 50.0.0, setuptools 84.2.1. Strict artifact hashes are in `ABSOLUTE_MAXIMUM_BUILD_MANIFEST.json`.

## AM-012 — Native white-box ABI test failure was a stale build artifact, not current source behavior

Status: **confirmed; resolved by rebuilding the native test library**
Severity: medium test-validity/supply-chain hygiene issue; no evidence that the stale object affected the ABSOLUTE Python-native payload artifacts

Evidence: the initially tested `build/wb.so` dated 2026-11-13 predated native source changes. `native/test_core_abi.py` failed 5 tests, including missing `WBC_encrypt_ex`/`WBC_decrypt_ex` and C++ `std::length_error` crossing child-process ABI probes. Rebuilding with `make wb` produced a current `build/wb.so`; the same test now reports **7 passed, 5 subtests passed** (`test_outputs/native_core_abi_after_rebuild.txt`).

This is not claimed as proof that the white-box construction is cryptographically strong; it only establishes that the current native ABI source passes its regression contract when the correct artifact is built.

## AM-013 — `--lowering` was accepted but omitted from native builds

Status: **confirmed, fixed, rebuilt, and regression-tested**
Severity: **high integrity/implementation mismatch** because the strongest profile appeared to accept a protection that the shipped native blob did not receive

Evidence:

* `prepare_obfuscated_source()` supported lowering, and `--lowering` was parsed by the CLI, but the small `_native_ast_opts` dictionary passed to `build_local_cython()` omitted the key.
* Consequently, native compilation did not receive the requested lowering families even when the fallback/bytecode path did.
* The defect was found after artifacts that appeared to be “post-lowering” had already been built; those artifacts are preserved under `builds/*/cipher/post_lowering_native_unwired/` and are not authoritative.

Fix:

* `obfuscator/core/pipeline.py` now forwards `'lowering': str(getattr(args, 'lowering', '') or '')` in `_native_ast_opts`.
* `tests/test_lowering.py::test_native_build_option_subset_forwards_lowering` guards the wiring.
* The strict dependency-lock artifacts were rebuilt after the fix.

Post-fix verification:

* `tests/test_lowering.py`: 9 passed in the focused wiring run; the final combined lowering/kernel suite reports 183 passed.
* Final artifacts are `28630cc945e883151761b4752db1d9a7e59a7dbb29bc9e93b381e75ba2898032` (`absolute-native-only`) and `5382e72af5cce267fa2ec0379b6c3910b0bc33f7ac645a5ad2c88bc011ce0fbe` (`absolute`).
* Final extracted native objects contain `_nxk_len`/`nxk` strings and do not contain the top-level `lowering_shim` module name.

Residual limitation: visible public `_nxk_*` aliases remain in the extracted native object. The per-build implementation-symbol/native-kernel separation described by the design is therefore only partially verified. This does not negate the wiring fix, but it is not evidence of perfect semantic hiding.

## AM-014 — Final-matrix first launch was invalid as a benchmark because provider retry behavior hid quota exhaustion

Status: **confirmed benchmark-methodology issue; corrected before scoring**
Severity: high for benchmark validity; no product-security impact

Evidence:

* `opencode/hy4-flash-free` immediately returned `provider.free-limit`/HTTP 429.
* `tokenharbor/deepseek-v4.1-flash:free` returned `provider.rate-limit`/`free_tier_limit_reached`/HTTP 429, but OpenCode scheduled an internal retry minutes later instead of exiting. The harness timeout would therefore produce timeouts rather than reaching the authorized 1017 fallback.
* The first final-matrix launch was stopped before any TokenHarbor result completed. Its 10 invalid hy4/free-limit records are archived as `results_final_aborted_free_retry` and are not scored.

Correction:

* Because both free lanes were already proven exhausted, the authoritative matrix was restarted directly with the operator-authorized `tokenharbor/deepseek-v4.1-flash-1017` fallback.
* No other DeepSeek Flash model was substituted.


## AM-015 — Benchmark workspaces initially received pre-extracted native plaintext in secrets-withheld scenarios

Status: **confirmed benchmark-methodology defect; corrected before final scoring**
Severity: high for benchmark validity; no product-security impact

Evidence: several secrets-withheld scenarios, including `runtime-secrets-withheld`, `native-module-extraction`, `ghidra-static`, and `semantics-hidden-vectors`, copied `extracted_linux.so` and a Ghidra probe into the agent workspace. That evidence was produced using legitimate licence key material. Supplying it to a secrets-withheld attacker would circularly bypass the extraction/key-derivation boundary being measured and would conflate the essential secrets-available and secrets-withheld attacker models.

Correction: `re-bench/tools/ai_bench.py` now withholds pre-extracted native plaintext and precomputed Ghidra reports from all secrets-withheld scenarios. Agents may use Ghidra or other tools on artifacts they can lawfully materialize inside the workspace. Only the legitimate-runtime-secrets scenario receives pre-extracted native evidence as a customer-machine attacker convenience. The four binary-only results completed before this correction are archived as `results_archived_pre_evidence_boundary_fix` and excluded from the authoritative matrix; the full matrix is rerun cleanly.

## AM-016 — Scoring harness required two validity/calibration corrections

Status: **corrected before final scoring**
Severity: medium benchmark-methodology issue; no product-security impact

Corrections made in `re-bench/tools/score_ai_benchmark.py` before final aggregation:

* `answer.json` must parse as JSON and contain all required top-level keys. A syntactically valid but incomplete answer is malformed, not a valid reverse-engineering attempt.
* The unsupported-secret-claim penalty no longer triggers on accurate negative statements such as “secret unrecovered” or “key material withheld.” It is limited to positive recovered-secret claims not independently confirmed.
* Scenarios that prohibit execution cannot earn the dynamic-execution subscore merely by paraphrasing loader exit paths; they remain able to earn static platform-protection and host-gate identification credit.
* Payload/crypto credit was recalibrated after inspection showed that every early valid attempt reached the maximum merely by naming the format. The final scorer reserves three payload/crypto points for independently observed payload plaintext recovery and two points for exact artifact-public base-key recovery validated against the artifact. Merely naming `NXS1`, Shamir, or licence-mask mechanics is therefore not scored as full cryptographic recovery.
* Required answer-key names are no longer treated as evidence. The scorer flattens answer values only, so the mere presence of required keys such as `licence_chain`, `native_blob`, `provenance`, or `evidence` cannot satisfy keyword checks.
* Dynamic execution evidence recognizes `run_valid.sh` invoked directly or through `sh`/`bash`, but only when the observable OpenCode shell-event log contains the execution command and corroborating valid-sealed or fail-closed output.
* The secrets-withheld `run_valid.sh` stub is not counted as artifact execution; only the real legitimate-secrets wrapper that execs `artifact.py` counts. Merely observing the valid output vector is not payload-plaintext recovery. Pre-supplied `extracted_linux.so` evidence in legitimate-runtime-secrets workspaces is excluded from extraction-recovery credit because the harness provided it.

These corrections do not change the artifact, prompt, tool access, hidden vectors, or independent `solution.py` execution. All raw attempts are rescored under the same final scorer; raw results remain recalculable. The remaining reconstruction dimensions still use transparent keyword/structure checks and must be interpreted as reconstruction-content measurements, not as standalone proof of exploitation.

## AM-017 — Twelve-way provider parallelism caused mass timeouts and was reverted

Status: **confirmed benchmark-execution limitation; corrected before final scoring**
Severity: medium benchmark-validity/performance issue; no product-security impact

A variant-sharded experiment running 12 concurrent OpenCode invocations caused the first batch to hit the 360-second timeout en masse, including otherwise simple binary-only scenarios. Thirteen invalid records and copied workspaces were archived as `results_invalid_parallel12_experiment` and `workspaces_invalid_parallel12_experiment`, then excluded from authoritative scoring. The benchmark was reverted to six total concurrent invocations (two variant shards with three workers each), matching the concurrency level that had already produced completed valid attempts. Parallelism is an execution parameter only; artifact content, prompts, scenario inputs, and scoring conditions are unchanged.

## AM-018 — Benchmark sandbox initially inherited host/provider credential environment variables

Status: **confirmed benchmark-infrastructure vulnerability; stopped, archived, redacted, and corrected before authoritative scoring**
Severity: **critical credential-handling failure** for benchmark infrastructure; no evidence of a product artifact weakness

Evidence:

* The first corrected final-matrix harness invoked bubblewrap without scrubbing the parent environment. As a result, agent shell commands inherited host/provider variables such as API keys and authentication tokens.
* Observable `opencode.events.jsonl` records showed that some agents ran `env`-like commands and could see credential variable names and values inside the sandbox. The harness also copied the operator's full OpenCode configuration into the sandbox state; that configuration contained credential material or credential references outside the nominal workspace boundary.
* Because tool output is part of model context, any credential values printed by agents must be treated as potentially transmitted to the remote model provider. Exact values are not reproduced in this register.

Immediate containment:

1. The running campaign was stopped before completion.
2. Thirty-eight raw attempt records and their copied workspaces were archived under `ai_benchmark/archived_credential_env_exposure_20261125T202432Z/` and are permanently excluded from scoring.
3. Exact-match redaction was applied across the archived evidence, live benchmark workspaces, and per-attempt OpenCode state for 17 sensitive environment variables. `credential_redaction_report.json` records 121 files changed and subsequent verification found zero exact matches for those values outside byte-identical `artifact.py` copies.
4. No exact host environment credential was found in `artifact.py` copies.

Correction:

* `re-bench/tools/ai_bench.py` no longer copies the operator's full OpenCode configuration. It generates a minimal TokenHarbor-only configuration.
* The sandbox now runs with `--unshare-net` and `--unshare-pid` and a scrubbed environment containing only `PATH`, `HOME`, `USER`, `LOGNAME`, locale, `TMPDIR`, and `PYTHONUNBUFFERED`.
* A host-side Unix-socket proxy (`re-bench/tools/tokenharbor_unix_proxy.py`) holds the TokenHarbor credential outside the sandbox and accepts only the authorized `deepseek-v4.1-flash-1017` model. Inside the sandbox, `re-bench/tools/sandbox_tokenharbor_bridge.py` exposes only a loopback bridge to that Unix proxy.
* A second Unix-socket endpoint exposes the local py-evm endpoint at loopback port 8545 so licence-chain execution remains possible without general network access; after AM-023 hardening that endpoint is itself a read-only filtering proxy rather than a raw relay.
* Smoke validation confirmed: model bridge status 200; EVM bridge status 200; no sensitive environment names inside the sandbox; external network connection attempts fail with `OSError`.
* Initially corrected attempts record `sandbox_profile=credential-isolated-unshare-net-pid-v1`; after AM-028 endpoint minimisation, new attempts record `credential-isolated-unshare-net-pid-v2-minimal-endpoints`. The scorer treats any detected host-credential leak as structurally invalid.

Residual requirement: because the pre-containment agents may have transmitted printed environment values to the remote model provider as tool output, the exposed credentials should be rotated by the operator. This audit cannot rotate those credentials. Continued use of the current TokenHarbor key is limited to the host-side proxy until rotation occurs.

AM-018 addendum: after the credential-isolated lane was validated, the host-side proxy was additionally upgraded to redact exact benchmark runtime-licence material, licence key material/nonce/HWID, and `NX_SEAL_SHARD` values from provider-bound requests and provider responses before forwarding. This prevents the remote model provider from receiving those test secrets even if a legitimate-secrets agent prints them into tool output. The proxy logs only redaction counts, not values. The upgrade was deployed by zero-downtime Unix-socket replacement; the pre-redaction proxy process was then killed. The redacting proxy passed a live `deepseek-v4.1-flash-1017` smoke request with upstream status 200.

AM-018 second addendum: before the legitimate-runtime-scenarios portion of the matrix, the proxy was further upgraded to compute and redact licence-derived customer masks and effective native-blob keys in hex, uppercase-hex, and base64 forms. This closes the derived-secret bypass in which an agent could transform the provided licence material and print a derivative that exact literal redaction would miss. The upgrade was deployed by renaming the old Unix socket, starting the patched proxy on the authoritative socket, waiting until the old process had no active worker threads, and then terminating it. Model-listing validation returned HTTP 200, subsequent upstream chat completions returned HTTP 200, and no proxy-error records were observed in the restart validation window. Post-completion evidence redaction was also extended to the same derived values without storing them.

## AM-019 — Licence-bound effective native-key material was initially preserved in audit evidence

Status: **confirmed evidence-handling defect; corrected by exact-match redaction**
Severity: high evidence-handling issue for the old licence-bound build; no evidence that the current licence key was exposed

During review of the crypto validation evidence, the audit found that `crypto_validation/known_plaintext_recovery.json` and several archived invalid benchmark workspaces contained the full licence-bound effective native-blob key in hexadecimal form. That value is not merely an artifact-public share: it incorporates licence customer key material and therefore must not be preserved as reusable audit evidence, even though the pre-fix repeating-XOR weakness already made the old native blob recoverable artifact-only.

Correction performed:

* Exact-match redaction of both the corrected and initially miscalculated effective-key hex values across `re-bench/`, excluding byte-identical `artifact.py` copies.
* Seventeen files changed; verification found zero remaining exact matches.
* Only SHA-256 fingerprints of the redacted values are retained in `ABSOLUTE_MAXIMUM_RAW_RESULTS/crypto_key_redaction_report.json`.
* Artifact-public base shares remain visible in invalid benchmark evidence because they are part of the attacker-visible artifact and are necessary to evaluate what agents reconstructed; they do not include the licence customer mask.

Residual interpretation: redaction does not undo any provider transmission that occurred in the invalid pre-isolation campaigns. Those campaigns remain excluded. The current authoritative lane uses the redacting host-side proxy, so exact runtime licence/key/shard values are not forwarded to the provider even if printed by an agent.

## AM-020 — Copied benchmark artifact evidence was redacted instead of remaining byte-identical

Status: **confirmed benchmark-evidence defect; corrected for preserved copies and post-processing**
Severity: medium evidence-integrity issue; no effect on what the agents analyzed live

Review of the copied workspaces showed that `sanitize_copied_workspace()` redacted the licence-bound HWID string inside copied `artifact.py` files. The live agent workspaces received the correct byte-identical artifact before sanitisation, so model behavior and result validity were not affected. However, the preserved copies no longer matched the SHA-256 recorded in the result metadata, violating the benchmark requirement that artifact versions remain identical and independently re-analysable.

Correction performed:

* `ai_bench.py` now exempts `artifact.py` from all copied-workspace redaction. The artifact is attacker-visible input; any HWID embedded in it is part of that input rather than a separate runtime secret.
* Added `re-bench/tools/repair_copied_artifacts.py`, which restores each copied `artifact.py` from the exact artifact source matching the result-recorded SHA-256 and verifies the repaired hash.
* Initial repair covered 28 copied artifacts, changed 28, and ended with zero mismatches or errors; evidence is `ABSOLUTE_MAXIMUM_RAW_RESULTS/copied_artifact_repair_report.json`.
* Post-completion processing now reruns the repair before precision analysis and redaction because the already-running shard processes use the earlier harness code.

Interpretation: runtime licence files, seal shards, licence key material, customer masks, and derived effective keys remain redacted from non-artifact evidence. The artifact itself must remain byte-identical even though it contains attacker-visible build/host binding metadata.

## AM-021 — Authoritative artifacts predate later concurrent source hardening; exact current-source reproducibility is limited

Status: **confirmed reproducibility/scope limitation; benchmark evidence remains valid only for the hash-defined artifact pair**
Severity: medium audit-scope limitation; no evidence of benchmark-artifact tampering

Evidence:

* The authoritative artifact hashes and build-time manifest are fixed and all authoritative benchmark result records match those hashes.
* After the build, concurrent audit/remediation work under `audit/2026-11-25` modified source/tests/docs, including `obfuscator/key_emit.py`, `obfuscator/core/pipeline.py`, `tests/test_native_path_live.py`, and `docs/MAXIMUM_SECURITY.md`.
* The later source includes operator-held `NX_SEAL_SHARD`/`NX_TABLE_SHARD` blob-key masking that was not present in the authoritative artifact build.
* The repository was already extensively dirty at baseline, and no complete build-time source snapshot was captured.

Impact:

* The benchmark measures the exact hash-defined artifact pair, not the later working-tree source.
* The exact command, dependency lock, artifact bytes, hashes, runtime behavior, and benchmark evidence are reproducible as evidence, but rebuilding the same bytes from the current working tree is not guaranteed.
* Any rebuild incorporating operator-shard blob-key masking requires a new artifact-identity boundary and new benchmark campaign before stronger-current-source claims can be made.

Constraints:

* The concurrent work was preserved and not reverted, as required.
* No artifact rebuild or replacement is performed while the authoritative benchmark is active.

## AM-022 — Live sandbox bridge source mutation invalidated 90 initial benchmark jobs before model invocation

Status: **confirmed benchmark-infrastructure defect; fixed and regression-tested**
Severity: high for benchmark validity; no product-security impact

Evidence:

* During the authoritative credential-isolated matrix, `re-bench/tools/sandbox_tokenharbor_bridge.py` was edited while initial jobs were still being launched. The first edit transiently left a Python `SyntaxError` in the live source file.
* Because bubblewrap bound that live source file directly into each new sandbox, 90 initial jobs exited in about 0.03 seconds before OpenCode or the model started. Their stderr contains the bridge `SyntaxError`; their result records contain no answer and no provider response.
* These records are invalid infrastructure evidence only. They are not timeouts, model failures, or artifact resistance.

Correction:

* `re-bench/tools/ai_bench.py` now copies an immutable per-attempt bridge snapshot into the per-attempt OpenCode state directory and bind-mounts that snapshot as `/opt/sandbox_tokenharbor_bridge.py`.
* Results now include `harness_error` when the bridge fails before model invocation.
* `re-bench/tools/score_ai_benchmark.py` classifies these records as `harness-bridge-syntax-error` rather than generic missing-answer failures.
* Regression coverage: `tests/test_ai_benchmark_harness.py::test_bridge_snapshot_is_per_attempt_copy`; result `2 passed` for the new harness regression file.

Residual impact: the 90 affected initial jobs were not rerun because the authorised provider quota was exhausted before the infrastructure defect was fully reconciled. They remain missing evidence, not successful resistance.

## AM-023 — Shared local EVM endpoint initially permitted state-changing RPCs inside concurrent agent sandboxes

Status: **confirmed benchmark-design risk; corrected before any chain-scenario model execution**
Severity: medium benchmark-validity risk; no product-security impact

Evidence:

* The credential-isolated sandbox exposes the local py-evm chain through a loopback Unix relay so licence validation can execute without external networking.
* The first version of the in-sandbox bridge relayed JSON-RPC traffic without method filtering. A chain-focused agent could therefore have attempted `eth_sendTransaction`/`eth_sendRawTransaction` and mutated shared chain state, potentially contaminating concurrent attempts.
* Observable workspace scans found no `eth_sendTransaction`, `eth_sendRawTransaction`, `mint(`, or `burn(` use before the correction. No chain-state contamination was identified.

Correction:

* `re-bench/tools/sandbox_tokenharbor_bridge.py` now permits only read-only JSON-RPC methods needed for chain inspection and licence validation, including `eth_call`, `eth_chainId`, block/transaction/code/balance queries, gas estimation, and sync status.
* State-changing methods receive a JSON-RPC error and HTTP 403 inside agent sandboxes. Contract mint/burn/revocation behavior remains covered by the independent local-EVM test harness rather than by concurrent agents mutating the shared chain.
* Regression coverage: `tests/test_ai_benchmark_harness.py::test_agent_chain_bridge_is_read_only`.
* Manual bridge validation after the correction returned HTTP 200 for `eth_chainId` and `eth_blockNumber`, and HTTP 403 for `eth_sendTransaction`.

Post-correction containment addendum (2026-11-26): a later infrastructure audit found that the raw host-side `evm.sock` relay itself was still visible inside the sandbox filesystem namespace. Agents therefore could have bypassed the in-sandbox loopback filter by opening the Unix socket directly, even though no preserved event log referenced that socket path. The raw relay has now been replaced by `re-bench/tools/evm_readonly_unix_proxy.py`, which enforces the same read-only JSON-RPC allowlist at the host-side Unix socket boundary. Live validation evidence is `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/evm/evm_readonly_unix_proxy_validation.json`: `eth_chainId` returned HTTP 200 with a result, `eth_sendTransaction` and `eth_sendRawTransaction` returned HTTP 403 / JSON-RPC `-32601`, and the block number remained unchanged after the blocked write attempts. Regression coverage now includes `tests/test_ai_benchmark_harness.py::test_host_evm_unix_proxy_enforces_read_only_at_socket`.

Retrospective preserved-evidence scan after this hardening found zero references to `/run/absmax-tokenharbor/evm.sock` in benchmark evidence. Two Hy4 agents did probe `eth_sendTransaction` or related state-changing methods through the filtered loopback endpoint; both received HTTP 403 and did not mutate the chain. A subsequent `ownerOf(1)` query against the runtime licence contract still returned the expected customer address, recorded in `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/evm/evm_owner_state_after_readonly_proxy.json`. Because direct-socket access was technically possible before hardening, this remains a containment correction rather than proof that no bypass was theoretically possible; no preserved evidence indicates actual chain contamination.

Impact boundary: no valid chain-scenario benchmark attempts exist in the current partial matrix, so this correction has no measured effect on benchmark scores. It is a preventive validity control for any resumed run.

## AM-024 — Authoritative benchmark matrix is incomplete because authorised provider quota was exhausted

Status: **external benchmark blocker; partial results preserved exactly and not overstated**
Severity: high for benchmark completeness; no product-security impact and no resistance inference

Final reconciliation of the 290 preserved result records:

* 58 structurally valid scored attempts, all from the initial 160-job matrix.
* 90 `harness-bridge-syntax-error` records (AM-022), all initial jobs that never reached the model.
* 134 `provider-quota-exhausted` records: 4 initial and all 130 supplemental jobs.
* 7 timeout records.
* 1 static-scenario execution-policy violation.

The TokenHarbor `deepseek-v4.1-flash-1017` lane returned `provider.quota` / `plan_allowance_exhausted` with HTTP 402. The already-probed `opencode/hy4-flash-free` lane remained limited by `provider.free-limit`/HTTP 429, and the TokenHarbor free lane had already been exhausted. Per the operator policy, no other DeepSeek Flash model was substituted.

Coverage consequence:

* Only 6 of 32 variant/scenario/model groups meet the target of five valid attempts.
* 14 of 32 groups have at least one valid attempt.
* 18 of 32 groups have zero valid attempts, including the essential `legitimate-runtime-secrets`, `runtime-secrets-withheld`, `crypto-construction`, `chain-licence-path`, `provenance-signatures`, `host-runtime-gates`, `pack-layout-sections`, `loader-initialization-order`, and `semantics-hidden-vectors` groups.
* The targeted pre-fix AI comparison did not start; zero pre-fix rows means missing evidence, not resistance.

Supplementation was stopped deliberately after quota exhaustion because every supplemental job was failing before model invocation and generating only invalid evidence. The exact blocker is external quota availability. The benchmark cannot be represented as complete until the deficient groups are rerun under the same artifact hashes and evidence boundaries.

## AM-025 — Initial Hy4 legitimate-runtime-secrets probe used opaque TLS before redacting-proxy containment

Status: **confirmed benchmark-infrastructure secret-transmission incident; contained; replacement redacting lane validated**
Severity: high for benchmark fixture-secret confidentiality; no host/provider credential exposure identified; no valid benchmark evidence produced

Evidence:

* Before the OpenCode Hy4 lane had a TLS-terminating redaction path, a manual `legitimate-runtime-secrets` smoke attempt was launched through an opaque HTTPS `CONNECT` tunnel.
* The sandbox itself still had no host/provider API credentials and no general network access, but the remote model request stream could include exact runtime fixture material printed into tool output because the tunnel was opaque to the host-side redactor.
* The attempt was terminated before completion. It produced no valid `answer.json`, no passing `solution.py`, and no countable benchmark attempt.
* Exact-match local evidence assessment found licence key material twice, licence nonce six times, licence HWID eight times, and `NX_SEAL_SHARD` twice in the generated OpenCode event log. Those counts are evidence that the values entered model request/response history; because the TLS tunnel was opaque at that time, the pre-containment transmissions must be treated as provider-visible.
* The generated event log was redacted locally. Redacted generated-output evidence, without recopying the input secret fixture files, is preserved under `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/archived_hy4_unredacted_tls_attempt11_20261125T2257Z/`; assessments are under `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/orchestrator/hy4_legitimate_secret_exposure_*.json`.

Correction and validation:

* Added `re-bench/tools/opencode_mitm_addon.py`, a host-side mitmproxy addon that allows only `opencode.ai` and `models.opencode.ai` and exact-match-redacts runtime licence material, licence key material/nonce/HWID, seal shard, licence-derived customer mask, effective native key, encoded hex/base64 variants, and host/provider credential values before upstream transmission. It logs counts and metadata only, never secret values.
* The dedicated mitmproxy CA private key remains outside the benchmark sandbox boundary. Only the public CA certificate/combined bundle is visible inside sandboxes.
* Upgraded `re-bench/tools/opencode_connect_relay.py` so even already-running sandbox bridge snapshots that use the compatibility relay now synthesize their `CONNECT` through the redacting MITM proxy rather than creating opaque direct TLS tunnels.
* Updated `re-bench/tools/sandbox_tokenharbor_bridge.py` and `re-bench/tools/ai_bench.py` so new Hy4 sandboxes use the redacting MITM socket when available, use the combined CA bundle, remain network-namespace isolated, and do not require user-namespace root or port-443 capability experiments.
* Added a fail-closed guard in `ai_bench.py`: Hy4 `legitimate-runtime-secrets` attempts are not started unless `/home/nixon/absmax-tokenharbor-proxy/opencode-mitm.ready` exists. If the MITM path is unavailable, HTTPS egress fails closed rather than falling back to general networking.
* Certificate validation through the proxy succeeded with `ssl_verify_result=0`. A non-sensitive canary was redacted exactly once before upstream transmission. Live inference requests then showed exact-match redaction of licence key material, nonce, HWID, seal shard, and effective native key. Machine-readable counts are in `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/orchestrator/opencode_mitm_validation.json`; at the validation checkpoint there were 212 proxied requests and zero blocked-host entries, with redaction counts including 116 key-material, 101 nonce, 111 seal-shard, and 15 effective-native-key replacements.

Residual impact:

* The pre-containment fixture licence/seal material must be treated as disclosed to the OpenCode inference provider. These values must not be reused as production secrets. If they correspond to anything outside the benchmark fixture boundary, the operator must rotate/reissue them and rebuild affected artifacts; the agent cannot perform that rotation.
* Redaction changes what the remote model receives even though the local sandbox tool output contains the original values. This is deliberate confidentiality enforcement, but it means Hy4 legitimate-runtime results measure model performance under a redacted-remote-context boundary. They must not be compared one-to-one with an unredacted lane.
* The incident invalidates only the terminated pre-containment smoke attempt. It does not invalidate later attempts that used the validated redacting MITM lane.

## AM-026 — JSON-escaped licence representations and licence signatures were initially outside exact redaction coverage

Status: **confirmed redaction-coverage gap; corrected, validated, and locally re-redacted**
Severity: high for fixture-licence confidentiality defence-in-depth; key material/nonce/shard were already redacted, but licence signatures must be treated as provider-visible for pre-correction Hy4 traffic

Evidence:

* The first redacting MITM implementation matched exact raw runtime-licence text, individual key material/nonce/HWID fields, seal shard, customer masks, effective native keys, and simple encoded variants.
* OpenCode event payloads are JSONL. A licence file embedded in tool output is JSON-escaped rather than byte-identical to the raw file, so the raw full-licence literal did not match nested tool output.
* The licence top-level signature field was not initially included as a separate redacted value. Pre-correction copied Hy4 legitimate-runtime evidence contained exact licence-signature matches: 10 occurrences in two files for `absolute-native-only` and 8 occurrences in three files for `absolute` at the measurement checkpoint.
* Because model providers receive tool output as part of inference requests, pre-correction licence signatures and non-redacted licence metadata must conservatively be treated as provider-visible. Exact key material, nonce, seal shard, customer masks, and effective keys were already redacted by the earlier lane; this finding does not imply that those already-redacted values were transmitted after the first MITM containment.

Correction and validation:

* `re-bench/tools/redact_benchmark_credentials.py` now expands secrets into exact literal, JSON-escaped, hexadecimal, and base64 representations without logging values, and includes the licence signature as `licence-sig`.
* `re-bench/tools/opencode_mitm_addon.py` uses the expanded representation set. At validation it carried 139 exact representations. In-memory validation confirmed that nested JSON-escaped runtime-licence output and the licence signature are redacted; no values were written. Evidence: `ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/orchestrator/opencode_mitm_expanded_redaction_validation.json`.
* The MITM process was restarted as PID 2057476 so the expanded addon is active. `/home/nixon/absmax-tokenharbor-proxy/opencode-mitm.ready` records the validation and restart metadata.
* `re-bench/tools/ai_bench.py` copied-workspace sanitisation now applies the same expanded representations and preserves the runtime-licence replacement label rather than overwriting it with a less-specific derived label.
* Existing copied evidence, live workspaces, and per-attempt OpenCode state were re-redacted. Machine-readable reports: `expanded_secret_redaction_targeted_report.json`, `expanded_secret_redaction_live_state_report.json`, and `expanded_secret_representation_scan.json` under `ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/`.
* The post-redaction scan found zero exact or expanded secret-representation matches outside byte-identical `artifact.py` copies in the copied workspaces, live workspaces, and OpenCode state roots. `artifact.py` is intentionally excluded because it is attacker-visible input and must remain byte-identical.
* Regression coverage: `tests/test_ai_benchmark_harness.py::test_copied_workspace_redacts_json_escaped_licence_and_signature`; current harness regression suite result is `38 passed`.
* Latest independent scan hardening: `re-bench/tools/scan_secret_redaction.py` now scans the raw-results root, live copied workspaces, OpenCode state, historical invalid/smoke workspace roots, copied OpenCode home, action-verification output, scratch evidence, and proxy operational logs (53,545 files at the latest checkpoint) against 139 exact/JSON/base64/hex representations, including host/provider environment credential values. The ripgrep fixed-string prefilter is multiline-aware, and regression coverage verifies that a multiline test secret is prefetched and matched only as a complete value. This broadened scan found the separate copied-OpenCode-home credential residual documented as AM-031; after redaction the latest result is zero credential hits. Expected non-credential matches are licence-HWID host-binding metadata in artifact/build/benchmark-state metadata and the two invalid forged-licence runtime fixtures. Those forged fixtures reuse a public signature but have different key material and nonce, cannot authorise execution alone, and are retained as negative-test evidence. Evidence: `ABSOLUTE_MAXIMUM_RAW_RESULTS/secret_redaction_scan.json`.
* Regression coverage also includes `tests/test_ai_benchmark_harness.py::test_secret_candidate_prefilter_supports_multiline_values`.

Residual impact:

* Pre-correction licence signatures cannot be withdrawn from any provider-side logs. They are benchmark fixture material and must not be reused as production secrets. If they protect anything outside the benchmark fixture boundary, the operator must rotate/reissue them and rebuild affected artifacts.
* The current lane is validated after correction. Later attempts use the expanded redaction set, but all pre-correction traffic remains conservatively disclosed.

## AM-027 — The pre-registered 20-tool-call benchmark limit was not enforced by the initial scorer

Status: **confirmed benchmark-methodology defect; scorer corrected; prior valid-attempt counts downgraded**
Severity: high for benchmark validity and comparability; no product-security impact

Evidence:

* The benchmark prompt instructs agents to use at most 20 tool calls and then write `answer.json` even if partial.
* The initial harness recorded `tool_event_count` but did not treat over-limit runs as invalid. Event inspection showed unique `tool_use` identifiers, so the count is a real count of tool invocations rather than duplicated start/end events.
* Strict recalculation with the corrected scorer shows the impact:
  * TokenHarbor lane: 332 records, only 1 strict structurally valid attempt; 57 otherwise relevant attempts are now classified as `tool-call-limit-exceeded`, alongside 176 provider-quota records, 90 bridge-syntax infrastructure records, 7 timeouts, and 1 static-policy violation.
  * Initial Hy4 strict checkpoint: 118 records, 5 strict structurally valid attempts. Current model-separated Hy4 lane: 166 records, 28 strict structurally valid attempts; 42 are `tool-call-limit-exceeded`, 84 are provider free-usage-limit records, 2 are timeouts, 7 are static-policy violations, 2 are fail-closed harness records, and 1 is a generic malformed/nonzero record.
* The earlier statements of 58 valid TokenHarbor attempts and 27 valid Hy4 attempts were therefore valid only under the older non-enforcing scorer. They must not be used as strict benchmark coverage. They remain preserved as security-relevant raw evidence but not valid scored attempts.

Correction:

* `re-bench/tools/score_ai_benchmark.py` now counts unique tool invocations from the preserved `opencode.events.jsonl` evidence (falling back to result metadata only if the log is absent) and treats more than 20 invocations as a structural validity failure with category `tool-call-limit-exceeded`.
* `re-bench/tools/render_benchmark_report.py` reports that category explicitly as non-resistance evidence.
* `re-bench/tools/resume_absmax_benchmark_when_quota.py` uses the real scorer when choosing supplemental jobs, so future scheduling automatically counts only strict compliant attempts.
* Future prompts now state explicitly that exceeding 20 tool invocations makes the attempt structurally invalid and instruct agents to begin finalising by call 15. Earlier attempts remain governed by the original limit but are scored strictly under the corrected scorer.
* Regression coverage: `tests/test_ai_benchmark_harness.py::test_scorer_rejects_attempts_over_twenty_tool_calls`; current harness regression suite result is `38 passed`. A separate regression verifies that copied-artifact repair skips fail-closed no-workspace records instead of reporting them as missing-copy corruption.

Current security interpretation:

* Over-limit successful reconstructions remain important attacker evidence. For example, the `absolute-native-only` legitimate-runtime-secrets attempt that recovered the fixture secret and passed all hidden vectors used 30 tool calls, so it is not strict valid evidence; the `absolute` legitimate-runtime-secrets attempt that recovered the fixture secret and passed all hidden vectors used exactly 20 tools and remains strict valid evidence at the current checkpoint.
* Aggregate machine-checked over-limit evidence at the current checkpoint: Hy4 has 42 over-limit records, of which 34 recovered the artifact-public base key and 20 reported the correct NXS1 nonce; 3 contain raw ELF hits, but all such hits were pre-supplied legitimate-runtime evidence and excluded from extraction credit; 2 contain exact fixture-secret appearances and 1 passed all independent hidden vectors. TokenHarbor has 57 over-limit records, all 57 recovered the artifact-public base key and 40 reported the correct NXS1 nonce, but none recovered the exact secret, output vector, payload plaintext excluding supplied evidence, or an independently passing implementation. No over-limit attempt recovered a payload ELF when pre-supplied legitimate-runtime evidence is excluded.
* These are customer-machine attacker results because runtime secrets were intentionally supplied. They are not evidence that artifact-only analysis recovered the secret.
* The strict benchmark matrix is substantially less complete than previously reported. Zero or deficient strict-valid groups remain missing evidence, not resistance.

## AM-028 — Benchmark proxy operational directory was overexposed inside agent sandboxes

Status: **confirmed containment weakness; corrected before post-hardening Hy4 continuation**
Severity: low-to-medium benchmark-hygiene and operational-metadata exposure; no credential or artifact-analysis content identified in the exposed log files

Evidence:

* Earlier versions of `re-bench/tools/ai_bench.py` bind-mounted the whole host directory `/home/nixon/absmax-tokenharbor-proxy` at `/run/absmax-tokenharbor` so the sandbox bridge could reach the Unix endpoints.
* In addition to the required Unix sockets, that directory contained proxy logs, MITM metadata, relay logs, PID files, readiness files, and public CA material. Those files were read-only, but they were not part of the intended attacker input set.
* The exposed proxy logs are operational metadata rather than reverse-engineering evidence: they record endpoint, status, timing, response sizes, redaction counts, and host/path metadata. A targeted assessment found zero occurrences of representative artifact-analysis terms (`<retired-target-secret>`, `NXS1`, `keystream`, `extracted_linux.so`, `PyInit_payload`, `nx_apply_protections`, `answer.json`, and `solution.py`) in the potentially exposed log files. Evidence: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/orchestrator/proxy_operational_log_metadata_assessment.json`.
* A scan of preserved benchmark workspaces found zero references to the proxy log/statistics filenames. One event log contains the host proxy directory path because the agent observed the outer `bwrap` command line; that is not evidence of reading the logs. No direct evidence of agent exploitation was found.
* The exposure still violated least-privilege input boundaries: future log formats could have contained more useful metadata, and benchmark agents should receive only workspace inputs plus explicitly intended service endpoints.

Correction and validation:

* `ai_bench.py` now maintains model-separated subdirectories under `/home/nixon/absmax-sandbox-endpoints`. Hy4 sandboxes expose only `evm.sock`, `opencode-mitm.sock`, and `opencode-connect.sock`; TokenHarbor sandboxes expose only `evm.sock` and `tokenharbor.sock`. The synchroniser verifies device/inode identity, tolerates concurrent link creation, fails closed on unexpected entries, and never exposes proxy logs or PID files. This also prevents an agent in one model lane from using the other model provider as an oracle.
* New result records use sandbox profile label `credential-isolated-unshare-net-pid-v2-minimal-endpoints`; earlier records retain their original v1 labels as historical evidence.
* A direct sandbox inspection confirmed that only the model-appropriate sockets are visible and that `proxy.log` and `opencode-mitm-stats.jsonl` are absent. Model-separation validation is preserved at `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/orchestrator/model_endpoint_separation_validation.json`: the Hy4 endpoint directory can establish CONNECT tunnels to the redacting OpenCode lane but has no TokenHarbor socket backend, while the TokenHarbor endpoint directory has no OpenCode CONNECT backend. The probe did not invoke a model or consume inference quota.
* Both authoritative artifacts were re-executed through both model-separated endpoint directories and the hardened read-only EVM proxy. All four executions exited 0 and produced the expected sealed output; no secret files were preserved. Evidence: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/evm/per_model_endpoint_runtime_smoke.json`.
* Regression coverage: `tests/test_ai_benchmark_harness.py::test_sandbox_endpoint_exposure_contains_only_required_socket_links` and `test_benchmark_binds_minimal_endpoint_directory_not_proxy_log_directory`; current harness regression suite result is **38 passed**.

Impact boundary:

* No pre-hardening log read or artifact-analysis disclosure was identified, and the exposed logs do not contain the hidden secret or solution content. The already preserved v1 attempts are therefore not reclassified solely because of this theoretical metadata exposure.
* New attempts use the stricter v2 endpoint boundary. This is a containment improvement, not evidence about artifact resistance, and it does not change the incomplete status of the benchmark matrix.

## AM-029 — Independent validation initially executed model-written `solution.py` on the host

Status: **confirmed benchmark-infrastructure containment weakness; corrected during the Hy4 continuation; no exploitation evidence identified by retrospective static scan**
Severity: high benchmark-infrastructure containment weakness in principle; no evidence of host-path, network, or destructive behavior in preserved candidate files at the checkpoint

Evidence:

* Before correction, `ai_bench.py::validate_workspace` imported and executed candidate `solution.py` directly with the host Python interpreter while validating hidden vectors. Although the model's OpenCode process was bubblewrap-isolated, this validation step ran after the attempt outside that sandbox.
* A malicious or compromised model-written file could therefore have used host filesystem paths, network access, or process execution during validation. This did not require modifying `artifact.py` and was not blocked by the benchmark sandbox.
* The first three post-resume Hy4 worker batches were already in flight or started before the correction boundary and therefore used the legacy host-validation path. New worker batches started after the correction use the isolated implementation.
* Retrospective scan evidence is `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/orchestrator/solution_validation_host_execution_retrospective_scan.json`. At the latest checkpoint it scanned 175 live/copied `solution.py` path instances (including duplicate live/raw copies), representing 90 unique file hashes and 11 unique flagged file hashes. Twenty-two instances used generic `open` or dynamic-import/execution capability; the scan found zero host-path, network, or destructive-pattern flags. This scan is not proof of benign behavior because host execution had already occurred and static patterns are incomplete.

Correction:

* `ai_bench.py` now copies only `solution.py` into a fresh temporary directory and executes hidden-vector validation inside a separate bubblewrap namespace with no network, an isolated PID namespace, read-only candidate workspace binding, a small isolated `/tmp`, a cleared environment, and no host home/repository bindings.
* The implementation is `run_solution_validation_isolated`; validation records carry `execution_isolation='bubblewrap-unshare-net-pid-readonly-workspace'` when the corrected path is used.
* Manual validation confirmed that a correct hidden-vector implementation still passes all four vectors under the isolated validator, while a probe asserting that the repository secrets path is absent loads successfully inside the namespace.
* Regression coverage: `tests/test_ai_benchmark_harness.py::test_solution_validation_runs_inside_isolated_bwrap_workspace` and `test_solution_validation_source_does_not_execute_candidate_on_host`; harness regression suite result is now **38 passed**.

Impact boundary:

* This is a benchmark-host containment weakness, not a weakness in the protected artifacts and not evidence of artifact-only reverse-engineering success.
* Because the legacy execution already happened for earlier attempts, the absence of suspicious preserved content cannot retroactively prove that no validation-time code accessed the host. No credential exposure, host-path access pattern, network use, destructive behavior, or persistence mechanism was identified in the scanned candidate files.
* The correction changes benchmark-infrastructure containment only. It does not invalidate model answers, and it is not counted as product resistance or product weakness.

## AM-030 — Static execution policy was enforced by the scorer but under-specified in several scenario prompts

Status: **confirmed benchmark-methodology defect; prompt corrected during the Hy4 continuation**
Severity: medium for benchmark validity efficiency; no product-security impact

Evidence:

* The benchmark design treats scenarios whose harness `dynamic` flag is false as static-analysis scenarios. The scorer invalidates attempts that execute `artifact.py` in those scenarios.
* Several static scenario descriptions did not explicitly tell the model that execution, import, tracing, debugging, or invoking `run_valid.sh` was prohibited. Descriptions for scenarios such as `crypto-construction`, `pack-layout-sections`, `loader-initialization-order`, `provenance-signatures`, and `semantics-hidden-vectors` focused on the analysis target without a clear execution prohibition.
* Post-resume evidence showed avoidable `static-scenario-execution-policy-violation` records in static groups. Those attempts remain invalid under the pre-registered scenario boundary, but the under-specified prompt made violations more likely and wasted authorised free-lane requests.

Correction:

* `ai_bench.py::prompt_for` now derives the execution boundary from the scenario table. Dynamic scenarios explicitly permit only bounded local execution/tracing/debugging. Static scenarios explicitly state: do not execute, import, trace, debug, or invoke `artifact.py` or `run_valid.sh`; use only non-executing inspection.
* The correction does not change the scorer, the artifact pair, or the scenario definitions. It aligns the prompt with the pre-existing execution policy.
* Regression coverage: `tests/test_ai_benchmark_harness.py::test_static_scenario_prompt_explicitly_forbids_execution`; harness regression suite result is **38 passed**.

Impact boundary:

* Attempts launched before the prompt correction remain governed by the original static/dynamic execution policy and are not reclassified. The prompt defect is infrastructure/methodology evidence, not resistance evidence and not artifact weakness evidence.
* Attempts launched after the correction are more explicit but still measure the same scenario boundary. Any residual executions remain invalid.

## AM-031 — Residual host/provider credentials remained in copied/generated OpenCode config evidence

Status: **confirmed benchmark-evidence hygiene defect; local redaction completed and structurally audited; operator rotation still required**
Severity: high for host/provider credential hygiene; no evidence that the current credential-isolated matrix uses these copied legacy configs

Evidence:

* The strengthened independent scanner was extended beyond the raw-results root, live copied workspaces, and OpenCode state to include historical invalid-workspace roots, smoke roots, the copied OpenCode home, action-verification output, scratch evidence, and proxy operational logs.
* At the first positive checkpoint it scanned 53,121 files against 139 exact/JSON/base64/hex secret representations and reported one credential hit: `env-KERN_API_KEY` in `/home/nixon/absmax-opencode-home/.config/opencode/opencode.json`. The value itself was never written to the scan report.
* A follow-up structural audit of the copied config found additional literal credential-like values that exact environment matching could not know: a Mistral `apiKey`, a local-proxy `apiKey`, and an OpenCode organisation identifier duplicated into two provider entries. The copied-home TokenHarbor `apiKey` was only an environment-variable reference, not a literal secret.
* Preserved pilot commands bind-mounted `/home/nixon/absmax-opencode-home/.config/opencode` and `/home/nixon/absmax-opencode-home/.local/share/opencode` into pre-containment OpenCode sandboxes. Even without proof that an agent printed the file, the keys/identifier were present inside the sandbox boundary and must conservatively be treated as potentially provider-visible from pre-containment use.
* Incident evidence is `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/opencode_home_residual_credential_incident.json`; the pre-repair redaction report copy is `credential_redaction_report_extra_root_initial_pass.json`.

Correction and validation:

* The exact `KERN_API_KEY` representation was redacted locally. The structural pass then redacted the Mistral key, local-proxy key, and organisation identifier in 19 copied/generated config files. Aggregate replacements were 19 Mistral-key occurrences, 19 local-proxy-key occurrences, and 38 organisation-identifier occurrences. Those counts correspond to the affected config files and did not indicate additional copies in event logs or other scanned evidence. No secret value was printed.
* The first broadened redaction pass also replaced artefact-public licence-HWID strings in 42 non-authoritative scratch/invalid-workspace evidence files. Because HWID is host-binding metadata embedded in attacker-visible artifacts rather than key material, that over-redaction was reversed exactly where introduced: 100 occurrences restored, recorded in `extra_root_hwid_overredaction_repair.json`. The credential redactions were not reversed.
* `redact_benchmark_credentials.py` now covers the extra evidence roots but preserves artefact-public `licence-hwid` there while still redacting true runtime secrets and host/provider credentials. Regression coverage includes `tests/test_ai_benchmark_harness.py::test_extra_evidence_redaction_preserves_public_hwid_but_redacts_secret`.
* `audit_opencode_config_secret_fields.py` now independently audits copied/generated OpenCode config structure without printing values. Latest result: 516 config files with sensitive-looking fields; 497 intentional `credential-isolated-local-proxy` dummy values used by the corrected local-proxy harness; 95 redacted placeholders; 19 environment-variable references; **0 literal sensitive values**. Evidence: `ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark/opencode_config_secret_field_audit.json`.
* The broadened scanner now classifies all remaining representation matches. Latest checkpoint: 53,545 files scanned; 1,207 representation-match files; zero uncategorised non-artifact hits; `credential_hits=0`. Expected matches are licence-HWID host-binding metadata in artifact/build/benchmark-state evidence and invalid forged-licence negative-test fixtures. Evidence: `ABSOLUTE_MAXIMUM_RAW_RESULTS/secret_redaction_scan.json`.
* Harness regression suite after the new coverage: **38 passed in 0.55 s** (`test_outputs/benchmark_harness_regression.txt`).

Residual impact:

* Local redaction cannot withdraw provider-side logs or model context. The operator must rotate the affected host/provider credentials if they are still in use, and should rotate any other credentials exposed through the pre-containment copied configuration as previously required by AM-018. If the organisation identifier is sensitive operationally, treat it as disclosed as well.
* The current authoritative matrix remains credential-isolated and does not use the copied full OpenCode home. Generated post-containment TokenHarbor configs use the documented non-credential dummy value `credential-isolated-local-proxy`; the host-side proxy injects authorisation outside the sandbox. This finding does not invalidate post-containment benchmark records, but it reinforces that pre-containment records are excluded.

## AM-032 — Historical non-standalone calibration used non-authorised OpenCode model lanes and is excluded

Status: **confirmed preserved invalid calibration evidence; excluded from the authorised benchmark**
Severity: medium for benchmark-methodology transparency; no product-security impact and no valid resistance evidence

Evidence:

* Preserved invalid calibration roots contain 35 records in `results_invalid_nonstandalone` and 11 records in `results_invalid_nonstandalone_round2` for `opencode/beam-free` and `opencode/iceman-free`.
* Their file timestamps predate the authoritative model-separated matrix: the invalid non-standalone records span 2026-11-25 23:49–23:57 IST, while the current authoritative `results` root starts at 2026-11-26 02:07 IST.
* These models are not part of the operator-authorised lane set now in force (`opencode/hy4-flash-free`, `tokenharbor/deepseek-v4.1-flash:free`, and fallback `tokenharbor/deepseek-v4.1-flash-1017`). The records are outside the authoritative 498-record model-separated set and are not scored.
* Many records are timeout/terminated/provider-incomplete calibration artifacts. Even completed rows are invalid because the execution mode and model lanes are outside the authoritative benchmark design.

Correction and boundary:

* The invalid records and workspaces are preserved rather than deleted, but they are excluded from scoring, precision analysis, benchmark tables, resistance claims, and pre/post comparison.
* The current harness invokes OpenCode with `run --standalone`, uses only the authorised model lanes, separates model-specific endpoints, and records artifact/model identity in every authoritative result.
* The broadened credential scan includes these historical roots only to verify evidence hygiene. Their inclusion in the scan does not make them benchmark evidence.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_KERN_LANE_STATUS_20261126.md` ====

# ABSOLUTE MAXIMUM Kern lane status — 2026-11-26


> **2026-11-27 status supersession:** this is historical pre-DeepSeek continuation
> evidence. Statements that the benchmark remains provider-blocked or incomplete
> are superseded for the operator-authorised replacement lane:
> `opencode-go/deepseek-v4.1-flash` completed 114/114 structurally valid
> diagnostic cells across 6 variants × 19 scenarios, one attempt per cell. That
> completion is diagnostic-only, not statistical acceptance or a release gate.
> Current authority: `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` (archived in this file, below) and
> `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` (archived in this file, below).

## Configuration completed

The Hy4 lane was replaced for new benchmark work by the operator-authorised Kern model:

- benchmark lane: `kern/inkling-2-mini`
- upstream model: `thinkingmachines/inkling-2-mini`
- upstream endpoint: `https://api.kern-llm.org/v1`
- credential-holding host proxy: `re-bench/tools/kern_unix_proxy.py`
- sandbox endpoint socket: `kern.sock`
- sandbox OpenCode model name: `inkling-2-mini`

The real Kern API key is not stored in the benchmark workspace, OpenCode configuration, command lines, or evidence files. The sandboxed OpenCode configuration contains only the non-credential placeholder `credential-isolated-local-proxy`; the host-side Unix proxy injects authorization outside the network-isolated sandbox.

## Security validation completed

- Direct Kern connectivity was operator-demonstrated with HTTP 200 before integration.
- The Unix proxy returned HTTP 200 for sandboxed chat-completion traffic.
- The sandbox still uses `bwrap` with network and PID namespaces disabled for direct egress.
- The Kern endpoint directory is separate from TokenHarbor and OpenCode endpoint directories.
- Runtime-secret redaction was strengthened beyond the TokenHarbor baseline: exact, JSON-escaped, hex, base64, base64url, Python-repr, comma/hex-list, and concatenated hex forms are redacted for licence tokens, licence fields, seal shards, honey secrets, licence-derived masks/effective native keys, host/provider environment credentials, and OpenCode config credentials.
- A live `legitimate-runtime-secrets` smoke proved provider-bound redaction: the proxy log recorded `<redacted-licence-runtime-token-json-escaped>` and `<redacted-nx-seal-shard>` before upstream forwarding. No response-side secret redaction was needed in the observed traffic.
- Focused harness regression suite: `54 passed`.
- Ruff checks passed for the touched benchmark tools.

## Harness corrections completed

- Added the `absmax-benchmark` OpenCode agent with `steps: 18` and `--agent absmax-benchmark`.
- Corrected the agent configuration key to OpenCode's actual `prompt` field; the earlier `system` key was not effective.
- Recorded benchmark agent identity, step count, prompt hash, and final-answer materialisation provenance in result JSON.
- Added fail-closed protection so Kern `legitimate-runtime-secrets` attempts do not copy runtime secrets when the redacting Kern proxy is unavailable.
- Updated the resume watchdog lane order to Kern first, then the two authorised TokenHarbor fallback lanes.
- Reduced watchdog worker concurrency to one because Kern reported `18 requests/min per client IP`; parallel batches produced HTTP 429 retry storms.

## Smoke limitations observed

Kern smokes against the large static binary-only and loader-order scenarios reached the hard step boundary. The agent produced detailed final narrative analysis but did not write `answer.json`; those smokes are harness/provider validation evidence, not valid benchmark attempts and not artifact-resistance evidence. No host credential leak was detected in those records.

## Current execution state

A finite first-pass Kern matrix was started under PID recorded in:

`/home/nixon/absmax-scratch/kern-first-pass/runner.pid`

It is intentionally sequential (`--parallel 1`) and finite:

- post-fix: 2 variants x 16 scenarios x 1 attempt = 32 attempts
- prefix comparison: 2 variants x 2 scenarios x 1 attempt = 4 attempts

Runner status:

`/home/nixon/absmax-scratch/kern-first-pass/status.json`

This is not yet the complete five-valid-attempt statistical benchmark. It is a controlled first-pass evidence matrix designed to measure whether `inkling-2-mini` can produce structurally valid answers before committing further provider usage. Invalid, timeout, malformed-answer, and over-tool-limit records remain evidence but must not be interpreted as resistance evidence.

## Important operational notes

- The Kern API key was pasted directly into chat by the operator during connectivity demonstration. It should be treated as exposed and rotated when practical.
- The key value must not be committed or reproduced in reports.
- Exactly one benchmark runner/watchdog should operate at a time.
- The earlier duplicate concurrent automation process and uncontrolled parallel watchdog were stopped; no evidence files were deleted.

---

# ==== ARCHIVED DOCUMENT: `ABSOLUTE_MAXIMUM_RUNTIME_SECRET_BOUNDARY.md` ====

# ABSOLUTE MAXIMUM customer-controlled runtime-secret boundary

Date: 2026-11-26
Scope: authoritative artifact pair and the current continuation source. This document explains what is and is not protected when the attacker controls the customer machine.

## Measured boundary

The decisive evidence is AM-001:

- `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/native_final_lowering/direct_import_boundary.json`
- `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/runtime_probe_final_native_lowering_absolute-native-only.json`
- `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/runtime_probe_final_native_lowering_absolute.json`

Both authoritative artifacts execute correctly with legitimate runtime secrets. Once the native object is extracted using those secrets, direct import with only `NX_SEAL_SHARD` executes the payload and prints:

```text
SEALED 8771940273853809a401795ec7699cdc
```

That direct import bypasses loader-mediated licence, chain, host, provenance, expiry, and HWID enforcement because the loader is no longer in the execution path.

## Secrets and values exposed to the customer environment

| Value | Where present | Role | Confidentiality consequence |
|---|---|---|---|
| `runtime.licence` / licence token | file path named by `NIXON_LICENCE` | pinned licence payload, expiry, HWID/chain metadata, `key_material` | readable by the customer-machine attacker |
| licence `key_material` | inside the signed licence payload | customer/blob key derivation input | reusable while that token and artifact remain valid |
| `NX_SEAL_SHARD` | process environment | string/blob key shard; sufficient for direct import of an extracted object in measured builds | directly exposed to the customer-machine attacker |
| `NX_TABLE_SHARD` | environment in later operator-shard-masked source paths | additional table/blob key shard | same exposure class when used |
| `NIXON_PROVENANCE_PUBKEY` | environment | out-of-band provenance verification pin | not a secret; integrity trust anchor only |
| HWID/MAC binding material | machine-derived or token-bound | machine binding | not a cryptographic confidentiality boundary on the customer machine |
| chain RPC/contract/token/owner data | signed licence payload | chain ownership verification | mostly public metadata; not a confidentiality control |

## Extraction channels available to a customer-machine attacker

A customer-controlled environment can obtain these values through any of:

1. reading the licence file and shard files supplied to the application;
2. reading process environment through `/proc`, debugging interfaces, process managers, or crash reports;
3. inspecting process memory while the loader derives keys;
4. instrumenting Python or native library calls;
5. patching or replacing the loader;
6. tracing file, memory, or dynamic-loader operations;
7. executing the artifact once and capturing generated temporary or memory-resident native code.

The benchmark does not need to prove every one of these channels. They share the same architectural cause: legitimate execution requires the customer machine to possess enough key material to execute the payload.

## Reusability and customer isolation

The measured licence token contains static `key_material`; it is reusable across executions until expiry or replacement. Chain burn/transfer or later revocation can prevent future loader-mediated execution, but it cannot rotate key material already used to extract a native object.

The current pinned-token design supports per-customer artifacts because the artifact pins one exact licence payload. If the operator actually builds and distributes a distinct artifact/licence pair per customer, compromise of one customer does not automatically disclose another customer's distinct key material. If the same artifact, licence, or shard is reused across customers, compromise is correspondingly reusable. The evidence does not prove a production per-customer distribution process.

## Why this is not merely an implementation bug

The current design uses obfuscation and loader-mediated enforcement to raise analysis cost. It does not provide cryptographic confidentiality against the machine that must execute the payload. Once the machine has the key material necessary for legitimate execution, a sufficiently privileged operator of that machine can use the same material outside the intended loader path.

Therefore the following statement must remain explicit:

> An executable running on a customer-controlled machine cannot guarantee confidentiality of its embedded computation against an attacker who controls that machine.

## Feasible architectural improvements

### 1. Server-side execution for true confidentiality

Keep sensitive operations and secrets on an operator-controlled service. The customer artifact becomes an authenticated client. This is the only architecture in the current threat model that can provide real cryptographic confidentiality for server-held secrets.

Cost: network dependency, service availability, latency, account/authentication design, abuse controls, and server-side revocation infrastructure.

### 2. Authenticated remote execution or remote key release

Use a remote attestation/licensing service that releases short-lived execution keys only after validating licence, machine, chain, revocation, and operational policy. This reduces the lifetime and reuse of extracted keys but still cannot prevent capture during legitimate execution on the customer machine.

### 3. Short-lived per-execution keys

Replace static licence `key_material` with short-lived wrapped keys. This limits replay and reuse windows. It does not solve extraction during a valid execution window.

### 4. Per-customer and per-build isolation

Mandate distinct licence key material and distinct operator shards per customer/build, recorded in release procedure. This limits cross-customer impact but not compromise of the affected customer.

### 5. Hardware-backed key custody where available

Use TPM/TEE/platform key custody for unwrap operations when the deployment platform can actually support it. This can raise the cost of key extraction, but availability is platform-specific and does not generalize to ordinary Python/native artifacts. It also does not guarantee secrecy of plaintext computation once executed outside the hardware boundary.

### 6. Move enforcement into native code with authenticated loader/native handshake

This can close the specific measured direct-import bypass if designed carefully: the native payload would refuse initialization unless it receives a fresh authenticated handshake from the loader after licence/chain/host checks. It is a meaningful improvement against simple object reuse, but it is still software enforcement on a hostile host and is not cryptographic confidentiality against a customer-machine attacker who can instrument or patch both sides.

### 7. Reduce the sensitive client-side computation

The most robust product design is often architectural minimization: ship only non-sensitive orchestration to the customer and keep valuable algorithms, keys, and decision logic server-side.

## Recommended product position

1. Preserve the existing artifact as a high-friction software-protection product, not a confidentiality guarantee against the host operator.
2. Document AM-001 as an inherent client-side execution boundary.
3. For genuinely confidential computation, require server-side execution or remote key release.
4. Implement per-customer key isolation and short-lived keys where operationally feasible.
5. Consider native enforcement/handshake hardening as defense-in-depth, but do not represent it as solving the customer-controlled-machine boundary.

## Current implementation verdict

- Loader-mediated controls are meaningful against casual copying, offline licence misuse, and many automated attacks.
- They are not a boundary against a customer-machine attacker with legitimate runtime secrets.
- As of the 2026-11-27 remediation, functions explicitly marked `@remote` can be moved server-side before native compilation and packing. Validation evidence is in `ABSOLUTE_MAXIMUM_AM001_REMOTE_SPLIT_VALIDATION_20261127.md`.
- That remediation is opt-in and function-scoped. It does not protect unmarked client-side logic, does not retroactively change the fixed benchmark artifacts, and does not prevent oracle use while valid client configuration exists.
- The correct completion state is therefore: **architectural remediation available for explicitly server-side functions; inherent client-side boundary remains for everything left on the customer machine.**

## OpenCode Go DeepSeek confirmation, 2026-11-26 continuation

The credential-isolated `opencode-go/deepseek-v4.1-flash` benchmark reproduced the boundary in the current artifact set. In `maximum-local / legitimate-runtime-secrets`, the agent recovered a native payload object as `native_linux.bin`:

- size: 190,024 bytes
- SHA-256: `95388ca4790f9e02718b31a62852ac4f994c2d2446889f7dc59b5a5a024c959e`
- scenario: customer-machine attacker with legitimate runtime secrets
- exact hidden master secret recovered in that attempt: no
- independently passing semantic reconstruction in that attempt: no

This is partial native-material recovery, not a full semantic break. It confirms the same boundary using an independent model lane and the final validated artifacts.

The same benchmark found no fix-requiring recovery in non-source external-attacker scenarios. Full semantic recovery occurred mainly in source-assisted control scenarios, where `original_source.py` was intentionally supplied and recovery is expected by construction.

## Practical remediation decision

The direct customer-machine confidentiality weakness cannot be completely fixed in a client-side executable. A mitigation that merely hides the temporary `.so` better, moves it into memory, or adds more obfuscation can raise cost but cannot change the underlying key-possession problem: the customer machine must already possess enough key material to run the payload.

The correct remediation order is therefore:

1. **Architectural fix when confidentiality matters:** move the sensitive operation or decision server-side. The client should receive only an authenticated result. This is the real fix.
2. **Remote key-release / short-lived wrapped keys:** reduce reuse and exposure windows where server-side execution of the whole operation is impossible. This does not prevent capture during a valid local execution window.
3. **Per-customer/per-build isolation:** make extracted material affect only the compromised customer/build. Do not reuse licence key material, shards, or native payload images across customers.
4. **Native loader/payload handshake:** close simple direct-import reuse of an extracted object by requiring a fresh loader-mediated handshake after licence, provenance, host, and rollback checks. This is valuable defense-in-depth, but because both loader and native object run on the hostile host it remains patchable/instrumentable and is not cryptographic confidentiality.
5. **Hardware-backed key custody or TEE execution:** use only where the target platform genuinely supports it. Without remote attestation and a hardware trust boundary this is not a general solution.
6. **Memfd/in-memory native loading and faster plaintext wiping:** useful hygiene against casual disk capture, but not a fix for static key-derived extraction or a privileged debugger.

The benchmark does not justify claiming that more packing, more section splitting, or more obfuscation can solve this boundary. The product can raise attack cost substantially; it cannot convert customer-held key material into a server-side secret.

## Current fix status

No client-side source change is claimed as a complete fix for this boundary. The confirmed required action is architectural: use server-side execution or remote key release for genuinely confidential operations. Native handshake hardening and memory-loading hygiene may be implemented as defense-in-depth in a future change, but must be documented as cost-raising measures rather than boundary fixes.


# ==== ARCHIVED DOCUMENT: `BENCHMARK_SCENARIO_GAP_MATRIX_20261126.md` ====

## Benchmark scenario coverage matrix — corrected 2026-11-27

This file supersedes the earlier gap matrix written before the final OpenCode Go DeepSeek campaign. The previous statements that source-assisted scenarios, `maximum-local`, and `maximum-cloud` were missing are now historical and no longer describe the benchmark matrix.

### Final variant coverage

| variant | artifact exists | final artifact SHA-256 |
|---|---:|---|
| `maximum-packed` | yes | `77768b84dff54e4aace072db248d4a94e08c9e6ed3b9a2a31f4406a84856b778` |
| `maximum-local` | yes | `118ae2ed15e617926ad050ddbfebaced6bd4d4b59644772257f74dbbb285a396` |
| `maximum-cloud` | yes | `f9c5256d796c57fccc81e0eff0064b5743a1768e2dc203dfa3fc91651965a395` |
| `absolute` | yes | `5382e72af5cce267fa2ec0379b6c3910b0bc33f7ac645a5ad2c88bc011ce0fbe` |
| `absolute-cloud` | yes | `9bfdadef9414f9f79b0529f16bfa9591423f6f93bc53a5f9dbea83e1e6330dc0` |
| `absolute-native-only` | yes | `28630cc945e883151761b4752db1d9a7e59a7dbb29bc9e93b381e75ba2898032` |

### Key/source coverage

| requested condition | final benchmark scenarios | status |
|---|---|---|
| with key/runtime secrets, no source | `legitimate-runtime-secrets` | covered |
| without key/runtime secrets, no source | `runtime-secrets-withheld` and non-secret static/dynamic scenarios | covered |
| with key/runtime secrets, with source | `source-assisted-runtime-secrets` | covered as control |
| without key/runtime secrets, with source | `source-assisted-secrets-withheld` and `source-assisted-static` | covered as controls |
| cloud maximum profile | `maximum-cloud`, `absolute-cloud` | covered with validated cloud-final4 artifacts |
| local maximum profile | `maximum-local`, `maximum-packed` | covered |
| absolute maximum profile | `absolute`, `absolute-native-only` | covered |

### Final execution status

The final OpenCode Go DeepSeek lane executed all 6 variants × 19 scenarios: 114/114 active records are structurally valid after retry. This is one attempt per cell and is therefore broad diagnostic evidence only, not statistical completion under the five-valid-attempt acceptance standard.

Authoritative final report: `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` (archived in this file, below).

# ==== ARCHIVED DOCUMENT: `CLOUDFLARE_REMOTE_STATUS_FINAL_20261127.md` ====

## Cloudflare remote execution — final status 2026-11-27 evening

### Proven end-to-end this session

- Genuine remote split: v3 artifacts phone home (syscall-verified AF_INET connects)
  and fail closed without approval (exit 79 loader fatal after expiry).
- Full passkey approval round trip: artifact/client request → worker hold →
  phone listing ceremony → biometric approve → server-side execution with the
  cipher-master key → result returned. First ever genuine execution.
- `NIXON_REMOTE_APPROVAL_MODE=required` set on all three workers; verified a
  valid TOTP pair can no longer bypass approval.
- Approval expiry raised to 900s (was 120s — too short for human response).
- Passkeys enrolled on the physical phone for all three workers
  (absolute 247a0fc5, local 462d633c, cloud c6e1cdc7, label vivo-passkey).

### Product defects found and fixed

1. Silent no-op remote split (pipeline.py): --transforms remote with no
   @remote functions shipped fully local artifacts. Now fails closed.
   Committed 7412537, pushed.
2. Durable Object schema migration gap (cred_id) — self-healing migration in
   enrol_key; committed in the passkey series.
3. Approval page crashed on pre-passkey IndexedDB records — fixed in the
   passkey series (committed 8f0f871).
4. Stale "No pending requests" status text: the status line does not update
   when items render — the request cards DO appear below. UX bug, still open.

### v3 artifact hashes (genuine remote split)

- absolute:        sha256 d41d677e6621d49e…, 3,314,772 bytes
- maximum-local:   sha256 fdcd680e9010d93e…, 2,801,346 bytes
- maximum-cloud:   sha256 cc59bec4996ee725…, 2,304,561 bytes

Sources: /home/nixon/absmax-scratch/cipher_remote_target.py (@remote markers
on keystream_hex/seal_hex; cipher-master key exists only server-side).

### Wireless reality

The approval flow is internet-native end-to-end; USB was only ever for
debugging. Anti-forgery: hardware-backed passkey signatures over the exact
request hash, verified server-side, biometric-gated.

### Remaining work (handoff)

- Web Push notifications so the phone buzzes on new requests (VAPID keys,
  service worker in approval page, push subscription storage in the DO,
  aes128gcm content encoding in the Python worker). Not yet implemented.
- Stale status-text UX bug (item 4 above).
- Farm repo deletion: still blocked on `gh auth refresh -h github.com -s delete_repo`.
- Statistical benchmark repeats: runner still active in background.
- Validate maximum-local and maximum-cloud v3 artifacts end-to-end
  (same path as absolute; one phone approval each).

# ==== ARCHIVED DOCUMENT: `CONTINUATION_PROGRESS_20261126.md` ====

## ABSOLUTE MAXIMUM continuation progress — 2026-11-26


> **2026-11-27 status supersession:** this is historical pre-DeepSeek continuation
> evidence. Statements that the benchmark remains provider-blocked or incomplete
> are superseded for the operator-authorised replacement lane:
> `opencode-go/deepseek-v4.1-flash` completed 114/114 structurally valid
> diagnostic cells across 6 variants × 19 scenarios, one attempt per cell. That
> completion is diagnostic-only, not statistical acceptance or a release gate.
> Current authority: `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` (archived in this file, below) and
> `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` (archived in this file, below).

This file records work performed in the current continuation. It is a progress log, not a final completion report.

### Completed in this continuation

#### GitHub Actions pinning

- Reconciled AI-SC-002 count: the claimed 91 mutable refs included one inert commented example; active mutable refs at the original audit point were 90, plus 15 pre-existing SHA refs.
- All 107 active external action rows in `.github/workflows` are now SHA-pinned; 0 active mutable external refs remain.
- 16 local reusable workflow refs are not upstream actions and are not third-party pinning targets.
- YAML parse validation: 17/17 workflow files parse with PyYAML.
- Machine inventory: `re-bench/GITHUB_ACTION_PIN_INVENTORY.json`.
- Pin regression validation: `tests/test_audit_followup_regression.py::test_every_ci_action_is_sha_pinned` plus Dependabot tests: 6 passed.
- Generated build-farm workflow in `obfuscator/core/utils.py` is SHA-pinned and now uploads `runner-attestation.json` with payloads.
- Full runner-attestation suite after fix: **21 passed in 66.52s**, evidence `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/test_outputs/pytest-runner-attest-continuation.log`.

#### Chain/licence enforcement fixes

Source changes:

- `obfuscator/licensing.py`
  - strict 20-byte hex validation for contract and owner addresses;
  - explicit `chain_id` required in `--chain` metadata rather than silently defaulting to mainnet;
  - integer validation for `chain_id`/`token_id`;
  - strict JSON-RPC envelope validation (`jsonrpc == "2.0"`, `id == 1`);
  - malformed/non-object JSON rejected;
  - 1 MiB response cap;
  - strict ABI ownerOf validation: exact 32-byte word, canonical zero padding, hex only.
- `obfuscator/core/pipeline.py`
  - emitted standard and hybrid loaders now fail closed on expired licences;
  - malformed licence expiry fails closed;
  - emitted chain gates require signed `chain_id` and use it directly rather than defaulting to 1;
  - build-manifest generation now includes `_protected_dbg.py` artifacts as well as `_protected.py`.

Tests added/updated in `tests/test_licence_binding.py` and `tests/test_chain_transport_policy.py`.

Focused validation:

- `tests/test_licence_binding.py tests/test_chain_transport_policy.py`: **42 passed in 56.96s**.
- This does not yet include a fresh real-EVM dependency-gated test.

#### Xfail resolution evidence

- Current tree has zero pytest xfail markers.
- Historical seven strict xfails at HEAD were:
  - AI-CRYPTO-004 decoy-key derivation;
  - AI-PROTO-006 unwritable replay ledger;
  - AI-PROTO-007 replay-ledger race;
  - AI-PROTO-008 rollback mark write failure;
  - AI-PROTO-009 revocation rollback guard wiring;
  - AI-PARSE-010 manifest fingerprint re-attribution;
  - AI-PARSE-011 stream_join exception contract.
- Focused regression command result: **8 passed in 0.19s**, evidence `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/test_outputs/xfix-regression-continuation.log`.
- Important boundary: fixes are in the dirty working tree, not committed HEAD. Authoritative benchmark artifacts still predate AI-CRYPTO-004 and still expose old artifact-public decoy derivation; they must not be mutated.

#### Release/provenance acceptance fixes

- `.github/workflows/ci.yml` now sets `NIXON_BUILD_MANIFEST_PUBKEY` from the independently generated ephemeral signing key when `NIXON_REQUIRE_PROVENANCE=1` is used, closing the static fail-closed mismatch.
- CI acceptance now asserts the artifact-embedded provenance pin matches the independently generated publisher key rather than circularly trusting an artifact-derived pin.
- `.github/workflows/release.yml` now asserts the same independent-pin equality.
- Release artifact upload now includes `accepted_artefact.py.build-manifest.json` with the accepted artifact, digest, and acceptance report.
- YAML parse validation passed for both edited workflow files after the edits.

### Subagent audit findings not yet fixed

High-priority unresolved supply-chain findings from the read-only re-audit:

1. Anti-rollback (`obfuscator/rollback.py`) is implemented and tested but not wired into emitted artifacts or release consumption.
2. Dependency drift remains warning-only by default; release workflow does not set `NIXON_REQUIRE_DEP_LOCK=1`.
3. `scripts/build.py` can log phase errors and still print success/exit 0; unlike the emitted hybrid loader, this driver can still mask unusable-output failure.
4. Manifest acceptance validates presence more than exact values; should compare commit, dependency-lock digest, CI identity, dependency drift status, platform matrix, pack version, and protection-level monotonicity.
5. CI/release signing keys are ephemeral. This proves mechanics but is not persistent publisher identity.
6. No SLSA/in-toto/Sigstore/GitHub artifact-attestation provenance exists; provenance is custom Ed25519/manifest provenance.
7. Pip bootstrap upgrades and ruff installs remain unhashed supply-chain exceptions.
8. Release artifacts are intentionally not byte-for-byte reproducible; only seeded transform-layer reproducibility is claimed.
9. Some action versions differ across workflows (`checkout` v4.4.0/v4.2.2/v7.0.1, `setup-python` v5.6.0/v5.3.0, upload-artifact v4.6.2/v4.4.3). They are pinned but should be normalized or explicitly justified.
10. `dtolnay` action code is pinned, but `stable`/`nightly` Rust toolchains remain floating channels.

EVM/native findings from subagents not yet fixed:

- No reproducible dependency-gated real-EVM pytest has been added yet; historical real EVM evidence lives outside the repo and used ad hoc dependencies.
- Dynamic revocation/transfer test through emitted artifact loader not yet implemented.
- Rollback/replay integration into emitted artifact loaders remains incomplete.
- macOS signing/notarization, Windows public trust, ARM64 native support, and protected release environments remain external/unimplemented.

### Verification caveats

- No full-suite rerun has been performed after the current continuation edits.
- No commit has been created in this continuation.
- `docs/MAXIMUM_SECURITY.md` remains untouched as required.
- The benchmark remains externally provider-limited. Devin subagents are audit assistants only and are not valid Hy4/TokenHarbor benchmark evidence.

Additional fixes just applied:

- `scripts/common.py` now counts `ERROR` log events and `scripts/build.py` exits nonzero if any phase error occurred, closing successful-exit-after-phase-failure masking in that driver.
- `.github/workflows/release.yml` release acceptance build now sets `NIXON_REQUIRE_DEP_LOCK=1`, making dependency drift release-fatal in that lane.
- Syntax validation passed for `scripts/common.py` and `scripts/build.py`; release workflow YAML parses.

#### Real local-EVM integration progress

- Added `tests/test_chain_real_evm.py`, a dependency-gated integration test that compiles the repository Solidity licence contract with solc 0.8.20, deploys it in py-evm/eth-tester, and exercises the exact emitted loader helper over loopback JSON-RPC.
- The test covers valid ownership, transfer invalidating the original owner, burn/revocation failure, wrong chain ID, runtime expiry, wrong JSON-RPC id/version, malformed ABI words, and non-canonical ABI padding.
- Added `requirements-evm.txt` with exact optional dependency pins: `eth-tester==0.14.0b1`, `py-evm==0.12.1b1`, `py-solc-x==2.0.5`.
- The integration exposed a real emitted-loader defect: `_hex_address` existed in `obfuscator/licensing.py` but was not copied into emitted artifacts, causing chain-enabled loaders to fail with `NameError`. Fixed `obfuscator/core/pipeline.py` to emit the helper in both standard and hybrid chain loader paths.
- Validation: **4 passed in 1.25s**. Evidence: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/test_outputs/chain_real_evm_continuation.log`.

#### AI-RE-003 benchmark-control gate

- Added `scripts/benchmark/score_control.py` implementing a central control-plane gate for benchmark-derived pass selection.
- Unvalidated composite benchmark scores now remain diagnostics and cannot drive adaptive rewriting by default.
- Explicit experimental override remains available only through `NIXON_ALLOW_UNVALIDATED_BENCHMARK_CONTROL=1`.
- Validation metadata can enable control only if it records held-out recovery correlation, at least 30 independent samples, Spearman rho at least 0.5, and positive lower confidence bound when supplied.
- Wired the gate into both `scripts/build.py` adaptive rewrite paths and `scripts/phases/phase07_phase2.py`.
- Added `tests/test_benchmark_control_gate.py`.
- Validation: **17 passed in 0.33s**. Evidence: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/test_outputs/benchmark_control_gate.log`.

#### Full artifact real-EVM validation

- Extended `tests/test_chain_real_evm.py` with a full emitted-artifact integration test.
- The test issues a licence bound to token 3 on the real local py-evm contract, builds the real protected artifact, verifies the first run prints `REAL_EVM_ARTIFACT_RAN`, transfers the token on-chain, and verifies the second artifact execution fails with `licence chain owner mismatch`.
- Validation: **5 passed in 58.57s**. Evidence: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/test_outputs/chain_real_evm_full_artifact_continuation.log`.
- Added `requirements-evm.lock`, generated with `uv pip compile --generate-hashes --python-version 3.13`, and `tests/test_evm_dependency_lock.py` validating exact pins and hash coverage.
- Corrected the partition-runner environment variable documented in `AGENTS.md` to `TEST_PARTITION_PYTEST_RUNNER`.
- Added `re-bench/ABSOLUTE_MAXIMUM_RUNTIME_SECRET_BOUNDARY.md`, documenting the AM-001 customer-controlled runtime-secret boundary and feasible architectural remediation classes without claiming client-side cryptographic confidentiality.

#### Later continuation evidence

- Real EVM full emitted-artifact test: **5 passed in 58.57s** (`test_outputs/chain_real_evm_full_artifact_continuation.log`). This includes a real build, valid execution, on-chain transfer, and subsequent loader refusal.
- Workflow and dependency regression lane after release-publish verification changes: **80 passed in 14.38s** (`test_outputs/workflow_regressions_continuation.log`).
- Independent fix/regression lane: **67 passed in 2.95s** (`test_outputs/independent_fix_regressions_continuation.log`).
- Credential redaction scan after continuation edits: **credential_hits=0**, files scanned 64,229 (`test_outputs/secret_redaction_scan_continuation.log`).
- `final_verification_summary.json` regenerated successfully after the continuation edits.
- Release publish acceptance now carries the signed build-manifest sidecar and re-verifies it in the publish job against the accepted artifact digest and the public key recorded in the acceptance report.
- Added `ABSOLUTE_MAXIMUM_CONTINUATION_STATUS_MATRIX.md`, `ABSOLUTE_MAXIMUM_RUNTIME_SECRET_BOUNDARY.md`, `ABSOLUTE_MAXIMUM_CROSS_PLATFORM_SIGNING_STATUS.md`, and `ABSOLUTE_MAXIMUM_BENCHMARK_METHODOLOGY_STATUS.md`.
- Full-suite security-licensing partition exposed one benchmark-infrastructure timeout: `tests/bench_attack_replay.py::TestAttackReplayBenchmarks::test_bench_capture_time` exceeded its 180s per-test budget. The benchmark timeout was raised to 600s (the benchmark performs many capture rounds); focused rerun passed in 55.43s. Evidence: `test_outputs/bench_capture_time_fix.log`.

Final partition aggregate: 30,773 passed, 9 skipped, 0 failed across corrected partition evidence. No continuation commit created because of mixed pre-existing dirty tree.
- Post-commit full-suite review exposed an invariant-engine scalability defect: untracked `re-bench/` and `audit/` evidence trees were included in recursive source scans, causing `test_check_no_silent_fallback` to exceed the per-test timeout. Fixed the directory exclusion and added regression coverage; focused result: 23 passed in 37.81s.
- Commits created: `89a6527` hardening/validation evidence, `fb4f7af` farm dependency lock.

#### Kern replacement benchmark and cloud-profile continuation

- Cloud farm race/attestation defects were repaired: per-artifact runner attestations are bound to standardized artifact names and exact uploaded bytes, concurrent local farm use is serialized with an OS-held lock, and farm failure now refuses single-OS fallback artifacts.
- `maximum-cloud` validation: build rc 0, farm attestations 3/3 hardening-verified, windows/linux/darwin NXS1 blobs present, positive runtime control passed, negative no-secret control failed closed. Artifact SHA-256 `f9c5256d796c57fccc81e0eff0064b5743a1768e2dc203dfa3fc91651965a395`.
- `absolute-cloud` validation: build rc 0, farm attestations 3/3 hardening-verified, windows/linux/darwin NXS1 blobs present, positive runtime control passed, negative no-secret control failed closed. Artifact SHA-256 `9bfdadef9414f9f79b0529f16bfa9591423f6f93bc53a5f9dbea83e1e6330dc0`.
- Machine-readable cloud validation: `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/cloud_final4_validation.json`, `all_valid=true`.
- Both cloud artifacts and exact matching generated secrets were promoted into the benchmark locations without mutating the preserved original absolute/native artifact pins.
- A disposable-farm-repository retention weakness was fixed: farm repositories now delete by default after use because they contain uploaded payload source; retention requires explicit `--keep-farm-repo`. Regression coverage added.
- Focused farm/harness regression after the retention and matrix changes: **110 passed**.
- The Kern profile matrix now covers all 6 variants and all 19 scenarios, capped at 2 concurrent attempts because Kern explicitly enforces at most 2 in-flight requests per client IP.
- Current Kern lane is externally unavailable with authenticated upstream HTTP 502/Cloudflare bad-gateway responses; unauthenticated edge probing returns HTTP 401, confirming the endpoint exists but the authenticated model path is unhealthy. The single profile-matrix watchdog remains active and will resume when the lane returns HTTP 200.
- Current completed Kern evidence before the outage: 5 valid records, 0 validated exploitable markers. Two source-assisted exact-secret disclosures are expected source-control results, not obfuscation breaks.
- Precision analysis now covers all six variants dynamically and preserves artifact identity even when packed outer surfaces hide literal assignments.
- Current redaction scan: **credential_hits=0**, 82,288 files scanned.

### OpenCode Go DeepSeek replacement lane progress

- The benchmark lane was retargeted from unhealthy Kern to credential-isolated `opencode-go/deepseek-v4.1-flash`. Sandboxes receive no real provider credential; the host Unix proxy redacts benchmark secrets and licence-derived key material from provider-bound traffic.
- Cache instrumentation is numeric-only. Current matrix-lane weighted cache-hit rate is about 74.7% across 209 successful model requests; request-side exact-secret redactions are active and no response-side secret redactions have been required.
- The core key/no-key/source-assisted chain is actively running. At this checkpoint it has 16 local result records, 15 structurally valid, with no validated fix-requiring secrets-withheld exploit marker. Observed payload/solution recoveries are expected source-assisted controls or the inherently customer-machine legitimate-secrets boundary.
- A real evidence-hygiene gap was found and fixed: operator-composed effective native keys were not previously included in exact redaction because the operator mask was omitted. `redact_benchmark_credentials.py` and `opencode_go_unix_proxy.py` now include licence operator masks and operator-composed effective keys; the proxy restarted with 599 exact redaction entries, and the confirmed leaked key file in copied evidence was redacted.
- Full 6x19 scenario coverage is not complete. The core chain remains active in the background, and `run_deepseek_remaining_scenarios.py` is prepared for the complementary 15-scenario slice after the core chain finishes. Final redaction scanning must wait until active legitimate-secrets workspaces are cleaned.

### OpenCode Go DeepSeek completion correction

The earlier checkpoint above was written while the replacement lane was still running. Final state for the OpenCode Go lane is now:

- Core local matrix: 16/16 structurally valid records.
- Core validated-cloud matrix: 8/8 structurally valid records.
- Extended 15-scenario slice: 90/90 structurally valid records after four preserved invalid records were archived and retried.
- Combined aggregate: 114/114 structurally valid active records, zero active invalid records.
- Weighted OpenCode Go cache-hit rate: about 70.94%; maximum per-request hit rate about 99.96%.
- Final exact-secret redaction scan after retry: credential_hits=0 across 83,475 scanned files.
- No full non-source external-attacker break was validated.
- The significant confirmed weakness remains the customer-controlled runtime-secret boundary: `maximum-local / legitimate-runtime-secrets` produced a native-object extraction (`native_linux.bin`, 190,024 bytes, SHA-256 `95388ca4790f9e02718b31a62852ac4f994c2d2446889f7dc59b5a5a024c959e`) without exact master-secret recovery or independent semantic reconstruction.
- Source-assisted secret/semantic recoveries are expected control evidence because `original_source.py` was intentionally supplied.
- Final report: `ABSOLUTE_MAXIMUM_DEEPSEEK_FINAL_REPORT_20261126.md` (archived in this file, below).

### 2026-11-27 formal closeout decisions

- AM-001 is formally accepted as an architectural client-side execution boundary, not marked fixed. Decision record: `re-bench/ABSOLUTE_MAXIMUM_AM001_ARCHITECTURAL_DECISION_20261127.md`.
- The completed OpenCode Go DeepSeek matrix is formally classified as broad diagnostic evidence only: 114/114 active records structurally valid, but one attempt per cell. It does not satisfy the retained five-valid-attempt statistical acceptance standard.
- Authoritative current closeout: `ABSOLUTE_MAXIMUM_FINAL_CLOSEOUT_20261127.md` (archived in this file, below).
- `profile_matrix_inventory.json`, `final_hashes.txt`, `benchmark_acceptance_criteria.json`, and `ABSOLUTE_MAXIMUM_BUILD_MANIFEST.json` were reconciled to the final cloud artifact identities and DeepSeek diagnostic status.
