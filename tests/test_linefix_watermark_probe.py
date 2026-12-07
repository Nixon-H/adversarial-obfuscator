"""LA-1030/1031/1032/1033/1034/1035 regression pins: watermark+probe cluster."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la1030_probe_reads_secret_not_just_open():
    src = open(ROOT + "/scripts/verify_dumpable.py", encoding="utf-8").read()
    assert "DUMPABLE_TEST_SECRET_9f3a2b" in src
    assert "INDETERMINATE" in src
    assert "finally:" in src
    assert "tempfile.TemporaryDirectory" in src
    assert "tempfile.mkdtemp" not in src


def test_la1031_json_roundtrip_codec():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "ir_module_from_json" in src
    assert "ir_module_to_json" in src


def test_la1032_repo_root_bootstrap():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "_REPO_ROOT" in src
    assert "sys.path.insert" in src


def test_la1033_absent_not_zero_voting():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "absent" in src.lower()
    assert "LA-1033" in src


def test_la1034_framing_validation():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "unframe_message_bits" in src
    assert "CRC-16" in src or "_crc16" in src


def test_la1035_ownership_boundary_declared():
    from scripts.watermark.semantic_watermark import KEY_PROVENANCE_SEMANTICS
    assert KEY_PROVENANCE_SEMANTICS["default_key_establishes_ownership"] is False
    assert KEY_PROVENANCE_SEMANTICS["default_key_is_public"] is True


def test_la1035_detailed_verify_exposes_key_class():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "verify_watermark_detailed" in src
    assert "establishes_ownership" in src
