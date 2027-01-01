# NXS1 Cryptographic Source Review

> **This is an AI-assisted independent-context source review, NOT a human
> independent cryptographic audit.** It was performed by an AI agent with no
> prior context about the project, reading the source tree cold. It must not be
> cited as, or substituted for, review by a human cryptographer. Every claim
> below cites file:line evidence that was actually read during the review;
> behavioral claims were additionally verified with small local Python
> experiments (no network, no benchmark execution).

## 1. Scope, commit, methodology

- **Tree reviewed:** `/home/nixon/absmax-tmp/remediate-wt`, branch `ai-publishability`
- **Commit:** `469f9fe7666d65a93f20ca554a44d7419499af9e` (2026-12-31, "audit: external-audit remediation …")
- **Scope:** the NXS1 stream-envelope construction, its key composition, and its
  loader-side consumption paths. Out of scope: the section-split HMAC construction
  (`obfuscator/section_split.py`, inactive in the measured G2 profile), the
  `nx-crypto-v2`/NXAE2 redesign (explicitly not part of the measured artifacts),
  the hwid lock, licensing/provenance logic except where it enters key derivation,
  and the rest of the 11k-line pipeline.
- **Primary evidence read:**
  - `obfuscator/core/utils.py:366-440` — `fast_xor_bytes`, `stream_xor_bytes`,
    `stream_xor_envelope`, `stream_xor_open`
  - `obfuscator/core/pipeline.py:3894-4084` — runtime key reconstruction and the
    loader-template `_xor_decrypt`; `:4085-4490` `_ct_unmarshal`/`_exec_fallback`;
    `:4490-4870` `_load_native`; `:4980-5260` hybrid-generator key/envelope packing;
    `:5990-6250` loader-template substitution; `:7150-7180`, `:8383-8410`,
    `:8500-8560`, `:8700-8780` packed-loader paths
  - `obfuscator/key_emit.py` (entire file) — mask/share derivation
  - `obfuscator/build_entropy.py` (entire file) — seeded build-entropy authority
  - `paper/main.tex` — all ~15 NXS1-relevant passages, including the displayed
    construction equation and limitation paragraphs
  - `docs/CRYPTO_MIGRATION_HISTORY.md` (entire file)
  - `tests/test_stream_xor_nxs1.py` (entire file)
- **Experiments:** `/home/nixon/absmax-tmp/nxs1-review/verify_nxs1.py` (13 checks,
  all output reproduced in §2–§6 below). The loader-side decrypt loop was
  re-implemented verbatim from `pipeline.py:4058-4079` and exercised against
  library-produced envelopes.

## 2. Q1 — Keystream construction: is it what the authors claim?

**Yes, exactly.** The paper's displayed equation (`paper/main.tex:575-579`) matches
the implementation byte-for-byte:

```
nonce = SHA256("nx-stream-nonce:" || K || c || SHA256(M))[0:16]   utils.py:417-419
env   = "NXS1" || nonce || (M XOR KS)                             utils.py:420
KS_i  = SHA256(K || nonce || be64(i)), i = 0,1,2,…                utils.py:398-402
```

Precise composition details confirmed in code:

- **Hash input ordering:** key (32 bytes) ‖ nonce (16 bytes) ‖ counter
  (`obfuscator/core/utils.py:399-400`). Total input length is fixed at 56 bytes —
  inside one SHA-256 compression block before padding.
- **Counter encoding:** 8-byte **big-endian** (`counter.to_bytes(8, "big")`,
  `utils.py:400`), starting at 0, one 32-byte keystream block per counter value.
  Build side and loader side agree exactly (`pipeline.py:4072` uses the identical
  encoding); verified experimentally (experiment #2: library-produced envelope
  decrypts correctly through a verbatim copy of the loader loop).
- **Truncation:** keystream generated in whole blocks until `len(out) >= len(data)`,
  then truncated to `len(data)` (`utils.py:398-403`); loader uses per-block
  `_take = min(32, remaining)` (`pipeline.py:4074`) — equivalent.
