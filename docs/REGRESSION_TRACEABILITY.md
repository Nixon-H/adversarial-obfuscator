# Benchmark-campaign findings and regression traceability matrix

Status of this document: current reference (validate citations with
`python3 scripts/audit/citation_check.py`). Consolidates every finding of the
2026-12-02 four-round adversarial campaign (ten lanes), the pre-campaign
deep-trace corrections, and the post-round fixes — with per-fix regression
coverage identified by exact test name, or the honest absence of it.

Campaign evidence: `re-bench/` cross-references plus attacker reports in the
benchmark workspace; the authoritative campaign narrative is
`docs/MAXIMUM_SECURITY.md` §13. This document is the engineering ledger:
what broke, what fixed it, and what proves the fix stays fixed.

## 1. Implementation defects found and fixed

### F1 — HWID-unlock fingerprint mismatch (availability defect)

| Aspect | Evidence |
|---|---|
| Original defect | The emitted runtime `_nx_hwid_unlock` derived PBKDF2 from the MAC address only, while the build sealed the hwid pack with the full composite fingerprint `node\|mac\|machine-id\|platform` (per `obfuscator/trial_bind.py::fallback_fingerprint`). The Python fallback would have been bricked on its own licensed host. |
| Discovery | Round-1 dynamic/unpacking lanes: offline key-derivation reversal showed the two derivations could never agree. |
| Component | loader emission in `obfuscator/core/pipeline.py::generate_hybrid_loader_script` (emitted `_nx_hwid_*` helpers). |
| Root cause | Divergent implementations of "the fingerprint": build side used the composite, emitted runtime used MAC-only; nothing compared them byte-for-byte. |
| Fix | Emitted `_nx_hwid_dynamic()` collecting node/mac/machine-id/platform byte-identically to `fallback_fingerprint()`; runtime unlock derives the composite. |
| Commit | `21d14d9a` |
| Regression tests | `tests/test_hwid_lock_integration.py::test_inline_unlock_roundtrip_same_host` — reproduces the original failure condition: the lock is sealed with the composite fingerprint, so an emitted runtime still deriving MAC-only cannot open it; `test_inline_unlock_matches_reference_unlock` cross-checks against `hwid_lock.unlock_payload`. |
| Artifact verification | YES — round-2 adaptive re-attack (report `round2_verification.md`) confirmed runtime unlock derives exactly the sealed fingerprint on the fixed artifact; round-3 dynamic lane brute-force-confirmed the HMAC relationship. |
| Untested residue | Multi-interface host variance (see D1) is operational, not this defect. |

### F2 — Self-check substring-exclusion injection lanes (integrity defect)

| Aspect | Evidence |
|---|---|
| Original defect | The merkle/HMAC self-check excluded lines from hashing by substring: any line containing the CK/HM hex value or the text `_NX_CFI_SEQ = ` was invisible to the integrity hash — a zero-cost injection lane. |
| Discovery | Round-4 white-box lane: `p5_killswitch.py` injected a kill-switch patch onto such lines; 7/7 patched artifacts executed with the integrity check intact. |
| Component | Three filter sites in lockstep: runtime emitter `_nx_self_check` `filtered_lines`, build-side `_stamp_hybrid_selfcheck`, verification mirror — all in `obfuscator/core/pipeline.py`. |
| Root cause | Substring exclusion was broader than the self-reference exclusion requires; neighboring constants already used exact-shape matching after an earlier measured bypass, but CK/HM/CFI_SEQ did not. |
| Fix | Exact-assignment-shape exclusion (`NAME = "value"` with a single-quoted literal) at all three sites, in lockstep; the built-in desync guard fails the build if the filters ever disagree. |
| Commit | `4901e8e6` |
| Regression tests | `tests/test_selfcheck_injection_lane.py` (added in `c9848f64`): `test_injection_on_ck_value_bearing_line_is_hashed`, `test_injection_appended_to_slot_line_is_hashed`, `test_injection_on_cfi_seq_text_line_is_hashed` reproduce the exploit shapes against the real emitted `_nx_self_check`; `test_untampered_stamped_artifact_passes` (positive), `test_exact_slot_lines_remain_excluded` (exclusion narrowness), `test_build_and_runtime_filters_agree_on_stamped_output` (desync class). |
| Artifact verification | YES — post-fix manual injection on a hex-bearing line produced `merkle expected=… got=…` mismatch and exit 137 at runtime. |
| Untested residue | Injection vectors targeting the `_NX_PROV_SIG`/`_NX_PROV_PK` exclusion shapes follow the same exact-shape rule; covered by the same test class logic but not independently reproduced. |

