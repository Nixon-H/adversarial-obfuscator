"""LA-461/462 regression pins."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.drift.detector import DriftDetector, record_baseline  # noqa: E402


def _detector(tmp_path):
    build = tmp_path / "build"
    build.mkdir(exist_ok=True)
    return DriftDetector(root_dir=str(tmp_path), build_dir=str(build)), build


def _seed_source(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")


# ---- LA-461 ----

def test_inventory_walks_nested_dirs(tmp_path):
    det, build = _detector(tmp_path)
    nested = build / "reports" / "deep"
    nested.mkdir(parents=True)
    digest = "a" * 64
    (nested / "r.json").write_text(json.dumps({"hash": digest}))
    inv = det.inventory_reports()
    assert any("deep" in entry["file"] or "deep" in entry["path"]
               for entry in inv)


def test_prose_hash_not_marked_hash_bearing(tmp_path):
    det, build = _detector(tmp_path)
    (build / "notes.md").write_text(
        "this report discusses the hash of the source tree in prose")
    inv = det.inventory_reports()
    assert inv and inv[0]["has_source_hashes"] is False


def test_real_digest_marked_hash_bearing(tmp_path):
    det, build = _detector(tmp_path)
    (build / "real.json").write_text(json.dumps({"sha256": "ab" * 32}))
    inv = det.inventory_reports()
    assert inv[0]["has_source_hashes"] is True


# ---- LA-462 ----

def test_v2_baseline_roundtrip(tmp_path):
    _seed_source(tmp_path)
    build = tmp_path / "build"
    manifest = record_baseline(root_dir=str(tmp_path),
                               build_dir=str(build))
    assert manifest["version"] == 2
    assert "files_digest" in manifest
    det, _ = _detector(tmp_path)
    loaded = det.load_baseline()
    assert loaded is not None


def test_unknown_version_rejected(tmp_path):
    det, build = _detector(tmp_path)
    (build / "audit_baseline.json").write_text(json.dumps({
        "version": 99,
        "files": {"a.py": {"hash": "ab" * 32, "size": 1}},
    }))
    assert det.load_baseline() is None


def test_tampered_files_digest_rejected(tmp_path):
    _seed_source(tmp_path)
    build = tmp_path / "build"
    record_baseline(root_dir=str(tmp_path), build_dir=str(build))
    path = build / "audit_baseline.json"
    manifest = json.loads(path.read_text())
    # piecemeal edit: change one hash without updating the digest
    first = sorted(manifest["files"])[0]
    manifest["files"][first]["hash"] = "0" * 64
    path.write_text(json.dumps(manifest))
    det, _ = _detector(tmp_path)
    assert det.load_baseline() is None


def test_missing_version_rejected(tmp_path):
    det, build = _detector(tmp_path)
    (build / "audit_baseline.json").write_text(json.dumps({
        "files": {"a.py": {"hash": "ab" * 32, "size": 1}},
    }))
    assert det.load_baseline() is None


def test_empty_files_accepted_but_malformed_entries_rejected(tmp_path):
    det, build = _detector(tmp_path)
    # empty tree baseline is legitimate (files appearing later are
    # unaudited, never invisible)
    (build / "audit_baseline.json").write_text(json.dumps({
        "version": 1, "files": {}}))
    assert det.load_baseline() is not None
    # malformed entries are rejected
    (build / "audit_baseline.json").write_text(json.dumps({
        "version": 1, "files": {"a.py": {"hash": "zz" * 32, "size": 1}}}))
    assert det.load_baseline() is None
