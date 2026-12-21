# Migration and Compatibility Guide — `nx-crypto-v2`

## 1. Current profile matrix

| Profile CLI | Canonical id | Native payload envelope | Key derivation | Runtime fallback | Status |
|---|---|---|---|---|---|
| `v1` (default) | `nx-g2-nxs1-v1` | NXS1 custom unauthenticated stream | Legacy SHA-256 XOR masks | Existing hybrid fallback rules | Historical G2; unchanged; kept for compatibility |
| `v2` / `nx-crypto-v2` | `nx-crypto-v2` | NXAE2 ChaCha20-Poly1305 AEAD | HKDF-SHA256 extract/expand | None (strict fail-closed) | New opt-in profile; locally verified; independent review pending |

Unknown profiles are rejected at build time (`SystemExit` with clear
message). v2 requires `--package native-only` (a native payload with no
Python fallback; other packaging modes are rejected when v2 is requested).

## 2. Building a v2 artifact

```bash
python3 -m obfuscator.core.pipeline build payload.py \
  --skip-cloud --in-place --package native-only --crypto-profile v2
```

Reproducible example/verification procedure:

```bash
python3 scripts/build_crypto_v2_example.py \
  --out-dir /path/to/example-build \
  --summary /path/to/example_build_summary.json
```

The example script builds with Cython, inspects the generated loader/manifest,
runs the artifact, and records hashes/checks. Builds use fresh random nonces,
so repeated builds are semantically equivalent but not byte-identical.
Deterministic compatibility/vector verification uses
`tests/fixtures/crypto_profile_v2_vectors.json`.

Optional runtime secret factors (same roles as historical builds):

- `NIXON_RELEASE_PIN` (preferred build/runtime; legacy runtime alias
  `NIXON_PROVENANCE_PUBKEY` only if preferred unset);
- `NX_SEAL_SHARD` / `NX_TABLE_SHARD` or file channels
  (`NX_SEAL_SHARD_FILE`, `NX_TABLE_SHARD_FILE`, artifact-adjacent/cwd
  `nx_*_shard.hex`);
- licence token `--licence token=FILE` + `NIXON_LICENCE_PUBLIC_KEY` at build,
  runtime token via `NIXON_LICENCE`/local search.

Secret values must not be put into build logs/evidence; v2 never embeds pin
or shard values.

## 3. What changes in artifact/manifest

Artifact loader embeds:

- `_NX_CRYPTO_PROFILE = "nx-crypto-v2"`;
- `_NX_CRYPTO_ENVELOPE_VERSION = 2`; `_NX_CRYPTO_CONTEXTS` public map;
- pure-Python runtime source (HKDF + envelope parse/open + shared RFC 8439
  primitive source);
- `NATIVE_BLOBS` entries containing base64 NXAE2 envelopes (`magic NXAE`);
- `FALLBACK_BLOB = "DISABLED"` and fail-closed legacy `_xor_decrypt` stub.

Manifest top-level `crypto` field (inside signed body when manifest signing is
enabled) contains:

- `profile`, `profile_version`, `envelope_format`, `envelope_version`,
  `kdf`, `kdf_id`, `aead`, `aead_id`, `build_id`, `artifact_class`,
  `nonce_policy`, `key_schedule` description;
- `contexts` (public canonical context per platform);
- `platforms` (format/version/ids/nonce hex/context/ciphertext bytes/
  envelope bytes/envelope SHA-256 per platform);
- `metadata_mac` (HMAC-SHA256 under distinct HKDF metadata purpose key);
- `historical_g2_unchanged: true`.

The manifest `native_blob` hashes still describe the **decoded plaintext
object image** (not the envelope), unchanged in meaning. The envelope hash is
recorded separately under `crypto.platforms.<platform>.envelope_sha256`.

## 4. Compatibility with historical artifacts and builds

- Historical G2 artifacts already shipped are self-contained loader files;
  this change does not modify them or their evidence.
- Default `--crypto-profile v1` preserves historical NXS1 emission and legacy
  key-mask semantics; existing v1 focused tests pass.
- Non-hybrid artifact-core ChaCha20-Poly1305 path (`artifact_aead.py`) is
  unchanged and independent.
- Do not relabel historical G2 artifacts/results as v2, and do not retrofit v2
  envelopes into historical benchmark artifacts. New v2 measurements must be
  kept separately from Campaign G2 NXS1 evidence.
- A v2 artifact cannot be opened by a v1 loader and vice versa; cross-profile
  substitution tests confirm failure.

## 5. Verification checklist for operators

1. Inspect artifact for `_NX_CRYPTO_PROFILE = "nx-crypto-v2"`, `NXAE` magic,
   absence of legacy NXS1 decoder (fail-closed stub), and
   `FALLBACK_BLOB = "DISABLED"`.
2. Inspect artifact manifest `crypto.profile == "nx-crypto-v2"`,
   `crypto.envelope_format == "NXAE2"`, KDF/AEAD fields, contexts, and
   per-platform nonce/envelope hash; verify artifact hash and manifest
   signature with your normal trust anchor (`NIXON_BUILD_MANIFEST_PUBKEY`).
3. Run artifact with correct runtime secrets; verify expected payload output.
4. Negative controls: modify a ciphertext/header byte (outer gates may also
   reject), run with wrong/missing release pin or shard, and run on another
   platform/build id; confirm fail-closed non-zero exit and no payload output.
5. Run `tests/test_crypto_profile_v2.py` and vectors; optionally run
   `scripts/benchmark/bench_crypto_profile_v2.py` in your environment.

## 6. Rollback / rotation notes

- Rollback to v1 is a deliberate build-time choice (`--crypto-profile v1`);
  it returns to the historical unauthenticated NXS1 profile and is not
  recommended for new deployments.
- Rotate by rebuilding with a new build id/per-build raw key and rotated
  pin/licence/shards. Old artifacts require old factor values.
- If an auth failure occurs, there is no v2 fallback; fix the runtime factor
  or rebuild; do not patch the loader to reintroduce NXS1.
- Existing manifest validity/pin distribution and artifact rollback controls
  remain separate; v2 envelope AEAD is not a replay/rollback protocol.
