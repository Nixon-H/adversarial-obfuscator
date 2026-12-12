"""Per-build secrets/provenance evidence snapshot regression tests."""

import hashlib
import importlib.util
import json
import os


def _load_builder():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "re-bench", "tools", "build_absolute.py")
    spec = importlib.util.spec_from_file_location("build_absolute_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_secrets_snapshot_copies_only_public_key_and_hashes_secret_files(tmp_path):
    builder = _load_builder()
    sec = tmp_path / "secrets"
    out = tmp_path / "out"
    sec.mkdir()
    out.mkdir()
    secret_value = "ff" * 32 + "\n"
    public_value = "04" * 32 + "\n"
    (sec / "nx_seal_shard.hex").write_text(secret_value, encoding="utf-8")
    (sec / "provenance.public.hex").write_text(public_value, encoding="utf-8")

    snapshot = builder.write_secrets_snapshot(sec, out, "absolute-native-only", "cipher")

    assert (out / "provenance.public.hex").read_text(encoding="utf-8") == public_value
    manifest_path = out / "secrets.manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["secret_values_included"] is False
    assert manifest["provenance_public_copied"] is True
    assert manifest["provenance_public_sha256"] == hashlib.sha256(public_value.encode()).hexdigest()
    entries = {entry["name"]: entry for entry in manifest["files"]}
    assert entries["nx_seal_shard.hex"]["sha256"] == hashlib.sha256(secret_value.encode()).hexdigest()
    assert entries["provenance.public.hex"]["sha256"] == hashlib.sha256(public_value.encode()).hexdigest()
    manifest_text = manifest_path.read_text(encoding="utf-8")
    assert secret_value.strip() not in manifest_text
    assert str(sec) not in manifest_text
    assert snapshot["variant"] == "absolute-native-only"
