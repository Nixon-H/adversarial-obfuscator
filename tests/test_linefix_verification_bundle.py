"""LA-1009: verification bundle authentication is genuine or honestly absent.

The package promised a 'signed tar.gz bundle' but implemented hashing
only -- no signature, no key, so adversarial tampering just re-hashes.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_bundle_signed_or_honestly_unsigned(tmp_path):
    import json
    import os
    from scripts.verification_bundle.bundler import VerificationBundler
    build = tmp_path / "build"
    out = tmp_path / "out"
    build.mkdir()
    out.mkdir()
    (build / "artifact.txt").write_text("evidence")
    VerificationBundler(str(build), str(out)).build_bundle()
    data = json.load(open(os.path.join(str(out), "bundle_summary.json")))
    auth = data.get("authentication", "")
    assert auth, "authentication state must always be declared"
    if "bundle_signature" in data:
        assert data["bundle_signature"].get("hex"), \
            "a present signature must be genuine"
    else:
        assert "UNSIGNED" in auth, \
            "hash-only posturing as signed was LA-1009"


def test_signing_uses_established_machinery():
    src = open(ROOT + "/scripts/verification_bundle/bundler.py", encoding="utf-8").read()
    assert "sign_artifact_auto" in src, \
        "must reuse the project signing machinery, not reimplementation"
