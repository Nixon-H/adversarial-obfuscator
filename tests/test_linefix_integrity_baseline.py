"""LA-337 regression pins: benchmark-integrity verification must compare
against a persistent baseline — added files carry a score penalty."""
import os
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

INT = os.path.join(os.path.dirname(__file__), "..", "scripts",
                   "benchmark_integrity", "integrity.py")


def test_baseline_persistence():
    src = open(INT).read()
    assert ".integrity_baseline.json" in src
    assert "first_run" in src


def test_added_penalized_shape():
    src = open(INT).read()
    assert 'score -= added * 15.0' in src


def test_end_to_end_comparison():
    from scripts.benchmark_integrity.integrity import verify_benchmark_integrity
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "tests"))
    with open(os.path.join(d, "tests", "bench_a.py"), "w") as fh:
        fh.write("x = 1")
    r1 = verify_benchmark_integrity(d)
    assert any(t["status"] == "baseline_set" for t in r1["tamper_detection"])
    # tamper + inject
    with open(os.path.join(d, "tests", "bench_a.py"), "w") as fh:
        fh.write("x = 2")
    with open(os.path.join(d, "tests", "bench_evil.py"), "w") as fh:
        fh.write("evil = 1")
    r2 = verify_benchmark_integrity(d)
    statuses = {t["status"] for t in r2["tamper_detection"]}
    assert "tampered" in statuses
    assert "added" in statuses
    assert r2["integrity_score"] < 100.0


def test_clean_second_run_no_penalty():
    from scripts.benchmark_integrity.integrity import verify_benchmark_integrity
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "tests"))
    with open(os.path.join(d, "tests", "bench_a.py"), "w") as fh:
        fh.write("x = 1")
    verify_benchmark_integrity(d)
    r2 = verify_benchmark_integrity(d)
    assert r2["integrity_score"] == 100.0
