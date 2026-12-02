# Native binary distribution — Phase 1 architecture assessment (2026-12-02)

Code-first audit of what exists, before any implementation. Sources: pipeline.py,
core/utils.py, .github/workflows/, docs/NATIVE_PARITY.md.

## 1. Where native binaries are currently built

Two paths, both LOCAL-or-disposable:
- `compile_payload_to_cython` — local Cython+gcc compile on the operator's machine at
  build time (requires local toolchain; platform-locked to the build host).
- `GitHubBuildFarm` (`obfuscator/core/utils.py` line ~1077) — EXISTING remote path:
  creates a disposable private repo `nixon-build-farm-native` in the user's account,
  uploads the payload source, generates a GitHub Actions workflow compiling the Cython
  payload on windows-latest/ubuntu-22.04/macos-latest, triggers, waits, downloads
  artifacts with opportunistic Ed25519 signature sidecars (ADR-0005), deletes the repo
  by default. CLI: `build-farm` subcommand (argparse in pipeline.py ~8515).

## 2. Compiled locally or retrieved remotely?

Both exist. Retrieval is per-build, ephemeral, and payload-specific: the farm compiles
THE CUSTOMER PAYLOAD, not a reusable toolchain binary — correct, because the native
carrier is the payload itself; there is no payload-independent binary to prefetch.

## 3. Existing platform selection mechanism

`find_native_blobs` (pipeline.py): scans `.native_blobs/` beside the payload source and
classifies **by filename extension only** — `.pyd`→windows, `.so`→linux, `.dylib`→darwin,
`*.android.so`→android. One binary per OS; duplicates silently overwrite. NO architecture
dimension, NO python-version/ABI dimension, NO compatibility verification of any kind.
The loader embeds `NATIVE_BLOBS = {'windows':…,'linux':…,'darwin':…,'android':…}` and
selects the host OS entry at runtime.

## 4. How compatibility is determined today

It is not. Filename only. The loader's python-version gate is the sole ABI-adjacent
control, and it is a version PIN (artifact dies on mismatch), not a selection mechanism.

## 5. Where the Python fallback is activated

`generate_hybrid_loader_script`: marshalled bytecode embedded as FALLBACK_BLOB unless
`--native-only` (then the literal sentinel "DISABLED"). Loader tries native first when a
platform blob exists; `_exec_fallback` runs on native absence/failure. In native-only
mode `_exec_fallback` exits(1) — fail-closed, regression-tested
(tests/test_native_only_no_fallback.py).

## 6. Does native-only reject missing/incompatible binaries?

At RUNTIME yes (no plaintext materializes; artifact refuses). At BUILD time no:
`--native-only` with no blob for some platform just means the artifact can't run there —
the build succeeds silently. There is no build-time acquisition policy.

## 7. Silent native→Python downgrade paths

In default mode the runtime downgrade is deliberate portability behavior, loud only in
build logs. Documented in NATIVE_PARITY.md §4; not a defect, but policy control over it
is exactly what the native-first/native-only distinction formalizes.

## 8. How native artifacts are incorporated

Base64-embedded into the single-file Python artifact (compressed/encrypted through the
layer pipeline), selected by the loader at runtime, `dlopen`ed after hwid-unwrap and
`enforcement.c` verification.

## 9. Existing CI infrastructure

23 workflows; `portable-build-matrix.yml` already builds+runs per OS×Python(3.10–3.14)
as CI TESTS. Supply-chain discipline present: actions pinned by SHA, --require-hashes
installs, least-privilege tokens. NO workflow publishes native payload-extension
binaries as retrievable distribution artifacts — the farm generates its own workflow
ephemerally in the disposable repo instead.

## 10. Gaps the programme must close

G1. No provider abstraction — GitHub API hardcoded in the farm; no GitLab.
G2. No auth discovery — farm takes a raw token; no gh/glab CLI session reuse.
G3. Disposable-repo model auto-creates repos — conflicts with the explicit-selection
    requirement; must become opt-in explicit choice with the user's own repo.
G4. No compatibility manifest — nothing records arch/ABI/python/compiler per binary.
G5. No arch/ABI embedding dimension — one blob per OS, runtime can pick wrong ABI.
G6. No local cache with provenance — artifacts re-downloaded or lost per build.
G7. No artifact verification beyond opportunistic signatures — no checksum/commit/
    ABI/manifest validation at integration time.
G8. No native-first/native-only ACQUISITION policy at build time.
G9. build-farm workflow matrix has no arch dimension (x86_64-only runners implicitly)
    and no manifest/checksum generation.

## 11. Design constraints honoured

- The farm's workflow-generation, wait/poll, download, and signature-sidecar mechanics
  are battle-tested (rate-limit handling, sha-update uploads, DoH/Tor options) — REUSE,
  not rewrite. The provider layer wraps these mechanics behind a common interface.
- The payload-sensitive confidentiality model (private repos, deletion, signatures) is
  load-bearing: the customer payload is the secret. Repository selection must default
  to private and never publish payload material.
- Python-loader architecture unchanged (per NATIVE_PARITY.md and the goal itself).
