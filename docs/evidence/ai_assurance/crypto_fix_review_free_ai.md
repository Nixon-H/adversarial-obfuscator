# Free-Model AI-Assisted Review of the Crypto Remediation

**Model:** Iceman Contributor Free via the `iceman-implementer` subagent (free OpenCode model lane).
**This is AI-assisted review, not a human cryptographic audit.**

# AI-assisted review: crypto remediation (F-1..F-9, F-4 withdrawn)

**Scope (read-only):** `<operator-local>/remediate-wt` (HEAD `8c03c8d5`, clean worktree). Reviewed diff `9a940916..HEAD` limited to:
- `obfuscator/section_split.py`
- `obfuscator/core/pipeline.py`
- `obfuscator/core/crypto_profile_v2.py`
- `obfuscator/build_manifest.py`
and the corresponding tests (`tests/test_section_split.py`, `tests/test_crypto_profile_v2.py`, `tests/test_seed_reuse_finding.py`).

**Important limitation:** This is an AI-assisted code review, not a human cryptographic audit, not a formal proof, and not a penetration test. Verdicts are based on source inspection plus focused tests.

## Per-finding verdicts

| Finding | Verdict | Evidence / notes |
|---|---|---|
| F-1 section nonce/pack identity binding to key+payload digest | **Correct (for stated issue)** | `split_sealed()` now derives `_nonce_base` from `b"nx-section-nonce-base-v2:" + seed + key + sha256(payload)` (`section_split.py:238-247`) and derives both `pack_nonce` and per-section nonces from that base (`:249`, `:261`). Same seed+key+same payload remains deterministic (test confirms), but changed payload changes nonces/pack identity and mixed sections fail verification (`test_seed_reuse_finding.py` updated regression). This closes the reported same-key+same-seed nonce/pack-id reuse across changed payloads. |
| F-2 default refusal of legacy v1/v2 section packs with explicit opt-in | **Concern / residual risk** | Python `stream_join()` now refuses non-v3 packs unless `allow_legacy_v2=True` and only accepts legacy versions `None/1/2` (`section_split.py:368-375`). Emitted loaders default to refusing `<3` unless `_NX_ALLOW_LEGACY_V2` is set and accept only versions `{1,2,3}` (`:832-836`, and same pattern in moving/stream snippets). Default refusal is correct. **Residual incompatibility:** explicit legacy opt-in is inconsistent for missing-version packs (`v` absent / treated as 0). Python accepts them with `allow_legacy_v2=True`, but emitted loaders reject them even with `allow_legacy_v2=True` because of `int(pack.get("v") or 0) not in (1, 2, 3)` (`:835-836`). Confirmed by quick harness (see commands): Python returned the payload, emitted loader returned `None`. This only affects explicit opt-in, but it contradicts "explicit opt-in for genuine legacy artifact" for v1 packs that have no `v` field. |
| F-3 unsigned crypto manifest refusal | **Correct (for stated issue)** | `verify_manifest()` now rejects manifests carrying crypto metadata (`metadata_mac` or `profile`) when there is no signed/trusted anchor (`build_manifest.py:544-557`). Legacy manifests without crypto metadata keep prior hash/signature behavior. New test `test_unsigned_crypto_manifest_is_not_accepted_as_verified` covers unsigned refusal and tampered unsigned crypto manifest. Minor note: `metadata_mac_verified` is set to `False` on the crypto-metadata path but never set to `True` after successful signed verification, so the field is not a positive verification signal. |
| F-4 | **Withdrawn** | Not reviewed as a fix (per prompt: withdrawn after RFC 7539 Poly1305 known-answer vector). |
| F-5 key zeroization before payload execution | **Correct (observed patched paths)** | `_exec_fallback()` now wipes `encrypted/compressed/raw` and calls `_nx_zeroize_key_material()` before payload execution (`pipeline.py:4363-4371`). Native load path now zeroizes key material before memfd/dlopen for every profile, not only native-only (`pipeline.py:4610-4616` comment/code). Existing helper zeros `BLOB_KEY` and `_NX_EFF_KEY` (`pipeline.py:4023-4031`). I did not prove all execution paths; review is limited to inspected paths and tests. |
| F-6 v2 rollback lineage root | **Correct (for stated issue)** | v2 reconstruction now computes/stores `_NX_ROLLBACK_ROOT` from stable salt/lineage (`sha256(b"nx-rollback-root:" + salt)`) before returning (`pipeline.py:6013-6025`), matching legacy intent. `test_v2_rollback_lineage_root_uses_customer_salt` passes. Fallback is best-effort (`except: pass`), which matches existing posture but means root may be absent on unexpected errors. |
| F-7 explicit nonce test-only enforcement | **Correct** | `seal_envelope()` rejects explicit `nonce` unless `_test_only_nonce=True` (`crypto_profile_v2.py:437-442`). Internal production helpers (`seal_envelope_random`, `seal_with_root_random`) pass `_test_only_nonce=True` (`:459-474`). Tests updated/added (`test_explicit_nonce_requires_test_only_flag`). This prevents accidental production explicit-nonce reuse; it is not a hard cryptographic impossibility barrier against an intentionally misused API flag. |
| F-8 HKDF purpose validation | **Correct (for stated validation)** | `_nx_v2_expand_info()` now rejects non-printable/non-ASCII-space purpose strings and delimiters `|;=,` (`crypto_profile_v2.py:145-151`). `test_purpose_key_rejects_delimiters_and_spaces` covers bad delimiters/spaces/empty. |
| F-9 artifact-core nonce derived from a keyed plaintext PRF | **Correct (for stated issue)** | Artifact-core nonce is derived as `HMAC-SHA256(encryption_key, b"nixon-artifact-core-nonce-v1|" + compressed_core_plaintext)[:12]` (`pipeline.py:8488-8498`) instead of build-seed-only bytes. This binds nonce to key and sealed plaintext, so same-seed changed payloads produce different nonces while same inputs remain deterministic. `test_f9_core_nonce_changes_with_plaintext_under_same_seed` passes. |

