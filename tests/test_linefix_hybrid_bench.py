"""LA-321 regression pins: hybrid benchmark overall success must be the
sequential product of phase probabilities, not retries of the easiest phase."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

HB = os.path.join(os.path.dirname(__file__), "..", "scripts", "benchmark",
                  "hybrid_bench.py")


def test_no_max_retry_formula():
    src = open(HB).read()
    assert "(1.0 - max_success) ** 2" not in src
    assert "max_success = max(stage_successes)" not in src


def test_sequential_product():
    src = open(HB).read()
    assert "overall_success *= s" in src


def test_sequential_semantics_behavioral():
    from scripts.benchmark.hybrid_bench import HybridBenchmark
    r = HybridBenchmark().estimate({})
    # empty-metrics product of the documented phase bases:
    # 0.85 * 0.70 * 0.90 * 0.75 ~= 0.4016 -- not the old inflated 0.99
    assert 0.35 < r["success_probability"] < 0.45
    # and it must never exceed any single phase probability
    phase_ps = [p["success_probability"] for p in r["phases"].values()]
    assert r["success_probability"] <= min(phase_ps) + 1e-9
