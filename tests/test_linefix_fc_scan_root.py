"""LA-297 regression pins: the false-confidence scan must audit the
obfuscator codebase, not the payload's parent directory, and must
complete in bounded time."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_false_confidence.py")
DETECTOR = os.path.join(os.path.dirname(__file__), "..", "scripts",
                        "false_confidence", "detector.py")


def test_scan_root_is_codebase():
    src = open(STAGE).read()
    assert "scan_root = _ROOT" in src
    # the payload-derived root must be gone
    assert "scan_root = getattr(args" not in src


def test_generated_trees_pruned():
    src = open(DETECTOR).read()
    assert '"builds"' in src
    assert '"fixtures"' in src


def test_size_cap_present():
    src = open(DETECTOR).read()
    assert "200_000" in src


def test_scan_completes_bounded(tmp_path):
    # the scan of the real codebase must finish in bounded time -- it
    # timed out at 100s+ before the pruning/cap (4.7GB of reads).
    import time
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from scripts.false_confidence.detector import FalseConfidenceDetector
    root = os.path.join(os.path.dirname(__file__), "..")
    t0 = time.time()
    result = FalseConfidenceDetector(root).scan_all()
    elapsed = time.time() - t0
    assert elapsed < 90, f"scan took {elapsed:.0f}s"
    assert result is not None
