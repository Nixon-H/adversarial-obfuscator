"""LA-847: executable integrity baseline is cryptographic SHA-256.

CRC32 is a linear checksum -- an attacker patching the binary can
compensate bytes to preserve it.  The mutable unauthenticated sidecar
is honestly labeled as corruption/non-adaptive-tamper detection, not
a standalone security boundary.
"""
import hashlib
import json
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_sha256_baseline_emitted(tmp_path):
    from scripts.runtime_config import write_config
    binary = tmp_path / "bin"
    binary.write_bytes(b"\x7fELF" + b"\x00" * 64)
    write_config(str(binary), str(tmp_path))
    cfg = json.loads((tmp_path / "runtime_config.json").read_text())
    assert cfg["integrity_expected_sha256"] == hashlib.sha256(
        binary.read_bytes()).hexdigest(), "the security baseline must be cryptographic"


def test_boundary_honestly_labeled(tmp_path):
    from scripts.runtime_config import write_config
    binary = tmp_path / "bin"
    binary.write_bytes(b"\x7fELF" + b"\x00" * 64)
    write_config(str(binary), str(tmp_path))
    cfg = json.loads((tmp_path / "runtime_config.json").read_text())
    assert cfg.get("baseline_security_model") == "mutable-unauthenticated-sidecar", \
        "a mutable unauthenticated sidecar is not a standalone boundary -- LA-847"


def test_crc32_no_longer_the_only_baseline():
    src = open(ROOT + "/scripts/runtime_config.py", encoding="utf-8").read()
    assert "integrity_expected_sha256" in src
    rust = open(ROOT + "/runtime/src/integrity.rs", encoding="utf-8").read()
    assert "verify_text_section_sha256" in rust, \
        "the runtime must verify the cryptographic baseline"
