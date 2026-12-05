"""LA-154 regression pins: GitLab-lane artifacts must carry verifiable
cryptographic provenance via the artifact_sign sidecar scheme."""
import sys, os, io, json, zipfile, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _lane_zip(payload=b"\x7fELF-gitlab-binary", key=bytes.fromhex("ab" * 32), tamper=False):
    """Build a zip mimicking the GitLab lane layout: nested output dir,
    manifest, binary, and the signature sidecar the LA-154 signing step adds."""
    from scripts.artifact_sign import sign_artifact, default_metadata
    with tempfile.TemporaryDirectory() as td:
        binary = os.path.join(td, "payload")
        data = payload if not tamper else payload + b"-TAMPERED"
        with open(binary, "wb") as f:
            f.write(data)
        sig = sign_artifact(binary, key, default_metadata(extra={"file": "payload"}))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            inner = "native-out-linux-x86_64"
            zf.writestr(inner + "/manifest.json", json.dumps({"filename": "payload"}))
            zf.writestr(inner + "/payload", payload if tamper else data)
            zf.writestr(inner + "/payload.sig.json", json.dumps(sig, sort_keys=True))
        return buf.getvalue(), key


def test_sidecar_provenance_verifies():
    from obfuscator.cibuild.orchestrate import verify_sidecar_provenance
    zb, key = _lane_zip()
    with tempfile.TemporaryDirectory() as td:
        zpath = os.path.join(td, "a.zip")
        with open(zpath, "wb") as f:
            f.write(zb)
        os.environ["NIXON_ARTIFACT_KEY_HEX"] = key.hex()
        try:
            with zipfile.ZipFile(zpath) as zf:
                ok, detail = verify_sidecar_provenance(zpath, zf, "payload")
        finally:
            del os.environ["NIXON_ARTIFACT_KEY_HEX"]
        assert ok, detail


def test_tampered_binary_fails_closed():
    from obfuscator.cibuild.orchestrate import verify_sidecar_provenance
    zb, key = _lane_zip(tamper=True)
    with tempfile.TemporaryDirectory() as td:
        zpath = os.path.join(td, "a.zip")
        with open(zpath, "wb") as f:
            f.write(zb)
        os.environ["NIXON_ARTIFACT_KEY_HEX"] = key.hex()
        try:
            with zipfile.ZipFile(zpath) as zf:
                ok, detail = verify_sidecar_provenance(zpath, zf, "payload")
        finally:
            del os.environ["NIXON_ARTIFACT_KEY_HEX"]
        assert not ok
        assert "failed" in detail or "unsigned" in detail or "mismatch" in detail.lower()


def test_missing_sidecar_fails_when_key_configured():
    """No sidecar + configured key = provenance failure, never silent pass."""
    from obfuscator.cibuild.orchestrate import verify_sidecar_provenance
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("native-out-linux-x86_64/payload", b"x")
    with tempfile.TemporaryDirectory() as td:
        zpath = os.path.join(td, "a.zip")
        with open(zpath, "wb") as f:
            f.write(buf.getvalue())
        os.environ["NIXON_ARTIFACT_KEY_HEX"] = "ab" * 32
        try:
            with zipfile.ZipFile(zpath) as zf:
                ok, detail = verify_sidecar_provenance(zpath, zf, "payload")
        finally:
            del os.environ["NIXON_ARTIFACT_KEY_HEX"]
        assert not ok
        assert "unsigned" in detail


def test_gitlab_template_signs():
    """The template must carry the signing step and reference the CI variables."""
    tmpl = open(os.path.join(os.path.dirname(__file__), "..",
                             "obfuscator", "cibuild", "templates",
                             "gitlab-ci-native.yml")).read()
    assert "sign_artifact_auto" in tmpl
    assert ".sig.json" in tmpl
    assert "LA-154" in tmpl
