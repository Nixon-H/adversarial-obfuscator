"""LA-337: benchmark-integrity verifier never compared against a baseline.

Every run created a fresh verifier and called the detectors with no
previous state, so all results were "baseline_set" forever -- no file
content or environment was ever compared.  The baseline now persists:
first run establishes (honest label), later runs genuinely compare.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _mkroot(tmp_path):
    tdir = tmp_path / "tests"
    tdir.mkdir()
    (tdir / "bench_alpha.py").write_text("x = 1\n")
    return tdir


def test_first_run_establishes_then_compares(tmp_path):
    from scripts.benchmark_integrity.integrity import verify_benchmark_integrity
    _mkroot(tmp_path)
    r1 = verify_benchmark_integrity(benchmark_dir=str(tmp_path))
    assert r1["baseline_state"] == "established"
    r2 = verify_benchmark_integrity(benchmark_dir=str(tmp_path))
    assert r2["baseline_state"] == "compared"
    assert {e["status"] for e in r2["tamper_detection"]} == {"intact"}


def test_tampering_detected_against_baseline(tmp_path):
    from scripts.benchmark_integrity.integrity import verify_benchmark_integrity
    tdir = _mkroot(tmp_path)
    verify_benchmark_integrity(benchmark_dir=str(tmp_path))
    (tdir / "bench_alpha.py").write_text("x = 2  # tampered\n")
    r = verify_benchmark_integrity(benchmark_dir=str(tmp_path))
    assert "tampered" in {e["status"] for e in r["tamper_detection"]}, \
        "modified bench file not detected"


def test_added_and_removed_detected(tmp_path):
    from scripts.benchmark_integrity.integrity import verify_benchmark_integrity
    tdir = _mkroot(tmp_path)
    verify_benchmark_integrity(benchmark_dir=str(tmp_path))
    (tdir / "bench_new.py").write_text("y = 1\n")
    r = verify_benchmark_integrity(benchmark_dir=str(tmp_path))
    assert "added" in {e["status"] for e in r["tamper_detection"]}
    (tdir / "bench_alpha.py").unlink()
    r = verify_benchmark_integrity(benchmark_dir=str(tmp_path))
    assert "removed" in {e["status"] for e in r["tamper_detection"]}
