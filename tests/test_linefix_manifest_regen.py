"""LA-260 regression pins: the artefact manifest must be regenerated
against post-mutation bytes before classification consumes it."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_manifest_regenerated_before_classification():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert "write_manifest(BUILD_DIR, _mut_art)" in src
    assert "artefact manifest regenerated against post-mutation bytes" in src


def test_regeneration_failure_fails_closed():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert "refusing" in src and "to classify against stale evidence" in src


def test_write_manifest_reflects_current_bytes():
    # behavioral: write_manifest hashes what is on disk NOW — regenerating
    # after a mutation must change the recorded hash.
    import hashlib
    import tempfile
    from scripts.artifacts.manifest import write_manifest, manifest_path
    import json
    with tempfile.TemporaryDirectory() as td:
        art = os.path.join(td, "payload_obfuscated.py")
        with open(art, "w") as fh:
            fh.write("print('v1')\n")
        p1 = write_manifest(td, art)
        h1 = json.load(open(p1))["artefact"]["sha256"]
        with open(art, "w") as fh:
            fh.write("print('v2-mutated')\n")
        p2 = write_manifest(td, art)
        h2 = json.load(open(p2))["artefact"]["sha256"]
        assert h1 != h2
        assert h2 == hashlib.sha256(b"print('v2-mutated')\n").hexdigest()
