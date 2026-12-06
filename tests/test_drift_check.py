"""
test_drift_check.py

Tests for Audit Drift Detection (Feature 186).

Test coverage:
- Positive tests verify source hashing, report inventory, drift detection, staleness scoring
- Negative tests verify no false drift, non-py files ignored, baseline checks
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.drift.detector import (
    DriftDetector,
    detect_drift,
    record_baseline,
)


def _make_file(path: str, content: str | bytes) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(content, bytes) else "w"
    with open(path, mode) as f:
        f.write(content)  # type: ignore[arg-type]
    return path


# =========================================================================
# Source Hashing Tests
# =========================================================================

class TestHashSourceFiles:
    """
    TestHashSourceFiles
    
    Positive test cases for hashsourcefiles.
    """
    def test_hashes_all_py_files(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "a.py"), "x = 1")
        _make_file(os.path.join(scripts_dir, "b.py"), "y = 2")
        _make_file(os.path.join(scripts_dir, "data.txt"), "not scanned")
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        snapshot = detector.hash_source_files()
        py_keys = [k for k in snapshot if k.endswith(".py")]
        assert len(py_keys) == 2
        assert "data.txt" not in " ".join(snapshot.keys())

    def test_hash_is_sha256_prefix(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "a.py"), "content")
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        snapshot = detector.hash_source_files()
        for info in snapshot.values():
            h = info["hash"]
            assert len(h) == 64
            assert all(c in "0123456789abcdef" for c in h)

    def test_empty_scripts_dir(self, tmpdir):
        detector = DriftDetector(root_dir=tmpdir)
        snapshot = detector.hash_source_files()
        assert snapshot == {}


# =========================================================================
# Report Inventory Tests
# =========================================================================

class TestInventoryReports:
    """
    TestInventoryReports
    
    Positive test cases for inventoryreports.
    """
    def test_inventories_json_files(self, tmpdir):
        build_dir = os.path.join(tmpdir, "build")
        os.makedirs(build_dir)
        _make_file(os.path.join(build_dir, "report.json"), json.dumps({"a": 1}))
        _make_file(os.path.join(build_dir, "note.md"), "# notes")
        _make_file(os.path.join(build_dir, "binary.bin"), b"binary")
        detector = DriftDetector(root_dir=tmpdir)
        detector.build_dir = build_dir
        inventory = detector.inventory_reports()
        assert len(inventory) == 2
        names = {r["file"] for r in inventory}
        assert "report.json" in names
        assert "note.md" in names
        assert "binary.bin" not in names

    def test_no_build_dir(self, tmpdir):
        detector = DriftDetector(root_dir=tmpdir)
        detector.build_dir = os.path.join(tmpdir, "nonexistent")
        inventory = detector.inventory_reports()
        assert inventory == []


# =========================================================================
# Drift Detection Tests
# =========================================================================

class TestDetectDrift:
    """
    TestDetectDrift
    
    Positive test cases for detectdrift.
    """
    def test_no_baseline_means_detection_impossible_not_fake_drift(self, tmpdir):
        # The old vacuous contract: every file always "drifted" because no
        # per-file report ever existed. The honest contract: without a
        # recorded baseline, detection is impossible — empty verdicts and
        # baseline_present False, never fabricated drift.
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "feature.py"), "def f():\n    pass\n")
        build_dir = os.path.join(tmpdir, "build")
        os.makedirs(build_dir)
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        drifted = detector.detect_drift()
        assert drifted == []
        assert detector.baseline_present is False

    def test_file_absent_from_baseline_is_never_audited(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        build_dir = os.path.join(tmpdir, "build")
        os.makedirs(build_dir)
        # Baseline records an empty tree; the file appears after the audit
        # and is therefore unaudited.
        record_baseline(root_dir=tmpdir, build_dir=build_dir)
        _make_file(os.path.join(scripts_dir, "feature.py"), "def f():\n    pass\n")
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        drifted = detector.detect_drift()
        assert any(d["status"] == "never_audited" and "feature" in d["source_file"] for d in drifted)

    def test_matching_baseline_hash_means_no_drift(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "feature.py"), "def f():\n    pass\n")
        build_dir = os.path.join(tmpdir, "build")
        record_baseline(root_dir=tmpdir, build_dir=build_dir)
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        drifted = detector.detect_drift()
        assert not [d for d in drifted if "feature" in str(d["source_file"])]

    def test_changed_content_is_drifted_since_baseline(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        fpath = os.path.join(scripts_dir, "feature.py")
        _make_file(fpath, "def f():\n    pass\n")
        build_dir = os.path.join(tmpdir, "build")
        record_baseline(root_dir=tmpdir, build_dir=build_dir)
        _make_file(fpath, "def f():\n    return 1  # changed after audit\n")
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        drifted = detector.detect_drift()
        hits = [d for d in drifted if "feature" in str(d["source_file"])]
        assert len(hits) == 1
        assert hits[0]["status"] == "drifted_since_baseline"
        assert hits[0]["baseline_hash"] != hits[0]["current_hash"]

    def test_deleted_file_is_reported(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        fpath = os.path.join(scripts_dir, "gone.py")
        _make_file(fpath, "x = 1")
        build_dir = os.path.join(tmpdir, "build")
        record_baseline(root_dir=tmpdir, build_dir=build_dir)
        os.unlink(fpath)
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        drifted = detector.detect_drift()
        assert any(d["status"] == "deleted_since_audit" and "gone" in d["source_file"] for d in drifted)

    def test_drift_status_contains_info(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "m.py"), "m = 1")
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = os.path.join(tmpdir, "build")
        os.makedirs(detector.build_dir)
        detector.hash_source_files()
        detector.inventory_reports()
        drifted = detector.detect_drift()
        assert all("status" in d for d in drifted)
        assert all("current_hash" in d for d in drifted)


# =========================================================================
# Staleness Score Tests
# =========================================================================

class TestStalenessScore:
    """
    TestStalenessScore
    
    Positive test cases for stalenessscore.
    """
    def test_no_baseline_scores_zero_honestly(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "a.py"), "x = 1")
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = os.path.join(tmpdir, "build")
        os.makedirs(detector.build_dir)
        detector.hash_source_files()
        detector.detect_drift()
        assert detector.compute_staleness_score() == 0.0

    def test_full_match_scores_100(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "a.py"), "x = 1")
        build_dir = os.path.join(tmpdir, "build")
        record_baseline(root_dir=tmpdir, build_dir=build_dir)
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        detector.detect_drift()
        assert detector.compute_staleness_score() == 100.0

    def test_score_reduced_in_proportion_to_drift(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        fpath = os.path.join(scripts_dir, "a.py")
        _make_file(fpath, "x = 1")
        _make_file(os.path.join(scripts_dir, "b.py"), "y = 2")
        build_dir = os.path.join(tmpdir, "build")
        record_baseline(root_dir=tmpdir, build_dir=build_dir)
        _make_file(fpath, "x = 2  # drifted")
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        detector.detect_drift()
        score = detector.compute_staleness_score()
        assert 0.0 < score < 100.0


# =========================================================================
# Top-Level Function Tests
# =========================================================================
# Top-Level Function Tests
# =========================================================================

class TestTopLevelFunction:
    """
    TestTopLevelFunction
    
    Positive test cases for toplevelfunction.
    """
    def test_detect_audit_drift_returns_dict(self):
        result = detect_drift()
        assert isinstance(result, dict)
        for key in ("source_snapshot", "drifted_files", "staleness_score", "total_source_files", "total_drifted", "baseline_present", "drifted_since_baseline", "never_audited", "deleted_since_audit"):
            assert key in result

    def test_drift_with_empty_dirs(self, tmpdir):
        result = detect_drift(root_dir=tmpdir)
        assert result["total_source_files"] == 0
        assert result["staleness_score"] >= 0


# =========================================================================
# Negative Tests
# =========================================================================

class TestNegativeCases:
    """
    TestNegativeCases
    
    Negative test cases — exercises error handling and edge cases for negativecases.
    """
    def test_record_then_unchanged_tree_produces_zero_drift(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "a.py"), "a = 1")
        _make_file(os.path.join(scripts_dir, "b.py"), "b = 2")
        build_dir = os.path.join(tmpdir, "build")
        record_baseline(root_dir=tmpdir, build_dir=build_dir)
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        drifted = detector.detect_drift()
        assert drifted == []

    def test_per_file_report_files_do_not_substitute_for_baseline(self, tmpdir):
        # The old contract treated report-file existence as evidence. It is
        # not: only the hash baseline matters. Planting matching reports must
        # not suppress never_audited verdicts.
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "a.py"), "a = 1")
        build_dir = os.path.join(tmpdir, "build")
        os.makedirs(build_dir)
        record_baseline(root_dir=tmpdir, build_dir=build_dir)
        # new file appears after baseline; plant a fake report for it
        npath = os.path.join(scripts_dir, "new.py")
        _make_file(npath, "n = 1")
        with open(os.path.join(build_dir, "scripts_new_report.json"), "w") as f:
            json.dump({"hash": "anything"}, f)
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        detector.build_dir = build_dir
        detector.hash_source_files()
        detector.inventory_reports()
        drifted = detector.detect_drift()
        assert any(d["status"] == "never_audited" and "new" in d["source_file"] for d in drifted)

    def test_non_py_files_not_hashed(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        _make_file(os.path.join(scripts_dir, "readme.md"), "# docs")
        detector = DriftDetector(root_dir=tmpdir)
        detector.scripts_dir = scripts_dir
        snapshot = detector.hash_source_files()
        assert len(snapshot) == 0

    def test_baseline_check_negative(self, tmpdir):
        build_dir = os.path.join(tmpdir, "build")
        os.makedirs(build_dir)
        _make_file(os.path.join(build_dir, "report.json"), json.dumps({"value": 42}))
        detector = DriftDetector(root_dir=tmpdir)
        detector.build_dir = build_dir
        inventory = detector.inventory_reports()
        assert not inventory[0]["has_source_hashes"]

    def test_baseline_check_positive(self, tmpdir):
        build_dir = os.path.join(tmpdir, "build")
        os.makedirs(build_dir)
        # LA-461: "abc"/"def" are not hash material -- the old loose
        # substring check this test pinned marked any prose mentioning
        # hash/source as hash-bearing.  A hash-bearing report contains
        # actual SHA-256 digests.
        _make_file(os.path.join(build_dir, "report.json"),
                   json.dumps({"source_hash": "ab" * 32, "sha256": "cd" * 32}))
        detector = DriftDetector(root_dir=tmpdir)
        detector.build_dir = build_dir
        inventory = detector.inventory_reports()
        assert inventory[0]["has_source_hashes"]