- **Key/nonce width validation:** exactly 32-byte key (`utils.py:377-381`,
  mirrored loader-side at `pipeline.py:4060-4061`) and exactly 16-byte nonce
  (`utils.py:394-395`); wrong widths raise `ValueError`. Pinned by
  `tests/test_stream_xor_nxs1.py::test_nxs1_rejects_non_32_byte_keys`.
- **Envelope layout:** `NXS1` magic (4) ‖ nonce (16) ‖ ciphertext; no length field,
  ciphertext length is implicit (`len(input) − 20`).

Note on primitive taxonomy: the keystream is a **key-prefix raw SHA-256 in counter
mode** — not HMAC, not a standardized KDF, not a standard CTR-mode cipher. Because
key, nonce, and counter occupy fixed positions of a fixed-length input, classical
length-extension does not yield any keystream block that the construction uses
(no legitimate block input is an extension of another), so the construction reduces
to "SHA-256 as a fixed-input-length random oracle." That is a heuristic PRF
assumption, consistent with the paper's own "heuristic PRF/random-oracle-style
construction, not a formal proof" framing (`main.tex:1895-1902`). **[Informational,
substantially disclosed]**

## 3. Q2 — Nonce derivation and reuse properties

**Derivation** (`utils.py:417-419`): `SHA256("nx-stream-nonce:" + key + context +
SHA256(plaintext))[:16]`. Properties confirmed experimentally:

