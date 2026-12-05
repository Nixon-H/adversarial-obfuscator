"""LA-205 regression pins: farm workflow must sign the compiled artifact
itself and carry the sidecar in the upload."""
import sys, os, io, zipfile, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_workflow_signs_compiled_artifact():
    """The generated workflow must contain a signing step between the
    attestation binding and the artifact upload."""
    from obfuscator.core.utils import render_farm_yaml
    yaml_text = render_farm_yaml("payload.py")
    assert "Sign Compiled Artifact" in yaml_text
    # step ordering: sign before upload
    assert yaml_text.index("Sign Compiled Artifact") < yaml_text.index("- name: Upload Artifact")


def test_upload_paths_include_sidecar():
    from obfuscator.core.utils import render_farm_yaml
    yaml_text = render_farm_yaml("payload.py")
    assert ".sig.json" in yaml_text


def test_signing_step_uses_standard_signer():
    """The step must delegate to scripts.artifact_sign (no reimplementation)
    and tolerate missing keys (backward compatible, auditable downgrade)."""
    from obfuscator.core.utils import render_farm_yaml
    yaml_text = render_farm_yaml("payload.py")
    assert "sign_artifact_auto" in yaml_text
    assert "no signing key configured" in yaml_text


def test_sidecar_roundtrips_through_verifier():
    """End-to-end: a payload signed exactly as the workflow does must verify
    through _verify_download_zip with the same key."""
    from scripts.artifact_sign import sign_artifact, default_metadata
    from obfuscator.core.utils import _verify_download_zip
    import tempfile
    key = bytes.fromhex("ab" * 32)
    with tempfile.TemporaryDirectory() as td:
        payload = os.path.join(td, "payload.so")
        with open(payload, "wb") as f:
            f.write(b"\x7fELF" + os.urandom(64))
        sig = sign_artifact(payload, key, default_metadata(extra={"file": "payload.so"}))
        # build a zip exactly as actions/upload-artifact would
        zpath = os.path.join(td, "blob-payload.so.zip")
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.write(payload, "payload.so")
            zf.writestr("payload.so.sig.json", json.dumps(sig, sort_keys=True))
        assert _verify_download_zip(zpath, "blob-payload.so", key) is True


def test_tampered_payload_fails_closed():
    """A modified payload must fail verification — the control LA-205
    restored must actually bite."""
    from scripts.artifact_sign import sign_artifact, default_metadata
    from obfuscator.core.utils import _verify_download_zip
    import tempfile
    key = bytes.fromhex("cd" * 32)
    with tempfile.TemporaryDirectory() as td:
        payload = os.path.join(td, "payload.so")
        with open(payload, "wb") as f:
            f.write(b"\x7fELF-original")
        sig = sign_artifact(payload, key, default_metadata(extra={"file": "payload.so"}))
        zpath = os.path.join(td, "blob-payload.so.zip")
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("payload.so", b"\x7fELF-TAMPERED")  # not the signed bytes
            zf.writestr("payload.so.sig.json", json.dumps(sig, sort_keys=True))
        try:
            _verify_download_zip(zpath, "blob-payload.so", key)
            raise AssertionError("tampered payload verified — gate broken")
        except ValueError:
            pass
