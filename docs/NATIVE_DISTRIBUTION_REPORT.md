# Native Binary Distribution — Implementation & Verification Report

Date: 2026-12-02. Repository: `Nixon-H/adversarial-obfuscator` (the existing
repository — no new repository was created, per the objective). Branch:
`master`; all commits pushed. Reference branch `native-ci-matrix` retained
as the dedicated-branch experiment artifact.

## 1. Architecture assessment (Phase 1, condensed)

- Native compilation is LOCAL-only in the pre-change tree:
  `obfuscator/core/pipeline.py::build_local_cython` compiles the
  AST-transformed payload + `native/enforcement.c` into one CPython
  extension per build; `build_local_cython` returns `(bytes, name)`.
- A remote `GitHubBuildFarm` existed (`obfuscator/core/utils.py`) but uses
  disposable private repositories — incompatible with the objective's
  use-the-existing-repo rule. The new `obfuscator/cibuild/` layer supersedes
  it for payload carriers; the farm remains for its original purpose.
- Blob discovery: `find_native_blobs` scans `.native_blobs/` — os-keyed
  (windows/linux/darwin), no arch/ABI/libc dimension. That dimension is now
  supplied by the cibuild manifest+cache layer.
- Python fallback: the loader embeds a marshalled-bytecode fallback unless
  native-only; fallback semantics were NOT silently changed.
- Enforcement is loader-resident in every carrier (verified in the prior
  programme); the remote-build infrastructure therefore introduces no new
  enforcement-trust requirements into the carrier itself.

## 2. What was built

| component | location | purpose |
|---|---|---|
| manifest schema + compat rules | `obfuscator/cibuild/manifest.py` | tested-compatibility contract per binary |
| auth discovery | `obfuscator/cibuild/auth.py` | gh/glab CLI sessions, env tokens, redaction |
| provider abstraction | `obfuscator/cibuild/providers.py` | GitHub Actions + GitLab CI behind one interface |
| orchestration | `obfuscator/cibuild/orchestrate.py` | deploy/trigger/monitor/retrieve/verify glue |
| provenance cache | `obfuscator/cibuild/cache.py` | content-addressed, payload-digest-bound |
| selection engine | `obfuscator/cibuild/selection.py` | native-first/native-only + 7-error taxonomy |
| pipeline bridge | `obfuscator/cibuild/integrate.py` | cache → blob dict, explicit-beats-cache |
| CLI | `obfuscator/cibuild/cli.py` | `obfuscator ci <providers|auth|configure|repositories|trigger|status|download|verify|cache>` |
| runner build script | `scripts/ci/native_payload_build.py` | compile+verify+manifest inside CI, using the project's own build_local_cython |
| GitHub workflow | `.github/workflows/native-payload-matrix.yml` + template | dispatch-only, SHA-pinned, 5-target matrix |
| GitLab template | `obfuscator/cibuild/templates/gitlab-ci-native.yml` | functional parity, manual-trigger |
| docs | `docs/NATIVE_DISTRIBUTION.md`, `docs/NATIVE_SUPPLY_CHAIN.md` | operator guide + threat register |

## 3. Live verification evidence (GitHub, real service)

Authentication: existing `gh` CLI session as `Nixon-H` — no new credentials
created. Workflow identifiers:

- registration fix run (failed matrix, diagnostic value): `46891056081`
- first full matrix: `46894636028` — linux-x86_64 ✓ linux-arm64 ✓ windows-x86_64 ✓ darwin-arm64 ✓ (after fixes), darwin-x86_64 never provisioned on macos-13
- final matrix: `46896239586` — 4/5 success (darwin-x86_64 infrastructure-blocked on macos-13)
- intel-mac label correction run: `46898217737` — **5/5 SUCCESS, all artifacts retrieved and verified**

Measured end-to-end chain, all performed against the real service:

1. dispatch through `orchestrate.trigger_native_build` ✓
2. per-job monitoring through the provider interface ✓
3. artifact retrieval `orchestrate.retrieve_artifacts` — 4/4 completed-target artifacts downloaded ✓
4. manifest verification + sha256 re-verification per binary ✓
5. provenance cache storage (payload-digest-bound) ✓
6. host selection: linux-x86_64 binary selected on this glibc-2.41 host only AFTER the ubuntu-22.04 rebuild — the earlier ubuntu-latest build was correctly REJECTED (`glibc floor: binary needs [2,43], host has (2,41)`) ✓
7. host import test: cached linux-x86_64 `.so` imports and executes on this host — `HOST-IMPORT-OK` ✓
8. negative taxonomy: native-only correctly fails closed for unavailable targets; native-first refuses fallback unless explicitly permitted ✓

## 4. Per-target verification status

| target | status | evidence |
|---|---|---|
| linux-x86_64 | **Fully verified** — built, runner-imported, retrieved, cache-selected, host-imported, host-executed, runner exec-test PASS, local protected-app E2E 9/9 | run 46896239586, artifact sha256 d4edaa9e3625…, HOST-IMPORT-OK, e2e-report.json |
| linux-arm64 | **Build verified** — compiled + import-verified on the arm64 runner; cannot execute on this x86_64 host (honest limit) | artifact 1d321dba815f…, tag import-verified |
| windows-x86_64 | **Runner-exec verified** — protected artifact built and executed on windows-latest runner; Unicode/cp1252 startup defect found and fixed; distribution flow (cache-populated build, no compiler needed) verified in run 46916309954 | artifact d10d57ff1b95…, exec-test legs |
| darwin-arm64 | **Runner-exec verified** — protected artifact built, executed, tamper-rejected on macos-latest (Apple Silicon) runner | exec-test PASS, runs 46910287700+ |
| darwin-x86_64 | **Runner-exec verified** — protected artifact executed on macos-15-intel runner | exec-test PASS, run 46911976097 |
| windows-arm64 | **Not attempted** — no native runner exists; cross-compilation rejected by design | — |
| musl-linux | **Not attempted** — no native musl runner; documented gap | — |