### F3 — Unauthenticated push-subscribe lane (service authz defect)

| Aspect | Evidence |
|---|---|
| Original defect | `_handle_subscribe` in the generated Cloudflare worker performed no authentication of any kind; any party could register or clobber any customer's push endpoint. |
| Discovery | Round-4 service-side lane against the live workerd runtime: unsigned subscribe returned `{"subscribed": true}`. |
| Component | worker template `_WORKER_TEMPLATE` in `obfuscator/cloudflare_remote.py` (server) and the enrolment-page JS (client). |
| Root cause | Design rationalization ("low-value capability") implemented as zero authentication; the phone deliberately lacks the HMAC secret, so HMAC was unavailable — but the enrolled passkey was never considered as the binding credential. |
| Fix | Subscribe requires a WebAuthn assertion from an active enrolled key over a canonical message covering customer+key_id+endpoint+ts (`_subscribe_message`), verified by `_webauthn_verify` exactly like an approval decision; client signs inside the user-gesture flow. |
| Commit | `558d0b77` |
| Regression tests | `tests/test_cloudflare_remote.py::test_subscribe_rejects_unauthenticated_requests` (exact exploit shape + key_id-without-signature), `test_subscribe_accepts_passkey_signed_request` (positive, verifies storage row), `test_subscribe_assertion_is_endpoint_bound` (assertion over endpoint A cannot authorize endpoint B), `test_subscribe_rejects_stale_timestamp`. |
| Artifact verification | YES — live: the patched worker running in real workerd on localhost:8787 answered the exact exploit request with `{"error":"bad request: malformed subscribe identity"}` (see §4, live-verification record). |
| Untested residue | Positive live enrolment→subscribe flow with a real browser passkey is not automatable in CI; simulated by `_Phone` ECDSA harness instead. |

### F4 — Enrolment tokens co-travel with customer credentials (operational/provisioning defect)

| Aspect | Evidence |
|---|---|
| Original defect | `write_customer_provisioning` embedded single-use enrolment tokens in the customer bundle, so any customer could self-enrol a software passkey and self-approve unlimited oracle calls — the root of the round-4 closed-form extraction of the remote pricing logic. |
| Discovery | Round-4 service-side lane: full oracle chain measured end-to-end against the live worker. |
| Component | `obfuscator/cloudflare_remote.py::write_customer_provisioning` (+ CLI output + DEPLOYMENT template). |
| Root cause | Authority placement, not cryptography: the token is the sole enrolment authority; it never needed to travel with the credentials it constrains (tokens are deterministic derivations of the master secret). |
| Fix | Tokens written to a separate operator-only `…-enrolment-tokens.json` (owner-only, exclusive create), never into the customer bundle; deployment template and CLI state the separation requirement. |
| Commit | `bf87a5aa` |
| Regression tests | `tests/test_cloudflare_remote.py::test_master_and_customer_provisioning_files_are_owner_only` — asserts `"enrolment_tokens" not in` the customer file, the tokens file exists with owner-only permissions, tokens present inside it. |
| Artifact verification | Construction-level: provisioning output shape verified by test; the attack chain is broken by construction (no valid token → enrolment rejected regardless of attestation). |
| Untested residue | Nothing forces an operator to keep the files apart in transit — procedural, documented in MAXIMUM_SECURITY §13 "Required operational procedures". |

### F5 — Native path carried no HWID enforcement (node-lock bypass)

