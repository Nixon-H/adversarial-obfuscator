"""LA-523 regression pins: single-read multi-pattern scanning."""
import sys

sys.path.insert(0, ".")
from scripts.false_confidence.detector import FalseConfidenceDetector, KNOWN_PATTERNS


def test_la523_scan_all_matches_per_pattern(tmp_path):
    f = tmp_path / "v.py"
    f.write_text("def check():\n    return True  # placeholder\ndef empty():\n    pass\n# TODO fix\n")
    r = FalseConfidenceDetector(str(tmp_path)).scan_all()
    d2 = FalseConfidenceDetector(str(tmp_path))
    per = sum(len(d2.scan_for_pattern(p)) for p in KNOWN_PATTERNS)
    assert r.total_count == per, "scan_all must produce identical results to per-pattern scans"


def test_la523_single_read_per_file(tmp_path):
    f = tmp_path / "v.py"
    f.write_text("def empty():\n    pass\n")
    import builtins
    orig_open = builtins.open
    count = [0]

    def counting_open(*a, **k):
        try:
            if str(a[0]).endswith(".py") and "pytest" not in str(a[0]):
                count[0] += 1
        except (IndexError, TypeError):
            pass
        return orig_open(*a, **k)

    d = FalseConfidenceDetector(str(tmp_path))
    builtins.open = counting_open
    try:
        d.scan_all()
    finally:
        builtins.open = orig_open
    # pre-fix: every file was reread once per pattern (27x); now one read
    assert count[0] <= 2, f"file must be read once per scan, not per pattern (got {count[0]})"


def test_la523_detection_positive_control(tmp_path):
    f = tmp_path / "v.py"
    f.write_text("def empty():\n    pass\n")
    r = FalseConfidenceDetector(str(tmp_path)).scan_all()
    assert r.total_count >= 1
