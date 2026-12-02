# Native Binary Distribution Infrastructure


> Operator environment variables: [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md)
Status: implemented and remotely verified (2026-12-02). This document is
the operator-facing contract for cross-platform native payload binaries:
how they are built remotely, retrieved, verified, cached, and selected —
and exactly what is and is not guaranteed per target.

## Architecture (unchanged core, new distribution layer)

The artifact architecture is preserved: a Python loader carries a
Cython-compiled CPython extension as the native payload carrier, with all
enforcement loader-resident. This infrastructure changes only **where the
native carrier is compiled** — remotely, per-platform, on CI runners —
never what the runtime looks like. Eliminating the Python *payload
carrier* for supported platforms is now possible without local toolchains;
eliminating the CPython *runtime* was never in scope.

```
operator host                         CI provider (GitHub Actions / GitLab CI)
────────────                          ──────────────────────────────────────
obfuscator ci trigger  ──────────►    matrix job per target (native runner)
obfuscator ci status   ──────────►    compile via build_local_cython
                                      format/ABI/export verification
obfuscator ci download ◄──────────    import test ON THE RUNNER
   verify manifest + checksums        manifest.json + checksums.txt
   verify commit identity             artifact upload (7-day retention)
   store in provenance cache
        │
        ▼
selection engine ── native-first / native-only policies
        │
        ▼
build pipeline blob integration (explicit > cached; never silent fallback)
```

## The compatibility manifest

Every binary carries a manifest describing **tested**, not theoretical,
compatibility (`obfuscator/cibuild/manifest.py::make_manifest`):

| field | meaning |
|---|---|
| os / arch | target platform, normalized (`linux`/`windows`/`darwin`, `x86_64`/`arm64`) |
| abi_tag | CPython ABI (`cp313`…) — version-specific extensions, not stable-ABI |
| python_impl / python_version | implementation and exact version |
| libc | (`glibc`, [major, minor]) floor on Linux; the binary runs only on hosts >= floor |
| payload_sha256 | the binary is valid ONLY for the exact payload it embeds |
| sha256 / size | artifact integrity |
| source_commit / build_id / builder | provenance |
| cross_compiled | always false in v1 — every leg is a native-runner build |
| tags | `import-verified` only when the runner itself imported the module |

## Platform matrix — measured verification status

| target | runner | status (2026-12-02) | notes |
|---|---|---|---|
| linux-x86_64 | ubuntu-22.04 | **Verified** (built, imported on runner, retrieved, cache-selected) | ubuntu-22.04 NOT latest — see glibc note |
| linux-arm64 | ubuntu-24.04-arm | **Verified** (built + import-verified on runner) | no older arm64 runner exists; glibc floor 2.39 |
| windows-x86_64 | windows-latest | **Build+import verified** remotely; runtime untested locally | `.pyd`; POSIX signals compiled out |
| darwin-arm64 | macos-latest | see below | cf-protection excluded (x86-only) |
| darwin-x86_64 | macos-13 | see below | Intel requires macos-13 |
| windows-arm64 | — | **Not attempted** | no native runner; cross-compile rejected by design |
| musl-linux | — | **Not attempted** | no native musl runner; documented gap |

The glibc lesson, measured not theoretical: the first matrix run built
linux-x86_64 on ubuntu-latest, producing a binary with a **glibc 2.43
floor**. This host runs glibc 2.41 — the compatibility manifest correctly
rejected the binary (`glibc floor: binary needs [2, 43], host has (2, 41)`)
where filename matching would have shipped a broken artifact. The matrix
now builds on ubuntu-22.04 (glibc 2.35 floor), covering glibc >= 2.35.

## CLI

```
obfuscator ci providers      # auth discovery across github + gitlab
obfuscator ci auth           # validate credentials + permissions
obfuscator ci repositories   # list accessible repos with permission bits
obfuscator ci configure      # dry-run by default; --apply writes the workflow
obfuscator ci trigger        # dispatch the native build matrix
obfuscator ci status         # monitor a run
obfuscator ci download       # retrieve + verify + cache artifacts
obfuscator ci verify         # verify a local binary / inspect cache
obfuscator ci cache          # list/purge/env
```

### Authentication, in precedence order

1. **Explicit token** (`--token` or env: `GITHUB_TOKEN`/`GH_TOKEN`,
   `GITLAB_TOKEN`) — never stored, never logged, redacted from errors.
2. **Existing CLI sessions**: `gh auth status` / `glab auth status` are
   probed and reused — no re-authentication when a valid session exists.
3. Interactive guidance when neither exists (minimum scopes explained:
   `repo` + `workflow` for GitHub; `api` for GitLab).

## Trust model and supply-chain rules

- The workflow file is SHA-pinned per repo convention; dispatch-only (no
  implicit triggers).
- Artifact verification is **manifest + checksum + commit-identity**:
  artifacts from a different commit than requested are refused
  (`wait_and_verify` / `retrieve_artifacts` enforce it).
- A checksum downloaded next to its artifact is integrity, not
  authenticity — the trust root is the CI account + repository access
  control. Signing with an operator key is the documented future hardening
  (see LIMITATIONS).
- No secrets in artifacts: the matrix compiles the reference payload or an
  explicitly supplied payload; operator shards, licence material, and
  signing keys must never be the payload. The reference payload contains no
  secrets.
- Cache invalidation dimensions: payload digest, os, arch, ABI, libc,
  compiler versions — a cached binary never silently substitutes for a
  different payload.

## Error taxonomy (distinct, never conflated)

`obfuscator/cibuild/selection.py`: `NativeUnavailable`,
`NativeIncompatible`, `NativeCorrupted`, `RemoteBuildUnavailable`,
`AuthenticationFailure`, `CIWorkflowFailure`, `ArtifactDownloadError` —
each with actionable remediation text.

## Fallback policy (unchanged unless explicit)

Default behavior is unchanged: local `.native_blobs/` discovery as before.
The cache feeds the build only through explicit operator action.
native-first permits the Python carrier **only when explicitly allowed**;
native-only fails closed with `NativeUnavailable`. No path silently
downgrades.

## GitLab parity

`obfuscator/cibuild/templates/gitlab-ci-native.yml`: same build script,
same verification steps, same manifest contract, manual-trigger rules,
7-day artifact expiry. GitLab SaaS provides Linux runners; Windows/macOS
legs require operator-provided runners and stay visibly pending when no
runner exists — reported as infrastructure-unavailable, never as build
success. **Verification status: implementation complete with mocked API
tests; no live GitLab verification — no gitlab account/runner access in
this environment.**