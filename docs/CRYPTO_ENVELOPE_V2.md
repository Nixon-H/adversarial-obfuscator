# NXAE Version 2 Envelope Specification

**Profile:** `nx-crypto-v2` (profile version 2)
**Envelope format:** `NXAE2` (magic `NXAE`, envelope version byte 2)
**Status:** implemented; internal tests/vectors pass; independent review NOT
performed. This specification is normative for v2 artifacts and does not
change the historical `NXS1` format.

## 1. Design requirements

- Unambiguous, versioned binary envelope with no auto-detection fallback to
  NXS1 or legacy XOR.
- All parsing/security fields fixed or length-delimited; exact total length
  required; oversized/truncated/ambiguous inputs rejected.
- Entire header authenticated as AEAD associated data (AAD).
- Nonce is 96-bit fresh random for production; never derived from plaintext.
- Context string is both HKDF-Expand input and envelope header/AAD, and must
  equal the loader's expected context for the selected platform.
- Ciphertext is ChaCha20-Poly1305 ciphertext with 128-bit Poly1305 tag
  appended (`ciphertext || tag`), per RFC 8439 AEAD.

## 2. Binary layout

All multi-byte integer fields are **big-endian**.

| Offset | Size (bytes) | Field | Value / constraints |
|---:|---:|---|---|
| 0 | 4 | `magic` | ASCII bytes `N X A E` (`0x4e 0x58 0x41 0x45`) |
| 4 | 1 | `envelope_version` | `2` (envelope format version; other values rejected) |
| 5 | 1 | `kdf_id` | `1` = HKDF-SHA256 (RFC 5869); other values rejected |
| 6 | 1 | `aead_id` | `1` = ChaCha20-Poly1305 (RFC 8439); other values rejected |
| 7 | 1 | `flags` | `0` (reserved; non-zero rejected) |
| 8 | 12 | `nonce` | 96-bit ChaCha20-Poly1305 nonce; production: fresh OS-random |
| 20 | 2 | `ctx_len` | unsigned 16-bit; must satisfy `1 <= ctx_len <= 1024` |
| 22 | 8 | `ciphertext_len` | unsigned 64-bit big-endian; must be `<= (2^32 - 2) * 64` bytes and equal actual ciphertext length |
| 30 | `ctx_len` | `context` | UTF-8 string, canonical context (see §3); every byte must decode UTF-8 and be printable ASCII `0x20..0x7E` |
| `30+ctx_len` | `ciphertext_len` | `ciphertext` | ChaCha20-Poly1305 ciphertext bytes |
| `30+ctx_len+ciphertext_len` | 16 | `tag` | Poly1305 authentication tag |

Total envelope length MUST equal:

```
30 + ctx_len + ciphertext_len + 16
```

No trailing bytes, no padding, no embedded length ambiguity. Empty plaintext
is allowed (`ciphertext_len = 0`; envelope length = `46 + ctx_len`).

### Associated data (AAD)

`AAD = envelope[0 : 30 + ctx_len]` — i.e. exactly the bytes from `magic`
through the end of `context` (the entire header). It authenticates magic,
version, KDF/AEAD identifiers, reserved flags, nonce, context length,
ciphertext length, and context bytes. The Poly1305 tag authenticates `AAD`
and `ciphertext`; modifying any header field, context byte, nonce, ciphertext
or tag causes verification failure (or a parse rejection before verification).

### Profile/context header fields

The header itself does not carry a separate `profile` byte; the profile is
bound by:
1. the KDF/AEAD/version/magic fields in the authenticated header;
2. the canonical context string required to begin with
   `profile=nx-crypto-v2|envelope=2|format=NXAE2|...`;
3. the HKDF info string containing `purpose=...|envelope=2|kdf=...|aead=...`
   and length-prefixed context.

Cross-profile substitution is therefore rejected by context mismatch and/or
tag verification, and v2 loaders do not accept NXS1.

## 3. Canonical context

`canonical_context()` produces a single-line printable ASCII string with
`key=value` fields joined by `|`:

