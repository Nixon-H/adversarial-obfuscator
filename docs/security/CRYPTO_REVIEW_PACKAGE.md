# LEGACY / HISTORICAL CONSTRUCTION — Cryptographic review package: section pack v3 (pinned to `8b4cb915`)

> **LEGACY / HISTORICAL CONSTRUCTION — NOT THE CURRENT CAMPAIGN G2 PROFILE.**
> This file is retained as historical commissioning material for the
> section-pack construction at commit `8b4cb915`. It is **not** a description
> of the active Campaign G2 `absolute-native-only` payload envelope. The active
> G2 envelope is the custom unauthenticated **NXS1** stream in
> `obfuscator/core/utils.py`; see the active checklist at
> [`docs/CRYPTO_REVIEW.md` §2.11](../CRYPTO_REVIEW.md#nxs1-review). The
> artifact-core ChaCha20-Poly1305 construction has its own checklist at
> [`docs/CRYPTO_REVIEW.md` §2.10](../CRYPTO_REVIEW.md#artifact-aead-review) and
> is also inactive in the evaluated G2 native-only profile. Neither NXS1 nor
> the artifact-core ChaCha20-Poly1305 implementation has received independent
> cryptographic review; the material below is first-party historical
> documentation, not independent review.
>
> **Built-in v2 profile for new native builds (2026-12-21).** Native builds
> use `nx-crypto-v2` by default (no new CLI flag): HKDF-SHA256 +
> ChaCha20-Poly1305 NXAE2 envelopes, random nonces, context AAD, native-only
> no-fallback (native package retains existing fallback layer), documented in
> [`docs/CRYPTO_ARCHITECTURE_V2.md`](../CRYPTO_ARCHITECTURE_V2.md) and
> companion V2 docs. It has **not** received independent cryptographic review
> and is not part of historical G2 NXS1 measurements.

**Purpose.** This is the evidence bundle for the register's P1 row *independent
cryptographic review of the production section encryption*. It is written to
be handed to a reviewer who has not seen this codebase, and it is written to
help them find problems rather than to persuade them there are none.

**Status of the review itself: NOT PERFORMED** (independent human review;
AI-assisted source review is recorded separately and is not a substitute).
This document is the commissioning package. No independent cryptographer has examined this
construction. Everything below is the maintainers' own description plus
measured test output, and the register treats it as such.

Target commit: `8b4cb91503e46637295e0046d833b80f3cd42173`
Source file: `obfuscator/section_split.py`
Related: `obfuscator/pack_state.py`, `obfuscator/core/pipeline.py` (loader emission)

> **This package is pinned to a historical commit.** It describes the tree as
> of `8b4cb915`, **not** current master. In particular the AES-GCM envelope
> helpers it references (`seal_aead` / `open_aead` / `derive_aead_key` in
> `obfuscator/core/pipeline.py`) were **deleted on 2026-11-29** after an audit
> showed zero production consumers, and the artifact core is now sealed with
> the stdlib-runtime ChaCha20-Poly1305 construction in
> `obfuscator/core/artifact_aead.py` (fail-closed, no XOR fallback). Read every
> `file:line` pin below as a pin into that commit, not into the live tree.

---

## 0. Addendum: current artifact-core AEAD (`obfuscator/core/artifact_aead.py`) — NOT REVIEWED

The sections below remain the commissioning package for the historical
section-pack construction. The current production artifact core is a different
scheme and also has **not** received independent review. It is a custom
stdlib-only pure-Python RFC 8439 ChaCha20-Poly1305 implementation in
`obfuscator/core/artifact_aead.py`, with the build side using the
`cryptography` package (`ChaCha20Poly1305`) and failing closed if unavailable.
Serialized form: 12-byte nonce beside the loader key, `ciphertext || 16-byte
tag`, AAD `b"nixon-artifact-core-v1"`, plaintext = LZMA-compressed payload.
The pure source is embedded verbatim in the emitted loader and verifies the
full Poly1305 tag with `hmac.compare_digest` before decrypting.

An independent reviewer should check, and record a verdict on:

- **ChaCha20 block generation:** constants, little-endian state layout,
  counter word (0 for Poly1305 key, 1.. for data), 10 double rounds, final
  addition, rotation amounts, and the plaintext counter-overflow guard.
- **Poly1305:** prime \(2^{130}-5\), clamping mask `0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF`,
  little-endian limb parsing, per-block `0x01` byte (including a full final
  block), zero padding and length block over AAD/ciphertext, full 16-byte tag,
  constant-time comparison, no truncation.
- **Tag/AAD/padding and release ordering:** exact AAD binding, envelope
  parse bounds (empty, truncated, oversized), tag-before-decrypt ordering, and
  no plaintext released on failure; no fallback/downgrade path.
- **Nonce uniqueness and deterministic seeds:** the core key derives from
  `_build_bytes("pipeline.pack.core-key", 32)`. Unseeded builds use fresh
  `secrets`; configured `NX_BUILD_SEED` builds are deterministic. The
  artifact-core nonce is no longer an independent seeded draw: it is
  `HMAC-SHA256(encryption_key, "nixon-artifact-core-nonce-v1|" ||
  compressed_plaintext)[:12]`, so same-input rebuilds stay reproducible while
  distinct plaintexts under one seeded key get distinct nonces (AI review
  finding F-9). Review the documented seed-as-key policy and the 128-bit
  benchmark-seed floor; section-layer nonces similarly bind key and payload
  digest.
- **Key wiping/memory and side channels:** every key, nonce, Poly1305 one-time
  key and keystream copy in CPython (immutable `bytes`, transient lists/tuples);
  compare with loader `_nx_wipe` and measured memory-residue tests. The
  pure-Python Poly1305 arithmetic uses Python big integers and is not claimed
  constant-time; `compare_digest` covers only final tag comparison. Record
  timing/cache side-channel limitations and whether a vetted native
  implementation is required.
- **Build/runtime parity:** emitted source identical to tested source; same
  nonce/AAD/envelope layout as `cryptography`; cross-backend and RFC 8439
  known-answer tests, boundary/tamper tests, and fail-closed build tests.
  Relevant suites: `tests/test_crypto_chacha20poly1305.py`,
  `tests/test_aead_migration.py`, `tests/test_aead_stub_cross_compile.py`,
  `tests/test_section_split.py`, `tests/test_pack_state.py`,
  `tests/test_string_kek_load_gate.py`, and
  `tests/test_linefix_chacha_failclosed.py`.

**Status: NOT PERFORMED.** The maintainers' tests and this checklist are not
an independent cryptographic review.

---

## 0b. Addendum: active G2 native-only NXS1 envelope — NOT REVIEWED

The Campaign G2 `absolute-native-only` artifact does **not** use the
artifact-core ChaCha20-Poly1305 AEAD above. It uses the custom NXS1 stream
envelope in `obfuscator/core/utils.py` (`stream_xor_envelope`/
`stream_xor_open`): `magic(4) || nonce(16) || ciphertext`, where the nonce is
`SHA256(b"nx-stream-nonce:" || key || context || SHA256(plaintext))[:16]` and
the keystream is `SHA256(key || nonce || counter_be64(i))`. `stream_xor_open`
checks only the magic and length, reconstructs the stream, and XORs; it has
**no authentication tag or MAC**. Ciphertext is malleable: modified ciphertext
yields correspondingly modified plaintext without an authentication failure.
Context derives the encryption nonce but is not verified on decryption:
`stream_xor_open` takes no expected context and does not recompute the nonce
from plaintext, so an envelope can be transplanted between slots sharing the
same effective key. Same key + context + plaintext repeats the ciphertext
(deterministic equality leakage); different plaintexts under the same key get
distinct nonces, and distinct 32-byte effective keys change the nonce input
entirely (barring a hash collision), so the 12-build distinct-key audit found
no same-key NXS1 nonce reuse.

A reviewer should independently check: the NXS1 block/nonce construction and
domain separation; fixed 32-byte key enforcement and short-envelope refusal;
context-as-associated-data binding (or its documented absence); deterministic
equality vs distinct-key nonce derivation under configured seeds;
malleability, truncation/empty ciphertext, and explicit cross-context
ciphertext substitution; whether the outer
provenance/integrity/loader path provides any exact NXS1-ciphertext integrity
beyond a self-referential embedded-key signature, patchable host checks, and a
stage-2 commitment gate that an artifact-editing attacker can replace (stage-3
pin-bound key derivation is the confidentiality factor); the effective-key
derivation feeding NXS1; runtime key/nonce/plaintext wiping; and build/runtime
parity. Tests: `tests/test_stream_xor_nxs1.py`, `tests/test_memory_lifetime.py`,
`tests/test_operator_blob_key.py`, `tests/test_native_path_live.py`.
**Status: NOT PERFORMED.** The manuscript must scope the G2 claim to the
secret-dependent key boundary and must not describe NXS1 as AEAD-protected.

---

## 1. What the construction is for, and its threat model

The obfuscator ships a Python payload to a customer as a native-loader
artefact. The payload is split into N sections so that the whole plaintext is
never resident in one buffer, and each section is sealed so a partial dump
yields no complete code object.

**What this construction protects against:** a customer who holds the
artefact and wants the payload plaintext, and who can edit the pack freely.

**What it does NOT protect against, and no claim is made that it does:**

* an attacker who can execute code in the loader's process and read memory
  after the plaintext has been reassembled — the plaintext must exist in
  memory to execute, and this construction only narrows the window;
* an attacker who obtains the session key by other means (the key travels
  via the existing `BLOB_KEY` path, never inside the pack);
* side channels (timing, cache, power). Not modelled, not claimed.

A reviewer should treat "narrows the window" as the entire security claim.
Any finding of the form "an attacker who already has X can do Y" is out of
scope unless X is something this construction was supposed to withhold.

## 2. The primitive set, and why it is not AES-GCM

The loader runs on customer machines that may have no `cryptography` wheel
and no compiler. The section path therefore cannot depend on AES-GCM even
though `obfuscator/core/pipeline.py` has an AEAD helper for other paths
(`seal_aead` / `open_aead`, used where the dependency is available — these helpers existed at the pinned commit and were deleted 2026-11-29; see the banner). What is
available unconditionally is `hashlib.sha256` and `hmac`.

So the construction is built from SHA-256 and HMAC-SHA256 only:

```
keystream(key, nonce, n) = SHA256(key ‖ nonce ‖ ctr8) ‖ SHA256(...) ‖ ... truncated to n
```

This is a hash-based stream cipher (SHA-256 in counter mode), not a
standardised one. **A reviewer should say plainly whether they consider this
acceptable for the stated threat model**, and what they would require
instead. Section 7 lists the specific questions.

## 3. The construction, precisely

### 3.1 Key derivation (build and load are the same code)

Master session key `K` (32 bytes) arrives out of band. Per section `i` with
16-byte random nonce `N_i`:

```
basis   = K ‖ u32be(i) ‖ N_i
K_enc_i = SHA256(b"nx-section-enc:" ‖ basis)
K_mac_i = SHA256(b"nx-section-mac:" ‖ basis)
```

Domain separation is by the ASCII personalisation prefix. Section index and
nonce are both inside the derivation, so each section's keys are distinct
even under a repeated nonce — which matters because nonces are random per
build (see 3.5).

### 3.2 Authenticated context (the AAD role)

```
ctx_i = u32be(v) ‖ u32be(i) ‖ u32be(total) ‖ N_i ‖ pack_id
```

`v` is the PACK's declared format version and `total` is the pack's declared
plaintext length. Version is bound so a pack cannot be downgraded to the v1
scheme by editing the `v` field.

**`pack_id` is new in v3** (finding MIMOSA-INTAKE-001, below). It is a 16-byte
per-pack identity derived as

```
pack_id = SHA256(b"nx-pack-id:" ‖ K ‖ pack_nonce)[:16]
```

where `pack_nonce` is 16 random bytes per build, carried in the pack header
(not secret). Binding it means a section copied from a *different* pack fails
its tag even when the key and the total are identical — which they were in the
v2 scheme, making v2 packs interchangeable section-by-section.

The context is therefore 28 bytes for a v2 pack (no `pack_id`) and 44 bytes
for a v3 pack. A v3 pack that omits `pack_nonce` is REFUSED rather than
silently treated as v2, because that fallback would restore the splice.

### 3.2.1 Finding MIMOSA-INTAKE-001 — resolved in v3

The v2 context bound `(v, i, total, N_i)` and nothing else. Two packs built
with the same session key and the same total length were therefore
interchangeable section-by-section: replace sections 0–1 of pack A with those
of pack B, recompute the (unkeyed) structural digest, and every substituted
section's MAC still verified. Measured output before the fix:

```
joined  : b'BBBBBBBBBBBBBBBBAAAAAAAAAAAAAAAA'
expected: b'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
```

The row is filed in `REVIEW_FINDINGS_FILED.md`; the regression test is
`tests/test_section_substitution_finding.py`. **A reviewer should treat the v3
fix as maintainer-designed and unreviewed** — it is the maintainers' answer to
a maintainers' finding, which is precisely the situation this review exists to
provide independence for.

### 3.3 Seal (build side)

```
tag_i  = HMAC-SHA256(K_mac_i, ctx_i ‖ plaintext_i)
body_i = tag_i ‖ plaintext_i                    # 32-byte tag, then data
ct_i   = body_i XOR keystream(K_enc_i, N_i, len(body_i))
```

### 3.4 Open (load side, `stream_join`)

```
tag‖part = ct_i XOR keystream(K_enc_i, N_i, len(ct_i))
assert HMAC-SHA256(K_mac_i, ctx_i ‖ part) == tag        # constant-time compare
plaintext_i = part
```

Then: section count matches, indices are `0..count-1`, and the concatenation
length equals `total`.

### 3.5 Nonce generation

16 random bytes from `os.urandom` per section per build, except when the
caller passes `nonce_seed` (used by the decoy pack, which must be
deterministic for reproducible-build checks — see
`tests/test_reproducible_build.py`). Random nonces are safe here only because
the key is fresh per build; a reviewer should confirm that reasoning holds
and state whether they want a counter instead.

### 3.6 Structural state digest (second, non-cryptographic check)

`state = SHA256(STATE_SCHEMA ‖ count4 ‖ total8 ‖ Σ(i4 ‖ salt))[:32]`, where
`salt = SHA256(K_enc_i ‖ N_i)[:16]`.

The DIGEST is unkeyed — anyone can recompute it — so it is not a security
boundary: it detects accidental inconsistency and forces an attacker to make an
edit self-consistent. It is checked BEFORE the MACs. Treat it as a debugging
aid, not as authentication.

**`salt` itself is NOT unkeyed** (corrected 2026-11-23, finding
MIMOSA-INTAKE-003). It is a truncated hash of the per-section encryption key,
so the pack publishes a 64-bit function of key material for every section. See
§5.6 — an earlier revision of this line said "unkeyed", which was wrong in the
direction that flatters the construction.

## 4. Properties this construction claims, and how each is tested

| claim | test |
|---|---|
| a section relabelled to another index fails | `test_section_split.py`, `test_reorder_pack.py` |
| sections reordered fail | `test_reorder_pack.py` |
| a section from another pack fails | `test_section_split.py` |
| declared `total` edit fails | `test_section_split.py` |
| `v` downgrade 2→1 fails | `test_section_split.py` |
| truncated section fails | `test_section_split.py` |
| any single-byte flip in a section fails | `test_byte_tamper_sweep.py` |
| corrupted `state` field fails closed | `test_pack_state.py` |
| negative/oversized `count`/`total`/`index` refuse, not crash | `test_parser_fuzz.py` |
| a valid pack still round-trips | `test_section_split.py`, `test_section_split_wiring.py` |

Measured on the target commit: 40 tests across those four suites, all passing.

Coverage-guided fuzzing of the pack parser (review register §5) ran
4,075,415 executions at `cov: 61 / ft: 185` with **zero** unintended
acceptances; see `docs/research/pydeobsbench-2026-11-18.md` §6j.3.

## 5. Known weaknesses, stated by the maintainers

A reviewer should start here rather than rediscovering them.

**5.1 It is MAC-then-encrypt, not an AEAD.** The tag is prepended to the
plaintext and the whole lot is XORed with the keystream. Verification happens
after decryption, before any plaintext is released. Measured by the
maintainers: in `stream_join` the `joined.extend(part)` at source line 80 is
strictly after the `compare_digest` at line 77, and all three emitted loader
templates have the same ordering — no plaintext is accumulated or sunk before
its section's tag verifies. That ordering is correct for a stream cipher.
What remains unproven is that a MAC-then-encrypt composition over a
hash-based keystream is sound at all: it has no reduction to a named security
notion. **This is the single most important thing to review.**

**5.2 The stream cipher is bespoke.** SHA-256 in counter mode with a
key‖nonce‖counter input is a reasonable-looking design, but "reasonable
looking" is not a security argument. No proof, no cryptanalysis, no
independent review. Parallel to 5.1.

**5.3 `key_hint` is an unkeyed oracle.** The pack carries
`key_hint = SHA256(K)[:16]`. It is checked before the MACs. It leaks 16 bytes
of a hash of the session key to anyone holding the pack. Since the session
key is already derived from licence/HWID material the holder may partly know,
a reviewer should assess whether this materially helps an offline attacker,
and whether it should be removed, truncated further, or an HMAC instead.

**5.4 No nonce-reuse protection is enforced at load.** If a build reused a
nonce under the same key, the loader would not notice. Key derivation
includes the index so cross-section reuse is harmless, but same-section reuse
across two packs under one key would XOR two keystreams. Random nonces plus a
fresh key per build make this improbable, not impossible.

**5.5 Section length is implicit.** The length of `ct_i` is the length of the
hex string. The tag covers `part` but not `len(part)` explicitly — length is
bound indirectly via `total` and the final join check. A reviewer should
decide whether that is sufficient or whether the length belongs in `ctx_i`.

**5.6 `salt` is KEYED, and three 64-bit truncations are published.**
(corrected 2026-11-23, finding MIMOSA-INTAKE-003 — the previous revision said
"salt is unkeyed and unverified", which contradicted §3.6's own formula two
hundred lines earlier.)

`salt = SHA256(K_enc_i ‖ N_i)[:16]` is a truncated hash of the per-section
ENCRYPTION KEY, and it differs per section. The pack therefore publishes:

```
key_hint = SHA256(K)[:16]                                64 bits per pack
salt_i   = SHA256(K_enc_i ‖ N_i)[:16]                    64 bits per section
pack_id  = SHA256("nx-pack-id:" ‖ K ‖ pack_nonce)[:16]  128 bits per pack
```

`pack_id` is **16 bytes (128 bits)**, not 16 hex characters: `_pack_id` returns
`digest()[:16]` from `PACK_ID_BYTES = 16`. `key_hint` and `salt` use
`hexdigest()[:16]`, which is 16 hex characters and therefore 64 bits. The `[:16]`
in the three lines above counts BYTES on the `pack_id` line and HEX CHARACTERS on
the other two, which is what produced a 64-bit claim for a 128-bit value
(finding AI-CRYPTO-005). Measured: `len(_pack_id(...)) == 16`, 32 hex chars,
128 bits.

Each is an offline oracle an attacker holding a pack can test guesses against.
Against a 256-bit key these are not a practical break (~2^64 per target), and
the outcome is probably fine — but **deciding that is the reviewer's job, not
ours.** An attacker can also recompute the state digest to match any salt edit,
because the digest is unkeyed; that part stands.

Question for the reviewer: are these truncations acceptable, and should any be
removed, narrowed, or rekeyed away from the encryption path?

**5.7 The v1 legacy path remains.** Packs with `v` absent or 1 use a single
key for both roles and a MAC over plaintext only, with no metadata binding.
It exists so old artefacts stay loadable. A reviewer should confirm that
binding `2` into `ctx_i` genuinely prevents downgrade (the claim tested in
§4) and say whether the legacy path should be removed outright.

## 6. Specific questions for the reviewer

1. Is MAC-then-encrypt over a SHA-256 counter-mode keystream acceptable for
   the stated threat model, or must this become a standardised AEAD?
2. If a standardised AEAD is required, is a small audited native dependency
   (e.g. a vendored, pinned implementation) operationally acceptable given
   that the loader must run without a compiler on customer machines? Or is
   AES-128-CTR + HMAC-SHA256 (encrypt-then-MAC, both stdlib-feasible) the
   right middle ground?
3. Does `ctx_i` bind everything it needs to? Specifically: should section
   length and/or a pack identifier be added?
4. Is `key_hint` (5.3) a material weakness, and what is the recommended fix?
5. Is the random-nonce-per-build argument (3.5) sound, or should a counter
   be mandatory?
6. Does the state digest's position (before the MACs) create any
   distinguishability or denial-of-service issue worth changing?
7. Is `hmac.compare_digest` used everywhere a tag is compared? **Measured by
   the maintainers: yes — four sites (in-process join at line 292 and the
   three emitted loader templates at 729, 830, 933), each verified by
   inspecting the surrounding block.** Please confirm on your own reading
   rather than trusting this line.
8. Any information leakage from error messages — the loader distinguishes
   "count mismatch", "state invalid", "integrity failure", "length mismatch".

## 7. What the maintainers are NOT claiming

* Not that this is cryptographic security. Passing the tamper matrix means
  specific attacks were rejected; it says nothing about attacks not tried.
* Not that the construction is novel or better than a standard AEAD. It
  exists because of a deployment constraint (no `cryptography` wheel on the
  loader host), not because it was preferred.
* Not that the surrounding code is in scope. This package covers
  `section_split.py` and `pack_state.py` only. Licence derivation, HWID
  binding and the native loader's memory protections are separate surfaces
  and would need their own review.

## 8. How to reproduce the measurements

Run everything from the checkout root, or set `PYTHONPATH` to it. Without one
of those the module is unimportable and the first command fails with
`ModuleNotFoundError` — verified 2026-11-23, and the reason the commands below
are written with `PYTHONPATH` explicit rather than assuming a cwd.

```
cd <checkout>
export PYTHONPATH="$PWD"

python3 -c 'import sys; from pytest import console_main; sys.exit(console_main())' \
    -q tests/test_section_split.py tests/test_pack_state.py \
       tests/test_reorder_pack.py tests/test_byte_tamper_sweep.py
```

Expected: **40 passed**. Verified 2026-11-23 on the target commit. (If it says
fewer, the tamper matrix has changed and the package's §4 table is stale —
stop and report that, because the claims below were measured against this
suite.)

`python3 -m pytest` is used elsewhere in this repository and is the more
familiar form, but it fails on this host with `No module named pytest.__main__`
because pytest is installed as a library rather than a runnable module. The
`console_main()` form above is what the project's own release gate uses, so it
is the one that is known to work here.

Fuzzing (needs atheris; 45 s per target is enough to see coverage grow):

```
python3 -m venv /tmp/fv && /tmp/fv/bin/pip install atheris
NX_FUZZ_TARGET=pack NX_FUZZ_SECONDS=45 \
    /tmp/fv/bin/python scripts/fuzz/nx_fuzz.py
```

Expected: `cov` climbs past 1 and the corpus grows beyond one entry. **`cov: 1`
across millions of executions means the harness is not instrumenting, not that
the parser is clean** — that exact misreading is recorded in
`docs/research/pydeobsbench-2026-11-18.md` §6j.3, and `tests/test_fuzz_harness.py`
exists to keep it from recurring.

A build that produces a v2 pack, for inspection. The keys are EPHEMERAL and
must be generated at run time — never literals, never committed:

```
export PYTHONPATH="$PWD"
export NIXON_ARTEFACT_SIGN_KEY=$(od -An -tx1 -N32 /dev/urandom | tr -d ' \n')
export NIXON_BUILD_MANIFEST_KEY="$NIXON_ARTEFACT_SIGN_KEY"
export NIXON_REQUIRE_PROVENANCE=1
# F-1 stages 2–3: the release pin is an independent secret (NOT derived from
# the signing key); only sha256(pin) ships as a commitment and stage 3 mixes
# a pin-derived mask into payload key derivation. Supply the same value at
# run time as NIXON_RELEASE_PIN (legacy alias NIXON_PROVENANCE_PUBKEY).
export NIXON_RELEASE_PIN=$(od -An -tx1 -N32 /dev/urandom | tr -d ' \n')

python3 -m obfuscator.core.pipeline build tests/fixtures/payload_probe.py \
    --skip-cloud --section-count 4 --package native
```

**The build writes beside the payload, not into the current directory.** There
is no `--output` flag. Copy the probe to a scratch directory first if you want
the checkout to stay clean; `git status --porcelain` returning empty afterwards
is the check.

The pack JSON is embedded in the emitted loader as a sealed literal; to
inspect it, call `obfuscator.section_split.split_sealed(payload, key=K)` in a
REPL and read the returned dict directly. Verified: it carries `sections`,
`count`, `total`, `v == 2`, `state`, `key_hint`, `per_section`, and each section
carries `i`, `salt`, `nonce` (16 bytes), `data`.

## 9. Why this package exists

The register's P1 row cannot be closed by the maintainers: an independent
review requires a reviewer. What can be closed is the *commissioning* — a
package complete enough that a cryptographer can start without interviewing
anyone, with the maintainers' own weaknesses named so the review is not spent
rediscovering them. When a reviewer returns findings, the rows they generate
belong in the same register as every other measured item in this project.