| Aspect | Evidence |
|---|---|
| Original defect | The hwid lock sealed only the fallback blob; native blobs were enveloped with the hwid-independent effective key, so the artifact as shipped ran on any host through `_load_native` — and `--native-only` builds had no hwid enforcement at all. |
| Discovery | Round-3 dynamic lane analysis; confirmed `native/enforcement.c` contains no hwid logic. |
| Component | native blob packing in `obfuscator/core/pipeline.py::generate_hybrid_loader_script` and the loader template's `_load_native`. |
| Root cause | Enforcement was content-sealing, and the sealing was only applied to one of the two payload carriers. |
| Fix | The raw module image is hwid-sealed with the same `lock_payload` keyed by the same operator fingerprint before envelope encryption; `_load_native` unwraps at both decryption points before dlopen. No C changes: the loader is always Python and orchestrates both paths. |
| Commit | `b416e87e` (+ docs `b96d1661`) |
| Regression tests | `tests/test_hwid_lock_integration.py::test_native_blob_hwid_wrapped_when_lock_enabled`, `test_native_blob_unlock_fails_for_wrong_host`, `test_native_blob_unwrapped_when_lock_disabled`, `test_loader_native_path_invokes_hwid_unwrap`. |
| Artifact verification | YES — correct-host end-to-end build: artifact runs; its embedded blob decrypts to the hwid pack and unwraps through the artifact's own key reconstruction/dynamic fingerprint/unlock helper into a valid ELF image. |
| Untested residue | Legacy packed-loader lineage (non-hybrid) has no hwid-lock at all — documented scope note, not a regression; wrong-host e2e process-level refusal verified at unit/integration level rather than by shipping to a second physical host. |

### F6 — CI/test-contract drift after F1 (test-suite regression)

| Aspect | Evidence |
|---|---|
| Original defect | Two hwid tests encoded the pre-fix MAC-only semantics and failed post-F1; `--test-timeout` (repo tooling) missing from the foreign-flags list failed the CLI-flag audit. |
| Discovery | CI run 46754517069 (3 failures / 31,850 on Python 3.10). |
| Fix | Tests updated to the corrected composite-fingerprint contract; `--test-timeout` added to repo tooling list. |
| Commit | `10d14e96` |
| Regression tests | Self-covering (the tests are the contract). |
| Artifact verification | n/a |

## 2. Structural findings — documented, not defects (no fix intended)

| Finding | Lane | Where documented |
|---|---|---|
| Customer-model client-side recovery is total (secrets, logic, standalone re-execution) — structural truth | rounds 1–4, all customer lanes | MAXIMUM_SECURITY §13; RESEARCH.md |
| Black-box static recovery is zero at the operator-shard mask (~30M brute-force candidates dead) | rounds 1, 3 | MAXIMUM_SECURITY §13 |
| Per-build shard rotation defeats returning adaptive attackers with zero tooling change | round 2 | MAXIMUM_SECURITY §13 |
| Native compilation raises analysis effort but no stronger confidentiality class (100/100 sealed records recovered statically with shard) | round 3 native | MAXIMUM_SECURITY §13 |
| Oracle-extraction boundary: remote logic safe from static theft, extractable by chosen-input analysis in proportion to approved query budget | round 4 service | MAXIMUM_SECURITY §13; RESEARCH.md |
| `fmt:none` attestation acceptance is documented design (consumer passkeys withhold attestation; rpIdHash/flags/challenge/COSE verified) | round 4 service | cloudflare_remote `_parse_attestation` docstring |
| `totp=null` in approval mode is by design (approval is the stronger layer) | round 4 service | cloudflare_remote `totp_required` logic |
| HMAC layer airtight — zero forgeries, replays, or throttling bypasses | round 4 service | MAXIMUM_SECURITY §13 |
| Fork-guard blocked all memory acquisition (3/3); ptrace syscall-level tracing remains possible — documented boundary | round 3 dynamic | MAXIMUM_SECURITY §13 |
| dataclass-synthesized methods leak field names through the audit channel even in native runs | round 4 shapes | MAXIMUM_SECURITY §13 |
| Cython `.so` leaks `checksum`/`_nx_call_remote` internals via dynamic symbols | round 4 shapes | MAXIMUM_SECURITY §13 |
| White-box client-side gate removal is structural (customer controls the interpreter) | round 4 white-box | MAXIMUM_SECURITY §13 |

## 3. Operational findings — guidance issued, no code change intended

