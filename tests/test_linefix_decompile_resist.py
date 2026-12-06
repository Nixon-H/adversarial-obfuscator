"""LA-325 regression pins: decompilation-resistance must not reward
untested or unparsable artifacts."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

AI = os.path.join(os.path.dirname(__file__), "..", "scripts", "benchmark",
                  "ai_eval.py")


def test_unparsable_not_perfect():
    src = open(AI).read()
    assert '"invalid": True' in src
    # the old return shape is gone
    assert 'return {"score": 1.0, "constructs"' not in src


def test_baseline_only_when_tested():
    src = open(AI).read()
    assert "decompiler_tested" in src
    # the unconditional baseline shape is gone -- baseline requires the
    # decompiler to have actually run and failed
    assert "elif not decompiler_available:" in src


def test_unparsable_behavioral():
    from scripts.benchmark.ai_eval import measure_decompilation_resistance
    r = measure_decompilation_resistance("def broken(:")
    assert r["score"] == 0.0
    assert r.get("invalid") is True


def test_valid_source_behavioral():
    from scripts.benchmark.ai_eval import measure_decompilation_resistance
    r = measure_decompilation_resistance("x = 1")
    # a plain artifact either decompiles (score 0) or scores only from
    # measured constructs -- never the fabricated full credit
    assert 0.0 <= r["score"] < 1.0
    assert "decompiler_tested" in r
