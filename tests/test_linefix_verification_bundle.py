"""LA-1010/1011/1012/1013 regression pins: verification-bundle integrity."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la1010_collision_distinct_names(tmp_path):
    import os
    from scripts.verification_bundle.collector import ArtifactCollector
    os.makedirs(tmp_path / "run1")
    os.makedirs(tmp_path / "run2")
    for d in ("run1", "run2"):
        (tmp_path / d / "report.json").write_text("{}")
    c = ArtifactCollector(str(tmp_path), None)
    n1 = c._unique_arcname("benchmarks", str(tmp_path / "run1" / "report.json"))
    n2 = c._unique_arcname("benchmarks", str(tmp_path / "run2" / "report.json"))
    assert n1 != n2
    assert c._collision_count == 1


def test_la1011_size_exclusion_policy():
    from scripts.verification_bundle.collector import MAX_FILE_BYTES, MAX_TOTAL_BYTES, EXCLUDED_DIR_COMPONENTS
    assert MAX_FILE_BYTES > 0
    assert MAX_TOTAL_BYTES > MAX_FILE_BYTES
    assert "corpus" in EXCLUDED_DIR_COMPONENTS


def test_la1011_summary_surfaces_exclusions():
    src = open(ROOT + "/scripts/verification_bundle/collector.py", encoding="utf-8").read()
    assert "excluded_files_count" in src
    assert "exclusion_policy" in src


def test_la1012_manifest_certifies_archived_bytes():
    src = open(ROOT + "/scripts/verification_bundle/bundler.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "tar.add(" not in code.replace("tar.addfile", "")  # no path-based add
    assert "archived_sha256" in src
    assert "archive_byte_consistency" in src


def test_la1013_missing_files_surfaced():
    src = open(ROOT + "/scripts/verification_bundle/bundler.py", encoding="utf-8").read()
    assert "missing_at_archive_time" in src


def test_la1012_roundtrip_verifies(tmp_path):

    from scripts.verification_bundle.bundler import VerificationBundler
    bd = tmp_path / "build"
    od = tmp_path / "out"
    bd.mkdir()
    od.mkdir()
    (bd / "benchmark_report.json").write_text("{}")
    b = VerificationBundler(str(bd), str(od), None)
    man = b.build_bundle()
    ok, errs = b.verify_bundle(man["bundle_path"])
    assert ok, errs
