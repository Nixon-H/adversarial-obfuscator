"""End-to-end orchestration: deploy workflow, trigger, monitor, retrieve,
verify, cache. This is the glue between the provider interface and the
local cache/selection layers. Every step fails with the selection taxonomy.
"""
import io
import json
import os
import zipfile

from . import cache as cache_mod
from .auth import discover_github, discover_gitlab
from .manifest import load_manifest, check_integrity, compatibility_problems, environment_fingerprint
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
        return get_provider(name, disc.token), disc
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


def retrieve_artifacts(provider, repo, run_id, dest_dir, expected_commit=None):
    """Download every artifact of the run, verify manifests+checksums,
    and cache the verified binaries. Returns per-target results.

    An artifact whose manifest is missing/invalid or whose binary fails
    integrity is REJECTED — it never reaches the cache, and the failure is
    reported per-target rather than poisoning the batch.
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
            if binname not in names:
                results[art.name] = {"ok": False, "error": "binary %s missing in zip" % binname}
                continue
            outbin = os.path.join(dest_dir, "%s-%s" % (art.name, binname))
            with open(outbin, "wb") as f:
                f.write(zf.read(binname))
            iproblems = check_integrity(manifest, outbin)
            if iproblems:
                results[art.name] = {"ok": False, "error": "; ".join(iproblems)}
                continue
            prov = {"provider": provider.name, "repo": repo, "run_id": str(run_id),
                    "artifact_name": art.name, "artifact_id": str(art.artifact_id)}
            entry = cache_mod.store(cache_mod.DEFAULT_ROOT, outbin, manifest, prov)
            results[art.name] = {"ok": True, "sha256": entry.sha256,
                                 "manifest": manifest, "path": entry.binary_path}
        except (zipfile.BadZipFile, ValueError, KeyError) as e:
            results[art.name] = {"ok": False, "error": "invalid artifact: %s" % e}
    return results