```
profile=nx-crypto-v2
|envelope=2
|format=NXAE2
|kdf=hkdf-sha256
|aead=chacha20-poly1305
|purpose=<purpose>
|platform=<platform>
|build_id=<build_id>
|artifact_class=<artifact_class>
|customer_salt_sha256=<sha256hex-or-none>
|licence_bound=<0|1>
|operator_bound=<0|1>
|pin_bound=<0|1>
```

(shown on multiple lines for readability; the actual string is a single line
with no whitespace).

Field rules:

- `purpose` examples: `native-payload`, `artifact-metadata`.
- `platform`: `linux`, `windows`, `darwin`, `android`, or `manifest` for the
  manifest metadata MAC context.
- `artifact_class`: `native-only` or `native`.
- `build_id`: printable ASCII non-space token without `|`, `;`, `=`, `,`.
- `customer_salt`: if non-empty, `customer_salt_sha256` is the lowercase hex
  SHA-256 digest of its UTF-8 bytes; if empty, literal `none`. The salt text
  itself is not placed in context or treated as a secret.
- Binding presence flags reflect whether the build used licence token
  material, operator shards, or a release pin. Actual secret values are never
  included.
- Total encoded context length must be `1..1024` bytes. Artifacts embed the
  expected context map for their included platforms; the runtime selects the
  context by platform and requires an exact match.

The context string is public metadata (it contains no secret values). It is
included in the manifest `crypto.contexts` record and in each envelope header.

## 4. Key derivation labels (normative)

HKDF-SHA256 per RFC 5869:

- `HKDF-Extract(salt, IKM) = HMAC-SHA256(key=salt, msg=IKM)`.
- `HKDF-Expand(PRK, info, L)` uses counter bytes starting at 1, `T(i) =
  HMAC-SHA256(PRK, T(i-1) || info || i)`, output truncated to `L`.
- `PRK0 = HKDF-Extract(SHA256("nx-crypto-v2|root-salt|v1\x00" || build_id_utf8), root_key_32)`.
- Successive factors in fixed order:
  `("licence", licence_material)`, `("operator-seal", seal_shard_hex_canonical)`,
  `("operator-table", table_shard_hex_canonical)`, `("release-pin", pin_bytes)`.
  Each factor is encoded as `lp(label, value) = uint16_be(len(label)) ||
  ascii(label) || uint32_be(len(value)) || value`; absent factor = empty value.
  `PRK = HKDF-Extract(PRK_prev, lp(label, value))` for each in order.
- Purpose/context expansion info:
  `b"nx-crypto-v2|purpose=" + purpose_utf8 + b"|envelope=2|kdf=hkdf-sha256|aead=chacha20-poly1305|ctxlen=" + uint16_be(len(context_utf8)) + b"|context=" + context_utf8`.
- `key = HKDF-Expand(PRK, info, 32)`.

The corresponding implementation is `obfuscator/core/crypto_profile_v2.py`
and the emitted loader source uses the same pure-Python source string.

## 5. AEAD computation

Given derived 32-byte `key`, 12-byte `nonce`, `context`, and plaintext `M`:

1. Build header with `ciphertext_len = len(M)` and AAD = header.
2. Encrypt/authenticate with RFC 8439 ChaCha20-Poly1305:
   `body = ChaCha20Poly1305(key).encrypt(nonce, M, AAD) = C || tag16`.
3. Emit `header || body`.

Opening (`_nx_v2_open_with_key` / pure runtime):

1. Parse and validate header per §2; reject wrong magic/version/KDF/AEAD/flags,
   invalid `ctx_len`, oversized `ciphertext_len`, length mismatch, non-ASCII
   context, empty/oversized context.
2. If `expected_context` is provided, require byte-exact context equality
   (`hmac.compare_digest`). The emitted loader always supplies the embedded
   expected context for the selected platform.
3. Compute Poly1305 one-time key from ChaCha20 block counter 0 and expected
   tag over `mac_data(AAD, ciphertext)`.
