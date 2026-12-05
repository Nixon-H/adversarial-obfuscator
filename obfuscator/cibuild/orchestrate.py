"""End-to-end orchestration: deploy workflow, trigger, monitor, retrieve,
verify, cache. This is the glue between the provider interface and the
local cache/selection layers. Every step fails with the selection taxonomy.
"""
import os
import zipfile

from . import cache as cache_mod
from .auth import discover_github, discover_gitlab
from .manifest import load_manifest, check_integrity
from .providers import get_provider, CIError
from .selection import (ArtifactDownloadError, AuthenticationFailure,
                        CIWorkflowFailure, RemoteBuildUnavailable)

WORKFLOW_PATH = ".github/workflows/native-payload-matrix.yml"
GITLAB_CI_PATH = ".gitlab-ci.yml"
TEMPLATE = os.path.join(os.path.dirname(__file__), "templates",
                        "native-payload-matrix.yml")


def workflow_template():
    with open(TEMPLATE, "rb") as f:
        return f.read()


def resolve_provider(name, explicit_token=None):
    """Auth discovery + provider construction, mapped onto the taxonomy."""
    disc = discover_github(explicit_token) if name == "github" else discover_gitlab(explicit_token)
    if not disc.ok:
        raise AuthenticationFailure(disc.describe())
    try:
        return get_provider(name, disc.token, transport=getattr(disc, 'transport', None)), disc
    except CIError as e:
        raise RemoteBuildUnavailable(str(e))


def ensure_workflow(provider, repo, branch=None, dry_run=True):
    """Inspect/present the workflow configuration operation.

    dry_run=True (default) ONLY reports what would change — the CLI shows
    this to the user and requires explicit approval before calling with
    dry_run=False. Never touches unrelated files: exactly one path is
    written, on the given branch.
    """
    existing = provider.get_file(repo, WORKFLOW_PATH, ref=branch)
    want = workflow_template()
    if existing == want:
        return {"action": "none", "detail": "workflow already present and current"}
    if existing is None:
        action = {"action": "add", "path": WORKFLOW_PATH, "branch": branch,
                  "bytes": len(want)}
    else:
        action = {"action": "update", "path": WORKFLOW_PATH, "branch": branch,
                  "current_bytes": len(existing), "new_bytes": len(want)}
    if dry_run:
        return action
    provider.put_file(repo, WORKFLOW_PATH, want,
                      "chore(ci): native payload build matrix", branch=branch)
    action["applied"] = True
    return action


def trigger_native_build(provider, repo, ref, python_version, payload_path):
    """Dispatch the matrix workflow and locate the resulting run."""
    workflow_ref = "native-payload-matrix.yml"
    ok = provider.dispatch_workflow(
        repo, workflow_ref, ref,
        inputs={"python_version": python_version, "payload_path": payload_path})
    if ok is False:
        raise RemoteBuildUnavailable("workflow dispatch rejected")
    # GitHub dispatch returns no run id: the run appears moments later.
    # Poll list_runs for a run created AFTER this dispatch — measured defect:
    # without the cutoff, a slow-registering dispatch resolves to the
    # previous (unrelated, possibly failed) run on the same ref.
    import time
    if type(ok) in (str, int):
        return str(ok)  # gitlab returns pipeline id directly
    dispatched_at = time.time()
    deadline = dispatched_at + 90
    while time.time() < deadline:
        runs = provider.list_runs(repo, workflow_ref=workflow_ref,
                                  branch=ref, limit=10)
        fresh = [r for r in runs
                 if not r.created_at or r.created_at >= dispatched_at - 5]
        if fresh:
            return fresh[0].run_id
        time.sleep(3)
    raise RemoteBuildUnavailable("workflow dispatched but no run appeared")


