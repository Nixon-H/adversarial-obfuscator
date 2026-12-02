"""Populate the local verified cache from a downloaded CI artifact directory.

Used by exec-test jobs: the build matrix produces the binary, the execution
leg retrieves it — exactly the operator-side distribution flow — so the
protected-app build hits the cache instead of requiring a local compiler.
"""
import json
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
    entry = cache_mod.store(cache_mod.DEFAULT_ROOT, binpath, manifest,
                            {"provider": "github", "run_id": os.environ.get("GITHUB_RUN_ID", "?"),
                             "artifact_name": os.environ.get("ARTIFACT_NAME", "?")})
    print("POPULATE-OK %s sha256=%s" % (entry.sha256[:12], manifest["sha256"][:12]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