## 5. Defects found and fixed by the verification process itself

1. enforcement.c POSIX signal block unguarded → windows compile failure (fixed, `#ifndef _WIN32`)
2. `-fcf-protection` passed unconditionally → arm64 clang hard error (fixed, x86-only)
3. ELF `-z` linker flags passed on macOS (fixed, platform-conditional)
4. PE/Mach-O undefined Python symbols → link failure on windows/darwin (fixed: pythonXY import lib / `-undefined dynamic_lookup`)
5. ubuntu-latest glibc-2.43 floor incompatible with glibc-2.41 hosts (fixed: ubuntu-22.04 per manylinux principle)
6. cache stored binaries as `payload.bin` — not importable, CPython requires the extension suffix (fixed: suffix-correct storage)
7. dispatch-polling resolved to stale runs (fixed: dispatch-time freshness cutoff)
8. macos-13 label effectively deprecated (fixed: macos-15-intel)
9. Unicode banner prints through cp1250/cp1252 on Windows → `UnicodeEncodeError` killed every pipeline invocation before any work (fixed: stdout/stderr reconfigured to UTF-8 at startup; verified pre-flight rc=0 on windows runner)
10. exec-test legs originally compiled natively on the runner — impossible on Windows runners with no C compiler, and architecturally wrong: the distribution system exists precisely so targets need no compiler (fixed: legs consume the attested artifacts through populate_cache → verified cache, with in-workflow sigstore attestation verification, consolidated INTO the build legs after the needs:build coupling let one contended macOS runner cancel every platform's execution verification in run 46916309954)
11. cp1252 decode-side sibling: `subprocess text=True` locale-default decoding crashed reader threads on any UTF-8 child output — 22 product-side sites plus the harness (fixed: explicit encoding="utf-8", errors="replace" — never-crash, behavior-identical on UTF-8-locale platforms)
12. **the decisive one**: loader blob detection used fixed 4/8-byte slice equality against magic constants — PE's `MZ` is TWO bytes, so exact tuple membership could never hold and every Windows blob was rejected at detection before import ever ran (exit 78, proven by pure logic after loader diagnostics showed the import loop was never reached; fixed: prefix matching). Compile-verification and import-verification never exercised this — only end-to-end protected-artifact execution on a real Windows runner could expose it, which is exactly what the cross-platform assurance phase exists for

## 6. Honest limitations and unverified items

- **darwin-x86_64**: build + runner-import verified in run 46898217737;
  local runtime execution impossible on this Linux host — runtime behavior
  on a physical Intel Mac remains untested, as with all non-Linux targets.
- **GitLab**: implementation complete with 4 mocked-API tests; NO live
  verification — no GitLab account/runner access in this environment.
  Not claimed as verified.
- **Protected-application integration end-to-end**: VERIFIED 2026-12-02 —
  `scripts/ci/e2e_protected_app.py` passes 9/9 stages (exit 0): native-only
  build with carrier retrieved from the verified CI cache (origin=ci-cache),
  no Python fallback embedded, correct execution in-place and in a clean
  environment (env -i, no repo), tamper rejection, fail-closed unavailable
  targets. Two integration defects the harness exposed and fixed: the
  .native_blobs early-return bypass and the native-only direct-compile path
  bypassing blob resolution entirely.
- **Cryptographic provenance signing**: VERIFIED live both directions —
  sigstore attestations minted per binary in run 46907229000, all 5 signed
  artifacts accepted under require_attestation=True, pre-signing unsigned
  binaries correctly rejected. Trust root = workflow OIDC identity,
  independent of artifact+manifest+checksum.
- **Cross-arch selection** assumes host arch for targets in v1 (documented).
- The trailing objective instruction (\"download those two … wrap them as
  one .py\") is interpreted as the multi-blob single-file artifact: the
  existing loader already embeds multiple platform carriers base64 into one
  .py, and the integrate bridge feeds it — no separate artifact format was
  invented.

## 7. Test evidence

- cibuild unit/integration suites: manifest 11, cache/selection 7,
  integrate 4, gitlab-mocked 4 — all pass
- native regression battery after pipeline changes:
  verified local run: **141 passed, 1 skipped, 0 failed** (native compile/enforcement/cython/
  manifest-blob/ascii-ids/harden + all cibuild + dead-key audit)
- reproduction commands:
  `TMPDIR=/home/nixon/absmax-tmp /home/nixon/.local/bin/pytest -q tests/test_cibuild_*.py tests/test_native_*.py -p no:cacheprovider`

## 8. Commit sequence (all on master, pushed)

`0f77a523` providers+auth → `0fbfd6ff` runner script + template →
`2fa42dec` cache/selection tests → `67e73d56` cache+selection+orchestrator →
`f604513f` workflow registration → `8ac46edd` CLI → `c2e5f076`
cross-platform compile fixes + GitLab template → `c13fe02b` integrate
bridge → `90848214` glibc floor fix → `78c0ade6` operator docs →
`e9b542e7` supply chain → `56649d36` cache suffix fix → final:
macos-15-intel label.
