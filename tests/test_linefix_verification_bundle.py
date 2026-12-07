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


def test_la1011_entries_carry_sensitivity_classification(tmp_path):
    """External-auditor bundles must distinguish public source from sensitive-shaped evidence."""
    from scripts.verification_bundle.collector import ArtifactCollector, sensitivity_classification
    assert sensitivity_classification("repo/scripts/build.py", "source") == "public-source"
    assert sensitivity_classification("run/runtime.licence", "proof") == "restricted-credential-shaped"
    assert sensitivity_classification("run/benchmark.json", "benchmark") == "operational-evidence"

    (tmp_path / "proofs").mkdir()
    (tmp_path / "proofs" / "credential-report.json").write_text("{}")
    collector = ArtifactCollector(str(tmp_path), None)
    summary = collector.collect_all()
    proofs = summary["proofs_list"]
    assert proofs and proofs[0]["sensitivity"] == "restricted-credential-shaped"
    assert summary["sensitivity_counts"]["restricted-credential-shaped"] == 1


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


def test_la1013_vanished_file_is_counted_and_valid_control_is_archived(tmp_path, monkeypatch):
    """LA-1013 execution control: disappearance after manifest inputs are
    prepared is surfaced as a count discrepancy, while an intact file still
    archives and verifies.  The pre-fix `continue` made both outcomes look
    like a smaller clean bundle."""
    import hashlib
    import tarfile
    from scripts.verification_bundle.bundler import VerificationBundler

    build_dir = tmp_path / "build"
    output_dir = tmp_path / "out"
    build_dir.mkdir()
    output_dir.mkdir()
    present = build_dir / "present.json"
    present.write_bytes(b"{}")
    missing = build_dir / "missing.json"
    present_digest = hashlib.sha256(b"{}").hexdigest()

    entries = [
        {
            "local_path": str(present),
            "archive_rel": "benchmarks/present.json",
            "sha256": present_digest,
            "size_bytes": 2,
            "category": "benchmark",
        },
        {
            "local_path": str(missing),
            "archive_rel": "benchmarks/missing.json",
            "sha256": "0" * 64,
            "size_bytes": 2,
            "category": "benchmark",
        },
    ]
    bundler = VerificationBundler(str(build_dir), str(output_dir), None)

    def prepared_inputs():
        return {"entries": entries, "total_entries": 2, "build_evidence_entries": 1}

    monkeypatch.setattr(bundler.collector, "collect_all", prepared_inputs)
    manifest = bundler.build_bundle()

    assert manifest["missing_at_archive_time"] == [str(missing)]
    assert manifest["archived_file_count"] == 1
    assert manifest["total_files"] == 2
    with tarfile.open(manifest["bundle_path"], "r:gz") as archive:
        names = set(archive.getnames())
    assert "benchmarks/present.json" in names
    assert "benchmarks/missing.json" not in names
    ok, errors = bundler.verify_bundle(manifest["bundle_path"])
    assert ok, errors