4. Compare expected tag and envelope tag with `hmac.compare_digest` over all
   16 bytes. On mismatch raise `ValueError("ChaCha20-Poly1305 authentication
   failed")` without decrypting.
5. Only after successful tag verification, decrypt ciphertext with ChaCha20
   counter starting at block 1 into a mutable bytearray. Return it.

There is no plaintext release on parse or authentication failure, and no
fallback path.

## 6. Parser rejection rules

Reject (`ValueError`) if any of:

- total length `< 46` bytes (minimum header 30 + tag 16; context minimum 1);
- magic not `NXAE`;
- `envelope_version != 2`, `kdf_id != 1`, `aead_id != 1`, `flags != 0`;
- `ctx_len == 0` or `ctx_len > 1024`;
- declared `ciphertext_len > (0xFFFFFFFF - 1) * 64`;
- actual total length != `30 + ctx_len + ciphertext_len + 16`;
- context is not valid UTF-8 or contains bytes outside printable ASCII
  `0x20..0x7E`;
- expected context is provided and differs;
- key length != 32 bytes; nonce length != 12 bytes (seal/validation APIs);
- Poly1305 tag mismatch.

Input values are converted to bounded bytes only; `ciphertext_len` is checked
before slicing; parser has no recursion and bounded header/context work.

## 7. Nonce and profile versioning rules

- Production seal (`seal_with_root_random`, `seal_envelope_random`, or
  `seal_envelope` with `nonce=None`) draws `secrets.token_bytes(12)`.
- VM snapshot/restore is an operational randomness boundary. Bounded
  AI-assisted QEMU/TCG memory-state migration-file evidence shows repeated
  initial post-restore `getrandom` outputs when no VM generation ID is
  configured, and no repetition in vmgenid-enabled control runs with a fresh
  restore GUID (`docs/evidence/ai_assurance/vm_snapshot_nonce_extended.md`).
  Same-host live-network migration/fork controls also repeated randomness
  without vmgenid or with a fixed same GUID, but not with fresh auto
  destination GUIDs (`docs/evidence/ai_assurance/vm_live_migration_nonce.md`).
  Deployments that clone VMs should enable generation-ID support with fresh
  per-restore IDs, but random
  nonces remain collision-bound rather than deterministic uniqueness even
  with that mitigation.
- Explicit nonce input is a low-level test-vector facility; callers must not
  reuse a nonce under the same key. Same-key explicit-nonce reuse with
  different plaintext is catastrophic for ChaCha20-Poly1305 and is outside
  the production API.
- A new profile generation must change the profile id / envelope version and
  derivation labels; `nx-crypto-v2` MUST NOT be reinterpreted silently.
- Unsupported version/profile identifiers fail closed at build time or during
  parsing; v2 loaders do not invoke the historical NXS1 decoder.

## 8. Known-answer and interoperability vectors

`tests/fixtures/crypto_profile_v2_vectors.json` contains:

- RFC 5869 HKDF-SHA256 Test Cases 1, 2, 3 (IKM, salt, info, PRK, OKM);
- RFC 8439 ChaCha20-Poly1305 test vector (key, nonce, AAD, plaintext,
  ciphertext, tag);
- deterministic `nx-crypto-v2` envelope vector (public test-only key/nonce,
  context, header, ciphertext, tag, full envelope hex and SHA-256);
- deterministic key-schedule vector and metadata MAC for a public test-only
  root key and factors.

These keys/nonces are public test vectors and must never be used in
production. Tests cross-check the vector against `cryptography` and the
independent `encrypt/chacha20poly1305.py` implementation.

## 9. Error handling and observability

- Build-time sealing fails closed (raises) if `cryptography` is missing or
  envelope construction fails. The pipeline reports `native blob packing
  failed for <platform>: ...` and refuses to ship.
- Runtime authentication/parse failure in a v2 artifact propagates to the
  strict native-only failure path: `_load_native()` returns `None`, no
  fallback payload exists, and the entrypoint writes a bounded diagnostic and
  exits 78. No plaintext is executed.
- Failure messages do not include key material, nonces from other artifacts,
  or secret factor values.
