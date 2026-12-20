"""Runtime operator shards prefer regular files over secret-bearing env vars."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obfuscator.core.pipeline import generate_hybrid_loader_script  # noqa: E402
from obfuscator.key_emit import apply_operator_key_mask, derive_effective_key  # noqa: E402

_RAW_KEY = bytes(range(32))
_BLANKS = {"windows": "", "linux": "", "darwin": "", "android": ""}


def _exec_loader(src, tmp_path):
    ns = {"__name__": "operator_secret_file_loader", "__file__": str(tmp_path / "artifact.py")}
    exec(compile(src.replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"),
                 "<operator_secret_file_loader>", "exec"), ns)
    return ns


def test_adjacent_secret_file_satisfies_operator_binding_without_secret_env(tmp_path, monkeypatch):
    seal = hashlib.sha256(b"secret-file-seal").hexdigest()
    monkeypatch.setenv("NX_SEAL_SHARD", seal)
    src, _blobs, _fallback = generate_hybrid_loader_script(
        dict(_BLANKS), b"", _RAW_KEY.hex(), build_id="secret-file-build",
        licence_bound=True, identity_gate=False, self_check=False,
        section_split=True)
    monkeypatch.delenv("NX_SEAL_SHARD")
    monkeypatch.delenv("NX_TABLE_SHARD", raising=False)
    monkeypatch.delenv("NX_SEAL_SHARD_FILE", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "nx_seal_shard.hex").write_text(seal + "\n", encoding="utf-8")
    ns = _exec_loader(src, tmp_path)
    expected = apply_operator_key_mask(
        derive_effective_key(_RAW_KEY, "secret-file-build"), seal, "")
    assert ns["BLOB_KEY"] == expected


def test_explicit_file_wins_and_symlink_is_not_followed(tmp_path, monkeypatch):
    seal = hashlib.sha256(b"secret-precedence-seal").hexdigest()
    wrong = hashlib.sha256(b"secret-precedence-wrong").hexdigest()
    monkeypatch.setenv("NX_SEAL_SHARD", seal)
    src, _blobs, _fallback = generate_hybrid_loader_script(
        dict(_BLANKS), b"", _RAW_KEY.hex(), build_id="secret-precedence",
        licence_bound=True, identity_gate=False, self_check=False,
        section_split=True)
    monkeypatch.delenv("NX_SEAL_SHARD")
    monkeypatch.chdir(tmp_path)
    explicit = tmp_path / "operator-controlled.hex"
    explicit.write_text(seal, encoding="utf-8")
    (tmp_path / "nx_seal_shard.hex").write_text(wrong, encoding="utf-8")
    monkeypatch.setenv("NX_SEAL_SHARD_FILE", str(explicit))
    ns = _exec_loader(src, tmp_path)
    expected = apply_operator_key_mask(
        derive_effective_key(_RAW_KEY, "secret-precedence"), seal, "")
    assert ns["BLOB_KEY"] == expected

    # A symlinked default file is rejected; with no other file and no env,
    # the shard is absent and the key is only build-id/customer derived.
    monkeypatch.delenv("NX_SEAL_SHARD_FILE")
    explicit.unlink()
    (tmp_path / "nx_seal_shard.hex").unlink()
    target = tmp_path / "target.hex"
    target.write_text(seal, encoding="utf-8")
    os.symlink(target, tmp_path / "nx_seal_shard.hex")
    ns = _exec_loader(src, tmp_path)
    unbound_expected = derive_effective_key(_RAW_KEY, "secret-precedence")
    # Runtime absence means the additional operator mask is not applied at
    # all; decryption consequently fails closed for a build that was sealed
    # with the operator shard.  The important invariant here is that the
    # symlinked file itself is not read as secret material.
    assert ns["BLOB_KEY"] == unbound_expected
    assert ns["_nx_operator_secret"]("NX_SEAL_SHARD", "NX_SEAL_SHARD_FILE", "nx_seal_shard.hex") == ""


def test_legacy_env_remains_compatibility_fallback(tmp_path, monkeypatch):
    seal = hashlib.sha256(b"secret-legacy-seal").hexdigest()
    monkeypatch.setenv("NX_SEAL_SHARD", seal)
    src, _blobs, _fallback = generate_hybrid_loader_script(
        dict(_BLANKS), b"", _RAW_KEY.hex(), build_id="secret-legacy-env",
        licence_bound=True, identity_gate=False, self_check=False,
        section_split=True)
    monkeypatch.chdir(tmp_path)
    ns = _exec_loader(src, tmp_path)
    expected = apply_operator_key_mask(
        derive_effective_key(_RAW_KEY, "secret-legacy-env"), seal, "")
    assert ns["BLOB_KEY"] == expected
