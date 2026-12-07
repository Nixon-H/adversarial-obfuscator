"""LA-682 regression pins: repository-wide manipulation-detector scope."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import scripts.manipulation_detector.detector as detector_module  # noqa: E402
from scripts.manipulation_detector.detector import MetricManipulationDetector  # noqa: E402


BAD = "def compute_resistance():\n    return 99.0\n"


def _write(root, rel, text=BAD):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_default_scope_includes_implementation_tests_benchmarks_and_generated(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    for rel in (
        "scripts/tool.py",
        "obfuscator/core_metric.py",
        "tests/test_metric_harness.py",
        "re-bench/tools/bench_metric.py",
        "build/generated_metric.py",
    ):
        _write(repo, rel)
    _write(repo, ".git/hidden.py", BAD)
    _write(repo, "__pycache__/cached.py", BAD)
    monkeypatch.setattr(detector_module, "_ROOT", str(repo))

    report = MetricManipulationDetector().scan_all()
    files = report["findings_per_file"]
    assert report["scan_scope"]["mode"] == "repository_wide"
    for suffix in (
        "scripts/tool.py",
        "obfuscator/core_metric.py",
        "tests/test_metric_harness.py",
        "re-bench/tools/bench_metric.py",
        "build/generated_metric.py",
    ):
        assert any(path.endswith(suffix) for path in files), (suffix, files)
    assert not any(".git" in path or "__pycache__" in path for path in files)
    assert report["scan_stats"]["files_discovered"] == 5
    assert report["scan_stats"]["files_scanned"] == 5


def test_explicit_scan_root_remains_supported_and_reports_scope(tmp_path):
    scan = tmp_path / "scan"
    _write(scan, "nested/custom.py")
    report = MetricManipulationDetector(scripts_dir=str(scan)).scan_all()
    assert report["scan_scope"]["mode"] == "explicit_scan_root"
    assert report["scan_scope"]["scan_root"] == str(scan)
    assert list(report["findings_per_file"]) == [os.path.join("nested", "custom.py")]


def test_oversize_python_is_explicit_unverified_not_clean_surface(tmp_path):
    scan = tmp_path / "scan"
    scan.mkdir()
    target = scan / "huge_generated.py"
    with target.open("wb") as handle:
        handle.truncate(MetricManipulationDetector.MAX_SCAN_FILE_BYTES + 1)

    report = MetricManipulationDetector(scripts_dir=str(scan)).scan_all()
    finding = report["findings_per_file"]["huge_generated.py"][0]
    assert finding["metric_type"] == "unverified_file"
    assert "oversize" in finding["pattern"]
    assert report["scan_stats"]["coverage_complete"] is False
    assert report["scan_stats"]["oversize_files"] == 1
    assert report["scan_stats"]["files_scanned"] == 0


def test_symlinked_python_is_unverified_not_followed(tmp_path):
    scan = tmp_path / "scan"
    outside = tmp_path / "outside.py"
    scan.mkdir()
    outside.write_text(BAD, encoding="utf-8")
    (scan / "linked.py").symlink_to(outside)

    report = MetricManipulationDetector(scripts_dir=str(scan)).scan_all()
    finding = report["findings_per_file"]["linked.py"][0]
    assert finding["metric_type"] == "unverified_file"
    assert report["scan_stats"]["symlink_files"] == 1
