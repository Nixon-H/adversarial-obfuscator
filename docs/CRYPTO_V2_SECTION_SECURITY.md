# Section-Layer Security Boundary Analysis — `nx-crypto-v2`

**Status:** first-party implementation/source analysis and deterministic
negative tests; **independent review NOT performed**. Historical Campaign G2
artifacts and the separate v2 native payload evidence are unchanged.

## 1. Why a separate boundary analysis is needed

`--package native` retains the existing section/fallback layer alongside the
NXAE2 native-payload envelope. The NXAE2 envelope authenticates only its own
header/canonical context, ciphertext and tag. It does **not** authenticate the
section pack, the outer whole-artifact integrity gate, the manifest metadata
MAC, or the release-pin commitment. These are distinct mechanisms and must
not be described as one unified authenticated container.

The section layer is implemented in `obfuscator/section_split.py`; the
emitted loader snippets are generated from the same module and tested for
source/behaviour parity (`tests/test_section_split.py`,
`tests/test_section_split_wiring.py`, `tests/test_section_split_cli.py`,
`tests/test_section_substitution_finding.py`, and the v2 boundary tests in
`tests/test_crypto_v2_section_boundary.py`).

## 2. Section-pack format and cryptography (v3 current)

- A pack contains `sections` (each `{i, n, salt, nonce, data}`), `count`,
  `total`, `per_section`, `v` (current format version 3), `pack_nonce` for
  v3, and a structural `state` digest.
- Per-section encryption and MAC keys are role-separated SHA-256 derivations
  from the master/session key, section index and section nonce:
  `enc = SHA256("nx-section-enc:" || master || i4 || nonce)`,
  `mac = SHA256("nx-section-mac:" || master || i4 || nonce)`.
- The v3 MAC context binds format version, section index, declared total,
  section nonce, and a per-pack identity derived from
  `SHA256("nx-pack-id:" || key || pack_nonce)[:16]`. Reordering,
  relabelling, changing the declared total, or splicing a section from another
  pack fails the per-section tag.
- A v3 pack missing `pack_nonce` is refused rather than silently treated as a
  v2 pack. Pre-v3 packs (v2 and v1) are refused by default in both
  `stream_join` and all three emitted loaders; they remain loadable only as
  explicit legacy compatibility (`allow_legacy_v2=True`, overridden by
  `require_v2=True`), and by their documented format do not carry the v3
  pack-identity binding (so they remain spliceable if an operator opts in).
- Deterministic section nonces (decoy/reproducible packs) bind the key and
  payload digest: `nonce_base = SHA256("nx-section-nonce-base-v2:" ||
  nonce_seed || "|key=" || key || "|payload=" || SHA256(payload))`, with
  `pack_nonce = SHA256("nx-pack-nonce:" || nonce_base)[:16]` and section
  `nonce_i = SHA256("nx-nonce:" || nonce_base || i)[:16]`. Same
  key+seed+payload is reproducible; a changed payload or key cannot reuse
  section keystreams or the v3 pack identity (MIMOSA-INTAKE-002).
- The section payload uses the existing keyed stream/XOR construction with
  the role-separated encryption key and a MAC over the authenticated context
  plus plaintext; it is **not** ChaCha20-Poly1305 and not the NXAE2 envelope.
- The outer whole-artifact integrity gate is separate; it is not a substitute
  for section tags or NXAE2 AEAD.

## 3. Security-boundary matrix

| Component | Confidentiality | Integrity / authentication | Replay protection |
|---|---|---|---|
| NXAE2 native payload | Yes, conditional on runtime secret/key secrecy | ChaCha20-Poly1305 AEAD over full header/context AAD + ciphertext | Not inherent in envelope; separate rollback/replay gates |
| NXAE2 fallback (non-sectioned bytecode in `--package native`) | Yes, conditional on runtime secret/key secrecy | ChaCha20-Poly1305 AEAD with distinct fallback context/purpose key | Not inherent in envelope |
| Section layer (v3 packs) | Conditional on master/session key secrecy; custom keyed stream, not AEAD | Per-section keyed MAC with version/index/total/nonce/pack-id context; structural state digest; outer integrity gate separate | Not inherent; v3 binds pack identity, v2 legacy remains spliceable by format |
| Manifest metadata MAC | No confidentiality | Keyed HMAC-SHA256 metadata integrity under separate HKDF purpose | Not inherent |
| Outer artifact integrity gate | No confidentiality | Detects covered artifact modifications (separate Merkle/self-check layer) | Not inherent |
| Release-pin commitment / key binding | No confidentiality; pin is a key factor when configured | Commitment equality check before privileged work; pin enters HKDF extract chain in v2 | Depends on release policy/distribution; not a replay ledger |

## 4. Negative tests and observed behavior

`tests/test_crypto_v2_section_boundary.py` pins:

1. **Omission:** dropping a section fails closed.
2. **Duplication:** appending a duplicate section or overwriting one section
   with another duplicate fails closed.
3. **Reordering/relabelling:** swapping section indices fails the bound tag.
4. **Substitution:** replacing a section with one from another pack under the
   same key fails the pack-id/context tag.
5. **Cross-build transplantation:** splicing a section from a pack built
   under a different key fails closed.
6. **No silent v2 downgrade:** a v3 pack missing `pack_nonce` is refused, and
   a v3 pack relabelled as v2 is refused by default (only explicit legacy
   opt-in reaches the v2 integrity layer, where it fails the v3-built tags).
7. **Legacy default refusal:** genuine v1/v2 packs are refused by
   `stream_join` and by all emitted loaders unless legacy compatibility was
   explicitly requested at build time.

The same test file also includes sixteen integration-level tests that emit a
complete packaged v2 loader, mutate the section pack, and execute the actual
emitted loader (valid execution, omission, duplication, reordering, same-key
substitution, cross-build transplantation, missing-nonce/v2-downgrade,
production self-check control/mutation, and a re-stamped production-integrity-
valid suite that proves the outer integrity gate passes, the section-stream
path is entered via the loader's `NIXON_PATH_MARKER` runtime marker, and the
section layer itself rejects each mutation before payload execution). Negative
integration tests assert the specific expected failure class (exit 137 silent
kill ladder for structural pack failures; exit 6 with the artifact-core
authentication diagnostic for v2 downgrade). Existing
section tests also cover tampered ciphertext, tampered total, per-section key
separation, nonce uniqueness, emitted-loader parity and explicit legacy-v2
compatibility behavior.

## 5. Residual limits

- The emitted-loader integration fixture uses `generate_hybrid_loader_script`
  with a synthetic marshalled payload and the section-splitting path; it is
  **not** a full `--package native` production build through the complete
  Cython/native pipeline. It tests emitted-loader section integration, not
  full native-package build validation.
- These are first-party tests/source analysis, not independent cryptographic
  review. The section construction is a custom stdlib keyed stream + HMAC,
  not a standardized AEAD; the section layer should not inherit NXAE2's AEAD
  guarantee.
- No formal proof is given; replay/rollback is handled by separate policy
  mechanisms, not by the section pack itself.
- Full production provisioning (licence, operator shard, release pin) does
  not change the section-layer construction, but its runtime key material and
  memory lifecycle require the same secret-handling care as the native path.
- Raw operator captures and historical G2 sectioned artifacts were not
  re-run in this analysis; existing tests are deterministic unit/integration
  tests.
