# Supply-Chain Security Assessment — Remote Native Builds

Date: 2026-12-02. Scope: the trust boundary introduced by compiling payload
carriers on CI infrastructure and distributing them back to operator
builds. Method: threat enumeration against the implemented system, with
the control status measured in code, not aspirations.

## Trust root

The trust root is the operator's CI account (GitHub or GitLab) plus the
repository's access control. Whoever can push the workflow file or trigger
it controls the binary the operator later embeds. This is inherent to
remote building — the controls below bound, not eliminate, that trust.

## Threat register

| threat | control in implementation | status |
|---|---|---|
| stale artifact from unrelated commit | `wait_and_verify` + `retrieve_artifacts` compare run head SHA against the requested commit and refuse mismatch | enforced |
| corrupted/tampered zip in transit or storage | per-binary sha256 in manifest re-verified after download; cache re-verifies at selection time (measured: tampered cache file raises `NativeCorrupted`) | enforced |
| wrong os/arch/ABI/glibc substitution | manifest compatibility rules; measured catch: ubuntu-latest glibc-2.43 binary correctly refused on glibc-2.41 host | enforced |
| cross-architecture confusion | arch field mandatory; arm64 binary rejected on x86_64 host in live test | enforced |
| artifact expired/unavailable | explicit `ArtifactDownloadError`, never silent skip | enforced |
| filename-based selection | no filename trust anywhere: selection is manifest-driven | enforced by design |
| malicious workflow modification | workflow is dispatch-only, SHA-pinned actions, least-privilege token (`contents: read`, `actions: read`); modification requires repo push access — same trust root as the source itself | bounded by repo ACL |
| dependency compromise at build time | `--require-hashes -r requirements.lock` pinned install on every leg | enforced |
| credential leakage in logs/exceptions | tokens redacted at the provider error boundary (tested); `--token` values never stored, never written to workflow files | enforced |
| secrets in uploaded artifacts | the matrix compiles reference/explicit payloads; operator shards and licence material are documented as forbidden payloads — this is procedural, not technical | documented boundary |
| checksum-as-authenticity confusion | checksums verify integrity only; authenticity derives from the trust root. Documented explicitly because same-origin checksums prove nothing against a malicious uploader | documented |
| mutable download URLs | artifacts fetched by immutable artifact ID through the provider API, not URLs | enforced |
| untrusted fork PRs triggering builds | no pull_request triggers exist; dispatch requires explicit operator action with write access | enforced by design |
| cache poisoning across payloads | cache key includes payload_sha256; a binary never binds to a different payload | enforced |
| compromised CI credentials | blast radius limited to artifact trust; mitigation = operator re-verification (`obfuscator ci verify`) and future provenance signing | partial — see gaps |

## Gaps and honest limitations

1. **No independent cryptographic provenance.** Artifact authenticity
   equals "came from the operator's own CI run". An operator signing key
   (minisign/sigstore) verified locally before caching is the correct
   hardening and is not yet implemented — the existing Ed25519 sidecar
   machinery in `GitHubBuildFarm` is the integration point.
2. **Runner integrity is Microsoft's/GitLab's.** A compromised runner
   image can produce a malicious binary that passes every check. This is
   inherent to hosted CI; the mitigation is the same trust root as any CI
   use. Operators with stronger requirements can self-host runners — the
   workflow makes no SaaS-only assumptions beyond labels.
3. **Import verification executes payload code.** The runner import test
   runs the payload's top-level code in the runner sandbox. A malicious
   payload thus executes in CI — but the operator chooses the payload;
   this is not a cross-tenant exposure.
4. **Replay within retention window**: artifacts live 7 days; cache
   provenance records run id + artifact id so a stale cache entry is
   traceable, but there is no freshness ceiling. Documented, not enforced.

## What is NOT in the trust boundary

Operator shards, Shamir shares, production signing keys, and customer
licence material never belong in CI — not as payload content, not as
secrets, not as workflow inputs. The enforcement architecture is
loader-resident precisely so the native carrier carries no security
decisions; a substituted carrier cannot weaken enforcement, only fail to
load — and fail-closed behavior is the loader's documented property.
