"""Populate the local verified cache from a downloaded CI artifact directory.

Used by exec-test jobs: the build matrix produces the binary, the execution
leg retrieves it — exactly the operator-side distribution flow — so the
protected-app build hits the cache instead of requiring a local compiler.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from obfuscator.cibuild import cache as cache_mod
from obfuscator.cibuild.manifest import load_manifest, check_integrity


def main():
    src_dir = sys.argv[1]
    manifest = load_manifest(open(os.path.join(src_dir, "manifest.json"), encoding="utf-8").read())
    binname = manifest["filename"]
    binpath = os.path.join(src_dir, binname)
    problems = check_integrity(manifest, binpath)
    if problems:
        print("POPULATE-FAIL: %s" % "; ".join(problems))
        return 1
    # attestation enforcement: when gh + token are present (always true on
    # GitHub runners), the sigstore bundle must verify — same trust root as
    # operator-side retrieval. Skip only when the tooling genuinely absent.
    import shutil
    import subprocess
    gh = shutil.which("gh")
    env_t = dict(os.environ)
    if gh and "GH_TOKEN" not in env_t and "GITHUB_TOKEN" in env_t:
        env_t["GH_TOKEN"] = env_t["GITHUB_TOKEN"]
    # authenticated if a token is in env OR the gh CLI session itself is —
    # `gh attestation verify` accepts either, so the gate must too
    gh_authed = False
    if gh:
        if env_t.get("GH_TOKEN"):
            gh_authed = True
        else:
            probe = subprocess.run([gh, "auth", "token"], capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=20)
            gh_authed = probe.returncode == 0 and bool((probe.stdout or "").strip())
    if gh and gh_authed:
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        ver = subprocess.run([gh, "attestation", "verify", binpath, "--repo", repo],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env_t)
        if ver.returncode != 0:
            print("POPULATE-FAIL: attestation verification failed: %s"
                  % ((ver.stdout or "") + (ver.stderr or ""))[-200:])
            return 1
        print("attestation: VERIFIED")
    else:
        # LA-348: tooling absence used to print "skipped" and install the
        # unauthenticated binary into the VERIFIED cache anyway -- a
        # silent downgrade of the operator-side trust root.  Fail closed:
        # refuse unless the operator explicitly accepts the risk.
        if os.environ.get("CI_CACHE_ALLOW_UNATTESTED") != "1":
            print("POPULATE-FAIL: attestation tooling absent (gh/token) "
                  "-- refusing to install an unauthenticated binary into "
                  "the verified cache. Set CI_CACHE_ALLOW_UNATTESTED=1 to "
                  "explicitly accept the risk.")
            return 1
        print("attestation: UNATTESTED (operator-accepted risk, "
              "CI_CACHE_ALLOW_UNATTESTED=1)")
    entry = cache_mod.store(cache_mod.DEFAULT_ROOT, binpath, manifest,
                            {"provider": "github", "run_id": os.environ.get("GITHUB_RUN_ID", "?"),
                             "artifact_name": os.environ.get("ARTIFACT_NAME", "?")})
    print("POPULATE-OK %s sha256=%s" % (entry.sha256[:12], manifest["sha256"][:12]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