def wait_and_verify(provider, repo, run_id, expected_commit=None,
                    timeout=3600, progress=None):
    """Wait for completion and enforce outcome expectations."""
    try:
        info = provider.wait_for_run(repo, run_id, timeout=timeout,
                                     progress=progress)
    except CIError as e:
        raise RemoteBuildUnavailable(str(e))
    if expected_commit and info.commit_sha and \
            not info.commit_sha.startswith(expected_commit[:12]):
        raise CIWorkflowFailure(
            "run built commit %s, expected %s — refusing stale/unrelated artifacts"
            % (info.commit_sha, expected_commit))
    if not info.succeeded:
        raise CIWorkflowFailure(
            "run %s finished with conclusion %r (url: %s)"
            % (run_id, info.conclusion, info.url))
    return info



def verify_attestation(binary_path, repo, provider_name="github"):
    """Cryptographic provenance verification via sigstore attestation.

    Trust root analysis: `gh attestation verify` fetches the signed bundle
    from GitHub's attestation API BY DIGEST and validates the sigstore
    chain against the repository workflow identity. An attacker who replaces
    artifact+manifest+checksum cannot mint a bundle binding their binary to
    this repo's workflow — the signing identity exists only inside the OIDC
    context of the genuine workflow run. The downloaded artifact therefore
    carries no part of the trust root.

    Returns (ok, detail). Network failures are distinguished from
    cryptographic failures in the detail string — never silently passed.
    """
    import shutil
    import subprocess
    if provider_name != "github":
        return False, "attestation verification implemented for github only"
    gh = shutil.which("gh")
    if not gh:
        return False, "gh CLI required for attestation verification"
    try:
        proc = subprocess.run(
            [gh, "attestation", "verify", binary_path, "--repo", repo],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        return False, "attestation verification timed out"
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode == 0:
        return True, out.strip().splitlines()[-1][:120] if out.strip() else "verified"
    if "no attestations" in out.lower():
        return False, "unsigned: no attestation exists for this binary digest"
    return False, "attestation verification failed: %s" % out.strip()[:160]

def verify_sidecar_provenance(zpath, zf, binname):
    """Sidecar-based provenance for non-sigstore lanes (LA-154).

    The build lane signs the compiled artifact with the artifact_sign
    scheme; the sidecar rides inside the artifact zip next to the binary.
    Verification is fail-closed when a verification key is configured and
    the sidecar is missing, unreadable, or mismatched.  With no key
    configured at all there is nothing to verify against — the operator's
    unsigned acceptance is the documented downgrade path.

    Returns (ok, detail).
    """
    try:
        from scripts.artifact_sign import (
            resolve_key, resolve_ed25519_public_keys, verify_zip_sidecars,
        )
    except Exception as e:
        return False, "artifact_sign unavailable: %s" % e
    key = resolve_key()
    pinned = resolve_ed25519_public_keys()
    if key is None and not pinned:
        return False, ("no verification key configured (NIXON_ARTIFACT_KEY_HEX/"
                       "NIXON_SIGN_KEY/ed25519 pins) — cannot establish provenance")
    sidecar = binname + ".sig.json"
    try:
        names = zf.namelist()
    except Exception:
        names = []
    # the sidecar may sit at zip root or inside the lane's output directory
    has_sidecar = any(n.endswith(sidecar) or n == sidecar for n in names)
    if not has_sidecar:
        return False, "unsigned: no %s sidecar in artifact" % sidecar
    try:
        count = verify_zip_sidecars(zpath, key)
    except Exception as e:
        return False, "sidecar verification failed: %s" % e
    if count < 1:
        return False, "no sidecars verified"
    return True, "sidecar verified (%d)" % count


def retrieve_artifacts(provider, repo, run_id, dest_dir, expected_commit=None,
                       require_attestation=True):
    """Download every artifact of the run, verify manifests+checksums,
    and cache the verified binaries. Returns per-target results.

    An artifact whose manifest is missing/invalid or whose binary fails
    integrity is REJECTED — it never reaches the cache, and the failure is
    reported per-target rather than poisoning the batch.

    Line audit LA-151: cryptographic provenance verification (sigstore
    attestation) is REQUIRED by default.  Passing require_attestation=False
    is an explicit, visible operator decision to accept unsigned binaries —
    it exists for lanes that cannot mint attestations, never as the silent
    default.
    """
    os.makedirs(dest_dir, exist_ok=True)
    try:
        artifacts = provider.list_artifacts(repo, run_id)
    except CIError as e:
        raise ArtifactDownloadError(str(e))
    if not artifacts:
        raise ArtifactDownloadError("run produced no artifacts")
    results = {}
    for art in artifacts:
        if art.expired:
            results[art.name] = {"ok": False, "error": "artifact expired"}
            continue
        zpath = os.path.join(dest_dir, "%s.zip" % art.name)
        try:
            provider.download_artifact(repo, art.artifact_id, zpath)
        except CIError as e:
            results[art.name] = {"ok": False, "error": "download failed: %s" % e}
            continue
        try:
            zf = zipfile.ZipFile(zpath)
            names = zf.namelist()
            if "manifest.json" not in names:
                results[art.name] = {"ok": False, "error": "manifest missing"}
                continue
            manifest = load_manifest(zf.read("manifest.json").decode())
            binname = manifest["filename"]
            # Line audit LA-152: manifest filenames are attacker-controlled
            # zip content.  Normalize to a basename and verify the resolved
            # output path stays inside the destination directory — values
            # containing ../ or absolute components would otherwise write
            # anywhere the operator can write.
            if binname != os.path.basename(binname) or binname in ("", ".", ".."):
                results[art.name] = {"ok": False,
                                     "error": "manifest filename %r is not a plain basename" % binname}
                continue
            if binname not in names:
                results[art.name] = {"ok": False, "error": "binary %s missing in zip" % binname}
                continue
            outbin = os.path.join(dest_dir, "%s-%s" % (art.name, binname))
            if os.path.realpath(outbin) != os.path.realpath(os.path.abspath(outbin)) or \
                    not os.path.realpath(outbin).startswith(os.path.realpath(dest_dir) + os.sep):
                results[art.name] = {"ok": False, "error": "output path escapes destination"}
                continue
            with open(outbin, "wb") as f:
                f.write(zf.read(binname))
            iproblems = check_integrity(manifest, outbin)
            if iproblems:
                results[art.name] = {"ok": False, "error": "; ".join(iproblems)}
                continue
            if require_attestation:
                if provider.name == "github":
                    aok, adetail = verify_attestation(outbin, repo, provider.name)
                else:
                    # Line audit LA-154: non-GitHub lanes have no sigstore
                    # OIDC, so provenance uses the artifact_sign sidecar
                    # scheme — the lane signs the compiled binary in-CI and
                    # the sidecar rides inside the artifact zip.  With a
                    # verification key configured the check is mandatory;
                    # without one it is an explicit unsigned acceptance
                    # (the operator chose --allow-unsigned or accepted the
                    # documented downgrade).
                    aok, adetail = verify_sidecar_provenance(zpath, zf, binname)
                if not aok:
                    results[art.name] = {"ok": False,
                                         "error": "provenance: %s" % adetail}
                    continue
            # Line audit LA-153: a caller-pinned expected_commit must bind
            # HERE, not only in the --wait path — otherwise direct downloads
            # silently consume artifacts from an unrelated commit.
            if expected_commit:
                mcommit = str(manifest.get("source_commit") or "")
                if not mcommit or not mcommit.startswith(expected_commit[:12]):
                    results[art.name] = {"ok": False,
                                         "error": "manifest commit %r does not match expected %r"
                                                  % (mcommit or "<absent>", expected_commit)}
                    continue
            prov = {"provider": provider.name, "repo": repo, "run_id": str(run_id),
                    "artifact_name": art.name, "artifact_id": str(art.artifact_id)}
            entry = cache_mod.store(cache_mod.DEFAULT_ROOT, outbin, manifest, prov)
            results[art.name] = {"ok": True, "sha256": entry.sha256,
                                 "manifest": manifest, "path": entry.binary_path}
        except (zipfile.BadZipFile, ValueError, KeyError) as e:
            results[art.name] = {"ok": False, "error": "invalid artifact: %s" % e}
    return results
