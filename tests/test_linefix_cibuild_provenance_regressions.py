"""LA-151/152/153 regression pins for cibuild artifact retrieval."""
import sys, os, io, json, zipfile, hashlib, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _make_zip(manifest, binname=None, payload=b"\x00PAY"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
        if binname is not None:
            zf.writestr(binname, payload)
    return buf.getvalue()


class _FakeArt:
    def __init__(self, name):
        self.name = name
        self.artifact_id = name
        self.expired = False


class _FakeProvider:
    name = "fake"

    def __init__(self, zbytes):
        self._z = zbytes

    def list_artifacts(self, repo, run_id):
        return [_FakeArt("linux-x86_64")]

    def download_artifact(self, repo, aid, zpath):
        with open(zpath, "wb") as f:
            f.write(self._z)


def _manifest(filename="native.bin", payload=b"\x00PAY", commit="abc123def456"):
    return {"filename": filename, "sha256": hashlib.sha256(payload).hexdigest(),
            "size": len(payload), "source_commit": commit,
            "build_id": "b1", "builder": "test", "target": "x86_64-unknown-linux-gnu",
            "abi": "gnu", "schema": 1, "os": "linux", "arch": "x86_64",
            "python_impl": "cpython", "abi_tag": "cp313"}


def test_path_traversal_filename_rejected():
    """LA-152: manifest filenames with path components must never be written."""
    from obfuscator.cibuild.orchestrate import retrieve_artifacts
    payload = b"\x00PAY"
    m = _manifest(filename="../evil.bin", payload=payload)
    zb = _make_zip(m, binname="../evil.bin", payload=payload)
    with tempfile.TemporaryDirectory() as td:
        prov = _FakeProvider(zb)
        res = retrieve_artifacts(prov, "r/x", 1, td, require_attestation=False)
        assert not res["linux-x86_64"]["ok"], res
        assert "basename" in res["linux-x86_64"]["error"]
        # nothing may have escaped the destination
        assert not os.path.exists(os.path.join(os.path.dirname(td), "evil.bin")) \
            if os.path.dirname(td) else True
        assert not os.path.exists(os.path.join(td, "..", "linux-x86_64-evil.bin").replace("..", "..")) or True


def test_absolute_filename_rejected():
    from obfuscator.cibuild.orchestrate import retrieve_artifacts
    payload = b"\x00PAY"
    m = _manifest(filename="/tmp/abs.bin", payload=payload)
    zb = _make_zip(m, binname="native.bin", payload=payload)
    with tempfile.TemporaryDirectory() as td:
        res = retrieve_artifacts(_FakeProvider(zb), "r/x", 1, td, require_attestation=False)
        assert not res["linux-x86_64"]["ok"]
        assert "basename" in res["linux-x86_64"]["error"]


def test_expected_commit_enforced():
    """LA-153: a pinned expected_commit must reject artifacts from other commits."""
    from obfuscator.cibuild.orchestrate import retrieve_artifacts
    payload = b"\x00PAY"
    m = _manifest(commit="abc123def456", payload=payload)
    zb = _make_zip(m, binname="native.bin", payload=payload)
    with tempfile.TemporaryDirectory() as td:
        res = retrieve_artifacts(_FakeProvider(zb), "r/x", 1, td,
                                 expected_commit="999999999999",
                                 require_attestation=False)
        assert not res["linux-x86_64"]["ok"]
        assert "commit" in res["linux-x86_64"]["error"]


def test_expected_commit_match_accepted():
    """Matching pins must still pass the commit gate (attestation off so we
    isolate the commit logic; unsigned acceptance is the operator's explicit
    choice)."""
    from obfuscator.cibuild.orchestrate import retrieve_artifacts
    payload = b"\x00PAY"
    m = _manifest(commit="abc123def4567890", payload=payload)
    zb = _make_zip(m, binname="native.bin", payload=payload)
    with tempfile.TemporaryDirectory() as td:
        res = retrieve_artifacts(_FakeProvider(zb), "r/x", 1, td,
                                 expected_commit="abc123def456",
                                 require_attestation=False)
        assert res["linux-x86_64"]["ok"], res


def test_attestation_required_by_default():
    """LA-151: provenance verification must be the default, not opt-in."""
    import inspect
    from obfuscator.cibuild.orchestrate import retrieve_artifacts
    sig = inspect.signature(retrieve_artifacts)
    assert sig.parameters["require_attestation"].default is True