| Finding | Guidance | Where |
|---|---|---|
| Fingerprint interface selection fragile on Docker hosts (first sorted non-lo interface may be ephemeral `br-*`) | pin explicit `--access hwid=` collected on the customer machine close to delivery, or `HWID:` static fingerprints | MAXIMUM_SECURITY §13 (round-3 addendum) |
| Operator bypass env vars equally available to customers (`NIXON_STDLIB_AUDIT_OFF`, `NIXON_SNAPSHOT_OFF`, `NIXON_LADDER_DEBUG`) | diagnostic conveniences, not controls — documented as such | MAXIMUM_SECURITY §13 |
| Campaign builds were not licence-bound (`_NX_LICENCE_BOUND=False`) — licence-gate resistance unmeasured | future campaign consideration | MAXIMUM_SECURITY §13 |

## 4. Live-service verification record (subscription fix)

| Question | Answer |
|---|---|
| Original defect | F3 — unauthenticated write to customer push-endpoint state |
| Fix commit | `558d0b77` |
| Live surface exercised | Real Cloudflare workerd runtime (`wrangler dev`, wrangler 4.170.0) serving the generated worker project at `http://localhost:8787/`, master-secret mode with durable-object security registry |
| Exact request | `POST /` `{"type":"subscribe","version":1,"customer":"bench-customer","endpoint":"https://attacker.example.com/x"}` — the exploit shape used by the round-4 lane |
| Response after fix | HTTP 200 `{"error":"bad request: malformed subscribe identity"}` — rejected before any state write (pre-fix response was `{"subscribed": true}`) |
| Positive case | Covered by unit/integration harness (`_Phone` ECDSA passkey emulation): `test_subscribe_accepts_passkey_signed_request` — a live browser-passkey positive cannot be automated without a real WebAuthn authenticator; this is an explicit evidence-boundary statement |
| Reproducible | Yes: worker project deterministic from template; the exploit-shape negative is exactly reproducible |
| Secrets handling | Master secret and customer credentials remained in `.dev.vars`/provisioning files; none printed to logs or reports |
| Verdict | The live evidence proves the negative case (exploit rejected) against the real runtime — distinct from the mocked unit coverage, which additionally proves the positive and binding cases |

## 5. Fix-coverage summary matrix

| Finding | Fix commit | Regression test (exact) | Artifact-level verification | Status |
|---|---|---|---|---|
| F1 hwid fingerprint mismatch | `21d14d9a` | `tests/test_hwid_lock_integration.py::test_inline_unlock_roundtrip_same_host` | round-2 adaptive artifact re-attack | **Covered** |
| F2 self-check injection lanes | `4901e8e6` | `test_selfcheck_injection_lane.py` (6 tests, added `c9848f64`) | post-fix runtime injection refusal | **Covered** |
| F3 unauthenticated subscribe | `558d0b77` | `tests/test_cloudflare_remote.py::test_subscribe_rejects_unauthenticated_requests` + `..._accepts_passkey_signed_request` + `..._assertion_is_endpoint_bound` + `..._rejects_stale_timestamp` (4 tests) | live workerd exploit rejection | **Covered** |
| F4 enrolment token co-travel | `bf87a5aa` | `tests/test_cloudflare_remote.py::test_master_and_customer_provisioning_files_are_owner_only` | construction-level provisioning output | **Covered** |
| F5 native hwid binding | `b416e87e` | `tests/test_hwid_lock_integration.py::test_native_blob_hwid_wrapped_when_lock_enabled` + `..._unlock_fails_for_wrong_host` + `..._unwrapped_when_lock_disabled` (3 tests) | correct-host e2e build + ELF unwrap | **Covered** |
| F6 test-contract drift | `10d14e96` | self-covering | n/a | **Covered** |

No fixed defect currently lacks a regression test reproducing its original
failure condition. This was not true at campaign end — F2's coverage was added
in `c9848f64` during this audit; every other fix already carried coverage that
reproduces the failure shape, verified by reading the tests rather than
inferring it from their names.

## 6. Pre-campaign deep-trace corrections (context, not campaign defects)

Recorded for completeness — these predate the campaign and are documented in
`docs/MODULE_REFERENCE.md` and commit series `83d0e51f..c0185107`:
`py_matrix` registry-only (no non-test callers; real version gate in
LOADER_HEAD), `compress_contest`/`all_preserve` actually wired,
`c_core_build` FHE/ORAM symbols unimplemented (pure-Python fallback a no-op —
documentation must never claim active FHE/ORAM protection), `wrapper_jit`
unwired-by-design. Citation tooling extended for C symbols in `64cf98fa`.