## Concrete defect / concern

1. **F-2 explicit opt-in inconsistency for missing-version legacy packs (low/compatibility, opt-in path only).**
   - `obfuscator/section_split.py:368-375` (`stream_join`) allows `pack_version in (None, 1, 2)` when `allow_legacy_v2=True`.
   - `obfuscator/section_split.py:832-836` (emitted join loader; same pattern in moving/stream snippets around the same check) rejects missing version (`0`) when `allow_legacy_v2=True` because of `int(pack.get("v") or 0) not in (1, 2, 3)`.
   - Result: a genuine legacy v1 pack with no `v` field is loadable via Python `stream_join(..., allow_legacy_v2=True)` but rejected by an emitted loader built with `allow_legacy_v2=True`. Default (no opt-in) is safe on both sides.

No other concrete correctness regression was identified in the inspected diff.

## Commands run (with results)

- `git diff --name-only 9a940916..HEAD -- obfuscator/section_split.py obfuscator/core/pipeline.py obfuscator/core/crypto_profile_v2.py obfuscator/build_manifest.py` (identified 4 changed files).
- `git diff 9a940916..HEAD -- ...` (inspected full 307-line diff).
- `TMPDIR=<operator-local> <operator-local>/.local/bin/pytest -q tests/test_crypto_profile_v2.py tests/test_seed_reuse_finding.py tests/test_section_split.py --tb=short -p no:cacheprovider` → **93 passed in 3.35s**.
- `TMPDIR=<operator-local> <operator-local>/.local/bin/pytest -q tests/test_crypto_profile_v2.py tests/test_build_manifest.py --tb=short -p no:cacheprovider` → **70 passed in 2.83s**.
- Quick Python harness (read-only) confirming F-2 opt-in inconsistency for missing-version pack: `python allow_legacy_v2=True: bytearray(b'legacy')`; emitted loader `allow_legacy_v2=True: None`.

## Overall assessment

The remediations for F-1, F-3, F-5, F-6, F-7, F-8, and F-9 appear correctly implemented for the stated issues in the inspected code and pass focused tests. F-2 achieves the default-refusal goal, but has a small opt-in compatibility inconsistency for missing-version legacy packs (loader stricter than Python API). No human cryptographic audit was performed.


## Post-review disposition (2026-12-22)

The one concrete concern above -- F-2's missing-version opt-in inconsistency --
was fixed after this review. `stream_join` now treats an explicit version `0`
like a missing version under `allow_legacy_v2`, and all three emitted loaders
permit version `0` only under the explicit legacy opt-in; a regression test
compares the Python and emitted-loader paths for a v1 pack with no version
field. No other actionable defect was reported. This remains AI-assisted
evidence, not a human cryptographic review.
