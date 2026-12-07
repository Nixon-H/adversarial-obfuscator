"""LA-1539 pins: matrix attestations bind distinct platform outputs."""

import ast
import hashlib
from pathlib import Path

from obfuscator.runner_attest import SCHEMA, verify


def _attestation(artifact_name, artifact_sha):
    return {
        "schema": SCHEMA,
        "payload_sha256": "a" * 64,
        "c_sha256": "b" * 64,
        "artifacts": {artifact_name: artifact_sha},
        "runner": {"python": "3.x", "os": "test"},
    }


def test_verify_accepts_correct_distinct_platform_artifact_hashes():
    linux = hashlib.sha256(b"linux-blob").hexdigest()
    windows = hashlib.sha256(b"windows-blob").hexdigest()
    ok_linux = verify(
        _attestation("payload.so", linux), "a" * 64,
        downloaded=[("payload.so", linux)])
    ok_windows = verify(
        _attestation("payload.pyd", windows), "a" * 64,
        downloaded=[("payload.pyd", windows)])
    assert ok_linux["ok"] is True, ok_linux
    assert ok_windows["ok"] is True, ok_windows


def test_verify_rejects_cross_platform_hash_copy_or_swap():
    linux = hashlib.sha256(b"linux-blob").hexdigest()
    windows = hashlib.sha256(b"windows-blob").hexdigest()
    copied = verify(
        _attestation("payload.pyd", linux), "a" * 64,
        downloaded=[("payload.pyd", windows)])
    assert copied["ok"] is False
    assert any("does not match" in problem for problem in copied["problems"])


def test_matrix_fixture_carries_distinct_output_hashes():
    tree = ast.parse(Path("tests/test_build_farm_network.py").read_text(encoding="utf-8"))
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name == "test_download_artifacts_preserves_each_matrix_runner_attestation"]
    assert len(functions) == 1
    text = ast.get_source_segment(
        Path("tests/test_build_farm_network.py").read_text(encoding="utf-8"), functions[0])
    assert "linux_sha" in text and "windows_sha" in text
    assert '"artifacts": {"payload.so": linux_sha}' in text
    assert '"artifacts": {"payload.pyd": windows_sha}' in text
