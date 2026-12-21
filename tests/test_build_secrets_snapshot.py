"""Per-build secrets/provenance evidence snapshot regression tests."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path


def _load_builder():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "re-bench", "tools", "build_absolute.py")
    spec = importlib.util.spec_from_file_location("build_absolute_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_secrets_snapshot_never_copies_release_pin_and_classifies_secrets(tmp_path):
    builder = _load_builder()
    sec = tmp_path / "secrets"
    out = tmp_path / "out"
    sec.mkdir()
    out.mkdir()
    shard_value = "11" * 32 + "\n"
    pin_value = "ff" * 32 + "\n"
    (sec / "nx_seal_shard.hex").write_text(shard_value, encoding="utf-8")
    (sec / "release.pin.hex").write_text(pin_value, encoding="utf-8")
    (sec / "provenance.public.hex").write_text(pin_value, encoding="utf-8")

    snapshot = builder.write_secrets_snapshot(sec, out, "absolute-native-only", "cipher")

    # Neither canonical nor legacy release-pin file may be copied into raw output.
    assert not (out / "release.pin.hex").exists()
    assert not (out / "provenance.public.hex").exists()
    manifest_path = out / "secrets.manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["secret_values_included"] is False
    assert manifest["release_pin_secret_bearing"] is True
    assert manifest["release_pin_copied"] is False
    assert manifest["release_pin_sha256"] == hashlib.sha256(pin_value.encode()).hexdigest()
    entries = {entry["name"]: entry for entry in manifest["files"]}
    assert entries["nx_seal_shard.hex"]["classification"] == "operator_shard_secret"
    assert entries["nx_seal_shard.hex"]["secret_bearing"] is True
    assert entries["nx_seal_shard.hex"]["sha256"] == hashlib.sha256(shard_value.encode()).hexdigest()
    assert entries["release.pin.hex"]["classification"] == "operator_release_secret"
    assert entries["provenance.public.hex"]["classification"] == "operator_release_secret_legacy_alias"
    assert entries["release.pin.hex"]["sha256"] == hashlib.sha256(pin_value.encode()).hexdigest()
    manifest_text = manifest_path.read_text(encoding="utf-8")
    assert pin_value.strip() not in manifest_text
    assert shard_value.strip() not in manifest_text
    assert str(sec) not in manifest_text
    assert snapshot["variant"] == "absolute-native-only"


def test_release_pin_filename_resolution_prefers_canonical_and_supports_legacy(tmp_path):
    import sys

    tools = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "re-bench", "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import release_pin_file

    # Neither present.
    assert release_pin_file.resolve_release_pin_path(tmp_path) is None
    assert release_pin_file.read_release_pin(tmp_path) == ""
    # Legacy alias only.
    (tmp_path / "provenance.public.hex").write_text("legacy-pin\n", encoding="utf-8")
    assert release_pin_file.resolve_release_pin_path(tmp_path).name == "provenance.public.hex"
    assert release_pin_file.read_release_pin(tmp_path) == "legacy-pin"
    # Canonical name takes precedence over the legacy alias.
    (tmp_path / "release.pin.hex").write_text("canonical-pin\n", encoding="utf-8")
    assert release_pin_file.resolve_release_pin_path(tmp_path).name == "release.pin.hex"
    assert release_pin_file.read_release_pin(tmp_path) == "canonical-pin"


def _oracle_data():
    root = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return json.loads((root / "tests" / "fixtures" / "private_oracle_synthetic.json").read_text())


def _write_oracle(path, data, mode=0o600):
    path.write_text(json.dumps(data), encoding="utf-8")
    os.chmod(path, mode)
    return path


def test_private_oracle_loader_requires_operator_file_and_validates_fields(tmp_path, monkeypatch):
    import sys
    import pytest

    root = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    tools = os.path.join(str(root), "re-bench", "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import private_oracle

    monkeypatch.delenv("ABSMAX_PRIVATE_ORACLE", raising=False)
    with pytest.raises(RuntimeError):
        private_oracle.load_private_oracle()
    missing = tmp_path / "missing.json"
    with pytest.raises(RuntimeError):
        private_oracle.load_private_oracle(str(missing))
    # In-repository fixture path is refused even with 0600 permissions.
    in_repo = root / "tests" / "fixtures" / "private_oracle_synthetic.json"
    old_mode = in_repo.stat().st_mode & 0o777
    os.chmod(in_repo, 0o600)
    try:
        with pytest.raises(RuntimeError, match="outside the public repository"):
            private_oracle.load_private_oracle(str(in_repo))
    finally:
        os.chmod(in_repo, old_mode)
    # Missing/wrong schema, permissive permissions, malformed key lengths.
    missing_schema = _oracle_data(); missing_schema.pop("schema")
    with pytest.raises(RuntimeError, match="missing fields"):
        private_oracle.load_private_oracle(str(_write_oracle(tmp_path / "noschema.json", missing_schema)))
    wrong_schema = _oracle_data(); wrong_schema["schema"] = "wrong/v0"
    with pytest.raises(RuntimeError, match="schema must be"):
        private_oracle.load_private_oracle(str(_write_oracle(tmp_path / "wrongschema.json", wrong_schema)))
    permissive = _write_oracle(tmp_path / "permissive.json", _oracle_data(), mode=0o644)
    with pytest.raises(RuntimeError, match="permissions are too open"):
        private_oracle.load_private_oracle(str(permissive))
    short_key = _oracle_data(); short_key["target_key_hex"] = short_key["target_key_hex"][:-2]
    with pytest.raises(RuntimeError, match="length mismatch"):
        private_oracle.load_private_oracle(str(_write_oracle(tmp_path / "short.json", short_key)))
    mismatched = _oracle_data()
    raw_key = bytearray(bytes.fromhex(mismatched["target_key_hex"]))
    raw_key[0] ^= 0x01
    mismatched["target_key_hex"] = bytes(raw_key).hex()
    assert len(raw_key) == len(mismatched["secret"].encode("utf-8"))
    with pytest.raises(RuntimeError, match="does not match the G2 secret contract"):
        private_oracle.load_private_oracle(str(_write_oracle(tmp_path / "mismatched.json", mismatched)))
    odd_hex = _oracle_data(); odd_hex["target_key_hex"] = odd_hex["target_key_hex"][:-1]
    with pytest.raises(RuntimeError, match="exact even-length hex"):
        private_oracle.load_private_oracle(str(_write_oracle(tmp_path / "odd.json", odd_hex)))
    good = _write_oracle(tmp_path / "good.json", _oracle_data())
    data = private_oracle.load_private_oracle(str(good))
    assert data["secret"].startswith("SYNTHETIC-TEST-")
    assert data["schema"] == "absmax-g2-private-oracle/v1"