- **Deterministic equality leakage:** same (key, context, plaintext) → byte-identical
  envelope (experiment #3). *Disclosed* (`main.tex:583-586`, `:1917-1920`).
- **Distinct plaintexts under one key/context** get unrelated nonces and hence
  independent keystreams — including plaintexts differing in a single trailing byte
  (experiment #4). Consequently there is **no multi-time-pad exposure across distinct
  plaintexts, no prefix-relationship leakage, and no cross-plaintext keystream reuse**
  short of a ~2^64 birthday collision in the truncated 128-bit nonce — negligible at
  any plausible build count. This is the one genuinely sound design feature of the
  digest-derived nonce, and it works as advertised. **[Positive finding]**
- **Distinct keys** change the nonce input entirely (experiment #4). *Disclosed.*
- **Framing ambiguity:** none. Although `context` is variable-length and unframed,
  it sits between a fixed-32-byte key prefix and a fixed-32-byte digest suffix, so
  the input parse is unambiguous (`utils.py:418-419`).
- **Seed reuse / cross-artifact key reuse:** the raw payload key is itself a
  seed-derived draw — `blob_key = _build_bytes("pipeline.hybrid.blob-key", 32)`
  (`pipeline.py:7157`), and `build_bytes` is deterministic SHA-512-counter-mode
  output under a configured seed (`build_entropy.py:230-242`). The same seed and
  pipeline shape therefore produce the **same raw key across builds**. Per the
  paper's own audit, the 12 same-seed campaign builds diverged only through fresh
  operator secret material (`main.tex:2380-2382`). Equality leakage then applies
  across artifacts whenever key+context+plaintext repeat. The paper discloses the
  seed-reuse risk class explicitly (`main.tex:688-690`, `:2370-2379`). One emergent
  amplification I did **not** find spelled out, with algebra stronger than it first
  looks: every mask is a function of its factor alone (never of the build), and under
  seed reuse the raw key is constant too, so for two same-factor sibling artifacts

  ```
  K_eff1 ⊕ K_eff2 = H(bid1) ⊕ H(bid2)          (everything secret cancels)
  K_eff2 = K_eff1 ⊕ H(bid1) ⊕ H(bid2)
  ```

  i.e. recovering **one** effective key — by the documented memory-residue channel
  (`main.tex:2735-2737`), or by a one-time legitimate-secrets holder reimplementing
  the derivation from their own artifact — yields the payload key of **every**
  sibling artifact in the same-seed, same-licence/shard/pin lineage using only the
  public embedded build-ids, with no knowledge of any secret factor and without
  running those artifacts at all. Concretely this subverts expiry/reissue economics:
  a customer whose licence lapses but who once extracted one effective key keeps the
  ability to statically decrypt later reissued lineage artifacts for as long as the
  operator reuses seed and factors. The XOR combiner itself is not at fault — the
  enablers are seed reuse (prohibited but practiced in the campaign: all 13 recorded
  builds shared one 8-digit seed, `main.tex:691-694`) and factor reuse across
  reissues; per-build fresh seeds or per-build factor rotation break the chain.
  **[Low–Medium contingent on seed+factor reuse; partially disclosed — each component
  is disclosed, the cancellation algebra and its cross-artifact consequence are not
  stated]**
- **A structural caveat on the binding's direction** — see Finding F1 in §7: the
  nonce binds the plaintext *at encryption time only*.

## 4. Q3 — Malleability / oracle surface and loader-side consumption

**No integrity verification exists anywhere on the NXS1 path.** `stream_xor_open`
checks only magic and minimum length (`utils.py:433-438`); the loader `_xor_decrypt`
recomputes the keystream and XORs, nothing more (`pipeline.py:4058-4079`).
Verified experimentally:

- **Bit-flip precision is exact:** flipping ciphertext bit *i* flips plaintext bit
  *i* and nothing else (experiment #5: one-bit flip at ciphertext offset 30 produced
  a single-bit plaintext change at the corresponding position with delta `0x01`).
- **Truncation is silent:** an envelope cut mid-ciphertext opens to a shortened
  plaintext with the intact prefix and no error (experiment #8). There is no length
  authentication.
- **Appended bytes** decrypt as extra plaintext.
- The blob is embedded as base64 in the artifact text, so an editor can decode,
  modify, and re-encode offline with full byte precision — no granularity constraint.

**Where the plaintext flows:**

1. **Native path (the measured G2 profile):** `_xor_decrypt` output is checked only
   for object-file magic *prefixes* (`\x7fELF`, `MZ`, Mach-O, ar — `pipeline.py:4585-4588`,
   match at `:4604-4611`), then written to a memfd/tempfile and handed to
   `dlopen`/`spec.loader.exec_module` (`pipeline.py:4643-4659`, `:4673`, `:4810`).
   Everything after the first 2–8 magic bytes is unexamined. Worst case under
   known-plaintext: **attacker-controlled native code execution inside the loader
   process** — more precisely, since this is an obfuscation threat model, targeted
   patching of the enforcement/payload image (e.g., `nx_apply_protections`, license
   logic) before it runs, *without any key recovery*.
2. **Fallback path (inactive in G2):** plaintext byte 0 selects among four
   decompressors (zlib/bz2/lzma/zstd) with a catch-all legacy raw-zlib branch
   (`pipeline.py:4312-4327`), then `_ct_unmarshal` (`pipeline.py:4363`) → NYSER1
   pure-Python rebuild or `PyMarshal_ReadObjectFromString` via ctypes
   (`pipeline.py:4109-4113`), then **`exec(code, globals())` (`pipeline.py:4448`)**.
   Worst case under known-plaintext: arbitrary Python bytecode execution.

**The NYSER1 internal digest is not an authentication boundary.** `_nyser_loads`
verifies `sha256(body)` against a digest embedded in the same plaintext
(`pipeline.py:4151-4158`). Because the digest travels inside the malleable
plaintext, a known-plaintext attacker who rewrites the body simply recomputes it —
the check is a corruption detector, not a MAC. (Note the fallback blob produced at
`pipeline.py:7575` is `marshal.dumps` output anyway, so this path usually lacks
even that checksum.) I found no claim in the paper that this digest authenticates
anything, so this is confirmatory rather than a gap. **[Informational]**

**What precise exploitation requires, honestly stated:** bit-flipping is exact but
*content-blind* — flipping bit *i* XORs plaintext bit *i* by 1 regardless of what
the attacker knows; controlled byte-writing requires knowing the plaintext bytes at
the target offsets (then `C' = C ⊕ P ⊕ P'` needs no key). Plaintext predictability
is the pivot: an attacker who cannot decrypt (no runtime secrets) may still predict
pipeline-invariant regions of the native module (enforcement runtime, module
boilerplate), though I did not verify how much of a real G2 blob is
attacker-predictable. The full-substitution attack (experiment #11) needs a fully
known plaintext. In the measured profile the only thing rejecting such edits is the
outer whole-artifact self-check/provenance gate — self-referential embedded
enforcement that the paper itself classifies as patchable by a host controller
(`main.tex:597-598`, `:1424`, `:3122-3127`). The paper **does** disclose "modifying
ciphertext produces correspondingly modified plaintext" and the outer-gate
dependence; what it does not spell out is the exploitation specificity — single-bit
precision, silent truncation acceptance, and the pipeline-invariance amplification.
**[Medium severity in absolute terms; substantially disclosed in class, partially
disclosed in consequence]**

**Format-confusion downgrade:** any input not starting with `NXS1` is silently
treated as **legacy repeating-key XOR** (`pipeline.py:4080-4084`). In that path 32
bytes of known plaintext recover the full key (experiment #9 demonstrates the key
emerging directly from a zero input) — the exact weakness NXS1 was built to fix
(per the comment at `pipeline.py:4051-4057` and `docs/CRYPTO_MIGRATION_HISTORY.md`
commit `a19e15dc`). No version binding prevents a crafted artifact from selecting
the weaker parser. In isolation this is hard to exploit (both formats require the
key for meaningful control, and the outer gate covers artifact text), and the
migration history frames legacy acceptance as a deliberate compatibility trade —
but the continued acceptance of the weaker format in current-production loaders is
nowhere flagged as a downgrade exposure in the paper's limitation inventory.
**[Low; partially disclosed]**

## 5. Q4 — Key/plaintext leakage and key composition

**Leakage inventory (confirmed experimentally):**
- Full-plaintext **equality** under same key+context — yes (#3). Disclosed.
- **Exact length**: ciphertext length = plaintext length + 20 bytes, no padding (#13).
  Not explicitly itemized in the paper's limitation lists, though trivially implied
  by the displayed equation. **[Informational; effectively disclosed]**
- Prefix relationships between distinct plaintexts — **no** (digest binds the whole
  plaintext). Positive.
- Cross-key or cross-context correlation — none.

**Key composition** (build: `pipeline.py:5082-5086` → `key_emit.py:173-280`;
runtime mirror: `pipeline.py:4011-4030` + `:3894-3990`):

```
K_eff = K_raw ⊕ SHA256(build_id)               [unprefixed input — disclosed]
              ⊕ SHA256("nx-customer:"+salt)     [if licence/customer bound]
              ⊕ SHA256("nx-operator-blob:"+lenframe(hex(seal))|lenframe(hex(table)))
                                                [if operator bound]
              ⊕ SHA256("nx-release-pin:"+pin)   [if pin bound, stage 3]
```

Analysis:

- **The XOR-composition is the correct combiner for the intended semantics** —
  all factors required, any one full-entropy independent factor suffices for
  confidentiality of `K_eff`. Because the key enters SHA-256 keystream inputs
  rather than a cipher key schedule, XOR-linear relatedness across builds produces
  no keystream-level relations — no related-key attack surface of the classical
  kind. **[Positive finding]**
- **Two of the mask inputs are public-computable, by design:** `build_id` and the
  customer salt are embedded in the artifact (`key_emit.py:339-340`), and the XOR
  shares reconstruct `K_raw` from artifact-embedded material for unbound builds
  (`key_emit.py:343-345`; the share-splitting stream itself is derived from the
  public build id, `key_emit.py:285` — but both shares ship anyway, so the split is
  purely an anti-grep measure). The paper already scopes the confidentiality
  boundary to exactly the runtime secrets and calls embedded shares/salts/ids
  "artifact-bound material, not hidden runtime secrets" (`main.tex:740-743`).
  **[Disclosed]**
- **Masks are build-independent** — see the lineage-transfer note in §3.
  **[Low; partially disclosed]**
- The runtime pin mask falls back to `NIXON_PROVENANCE_PUBKEY` — the signing
  **public** key — when `NIXON_RELEASE_PIN` is unset (`pipeline.py:3971-3973`).
  This is a legacy alias for pre-validation artifacts and is disclosed
  (`main.tex:3095-3097`); the current tree refuses signing-key reuse as pin at
  build time (`key_emit.py:83-97`). No new issue in current builds.
- Operator-shard masks are derived from the shards' **hex text** with length
  framing (`key_emit.py:231-239`) — unusual but self-consistent on both sides.

## 6. Q5 — Implementation correctness

- **Endianness:** consistent big-endian counter on both sides; round-trip verified (#1, #2).
- **Zero-length plaintext:** envelope is exactly 20 bytes, opens to `b""` cleanly (#10).
- **Exact-length parsing:** no length field exists, so no length confusion; minimum-length
  check present (`utils.py:437-438`, loader `pipeline.py:4062-4063`).
- **Short-input edge:** inputs of 4–19 bytes starting with the magic are rejected
  (`len(data) < 20` raise in production template).
- **Counter overflow:** irrelevant in practice (2^64 blocks × 32 B).
- **`fast_xor_bytes`** (`utils.py:366-369`): repeating-key XOR, still used as an
  internal intermediate for the fallback blob before envelope rewrapping
  (`pipeline.py:7598` → rewrapped at `:5119-5125`); the repeating-key form does not
  ship in the hybrid path. Empty-key input would raise `ZeroDivisionError`
  (internal callers pass fixed 32-byte keys). [Informational]
- **Validation discrepancy — one real inconsistency:** the copy of `_xor_decrypt`
  injected when re-obfuscating an existing hybrid loader (`pipeline.py:8383-8408`)
  **omits both** the `len(key) != 32` check and the `len(data) < 20` truncation
  check present in the production template (`pipeline.py:4060-4063`). Impact is
  bounded because `bytearray(negative)` raises `ValueError` anyway, so malformed
  input still fails — but a non-32-byte key would silently derive a non-standard
  keystream on that path, and the two copies of a security-sensitive parser have
  drifted. **[Low; undisclosed]**
- **Compression format type confusion** on the fallback consumption path
  (`pipeline.py:4312-4327`): plaintext byte 0 selects the decompressor, any other
  value falls through to raw zlib over the whole buffer; no decompressed-size
  limits. Under malleability this is attacker-influenced input reaching four
  different format parsers. Inactive in the measured native-only profile.
  **[Low; undisclosed as such, though downstream of disclosed malleability]**

## 7. The most important finding (F1)

**F1 — The digest-derived nonce binding is never verified at open, so the
construction's one integrity-adjacent design feature is inoperative.
[Medium; undisclosed as a consequence — the fact is disclosed, the security
implication is not drawn]**

Evidence:

- Encryption binds `nonce = f(key, context, SHA256(plaintext))` (`utils.py:417-419`).
- Open **never re-derives or compares** anything: `stream_xor_open` reads the nonce
  field verbatim and decrypts (`utils.py:431-440`); the loader likewise
  (`pipeline.py:4064-4079`). The project's own test docstring states it:
  "`stream_xor_open` … does not recompute the nonce from the decrypted plaintext"
  (`tests/test_stream_xor_nxs1.py`, `test_nxs1_context_changes_nonce_but_is_not_verified_on_open`),
  and the paper says decryption "checks neither a tag nor an expected context"
  (`main.tex:580-583`).
- Experiment #11/#12: with a known plaintext, I recovered the keystream of one
  envelope, substituted an entirely attacker-chosen plaintext of the same length
  under the **original** nonce, and the loader loop emitted the substituted
  plaintext with no error — the nonce field still being the one bound to the
  *original* plaintext's digest.

Why this matters beyond generic no-MAC malleability: the ingredients for a much
stronger check already exist and cost nothing. The loader has the key and knows
the fixed per-slot context, so it *could* recompute
`SHA256("nx-stream-nonce:"+K+ctx+SHA256(P'))[:16]` after decryption and compare it
to the envelope's nonce field. Had it done so, then **without the key** a
substituted or truncated plaintext could not satisfy the binding (the attacker
cannot evaluate the keyed nonce function for a new plaintext), raising the bar for
ciphertext substitution from *known-plaintext keystream reuse* — demonstrated
trivially in experiment #11 — to full key recovery. It would also catch silent
truncation, which today succeeds. This is not a MAC in any formal sense and would
not help against an attacker who recovers the key (e.g. via the documented memory
residue, or a legitimate-secrets holder), but it strictly dominates the implemented
behavior at zero cost, and its absence means the digest-derived nonce — the one
design element that looks like it should constrain ciphertext substitution —
provides **no** integrity whatsoever, only cross-plaintext keystream separation at
encryption time. The paper's disclosure ("no tag/MAC; malleable; context not bound
on open") covers the facts but does not convey that the construction operates below
its own design's attainable strength. The NXAE2 redesign (out of scope here)
obsoletes the point going forward, but NXS1 is the construction whose resistance
the paper measures.

## 8. Disclosure-completeness gap analysis

The authors' disclosed set (all verified present in `paper/main.tex`): no AEAD /
not ChaCha20-Poly1305 (`:564-572`); no MAC, modified ciphertext → modified
plaintext (`:565-567`, `:2696-2698`); deterministic equality leakage (`:583-585`,
`:1917-1920`); digest-derived nonce (`:576`, `:2710-2714`); context not bound on
open / transplant between shared-key slots (`:580-583`); unprefixed legacy build-id
input (`:2688`, `:3111-3112`); cyclic-mask-exact-at-32-bytes limitation
(`:1912-1914`, `:2691`); not a formal proof / not a standardized KDF / prefer HKDF
(`:1895-1902`, `:3113-3115`); independent review not performed (`:589-590`,
`:2694`); reliance on the patchable outer integrity gate (`:1424`, `:3261`);
seed-reuse risk class (`:688-715`, `:2370-2379`); memory-residue key recovery
(`:2735-2737`). **The disclosure is unusually thorough and accurate — nothing I
found contradicts any of it.**

What I found that is **not** in the disclosed set:

| # | Finding | Severity | Disclosure status |
|---|---------|----------|-------------------|
| F1 | Nonce–plaintext binding never verified at open; substitution/truncation resistance below the design's own attainable level (§7) | Medium | Fact disclosed; consequence undisclosed |
| F2 | Malleability is *precise* (single-bit control, silent truncation) and reaches `dlopen`/`exec` after only a magic-prefix check; exploitation scales with pipeline-invariant plaintext predictability | Medium | Class disclosed; consequence specificity undisclosed |
| F3 | Production loader still accepts the legacy repeating-key XOR format with no version binding; 32 bytes of known plaintext suffice for full key recovery on that path | Low | Compatibility fact disclosed; downgrade exposure not itemized |
| F4 | Re-obfuscation-injected `_xor_decrypt` copy (`pipeline.py:8383-8408`) lacks the key-length and truncation validation of the production template | Low | Undisclosed |
| F5 | Fallback decompression byte is attacker-influenced type confusion across four parsers with catch-all fallback, no size limits | Low | Undisclosed (inactive in G2) |
| F6 | Factor masks are build-independent constants; combined with seed reuse and one memory recovery, effective keys transfer across a same-factor artifact lineage | Low | Components disclosed; emergent composition undisclosed |
| F7 | Keystream PRF is key-prefix raw SHA-256 (not HMAC/HKDF); secure only under a fixed-input-length random-oracle-style assumption | Informational | Equation disclosed; same nonstandardness caveat authors applied to key derivation applies equally here |
| F8 | Exact plaintext-length leakage (+20 bytes) | Informational | Implied by equation; not itemized |
| F9 | Positive: cross-plaintext keystream separation, no prefix leakage, endianness/parity/edge-case correctness, sound XOR-combiner semantics | — | — |

No Critical or High findings: within the authors' own stated threat model — where
confidentiality rests solely on hidden runtime secrets, the artifact is otherwise
attacker-controlled, and enforcement gates are acknowledged as patchable — the
construction behaves exactly as documented, and the two Medium findings are
weakenings relative to what the same design could cheaply achieve rather than
breaks of a claimed property.

## 9. Review limitations

- Single-pass AI review of the construction and its consumption paths only; the
  11k-line pipeline, section-split HMAC construction, hwid lock, and the v2/NXAE2
  redesign were not reviewed.
- Plaintext predictability of real G2 native blobs (the pivot for F2 exploitation)
  was reasoned about but not measured.
- No side-channel analysis beyond noting that Python-level XOR is not a
  constant-time boundary that matters in this threat model; no differential/fault
  analysis; no formal verification.
- Experiments were run against library re-implementations of the loader loop copied
  verbatim, not against a shipped artifact binary.
