"""LA-489/LA-490: tool benches fabricated maximum resistance.

Extractors recorded only file_size so every protection signal was zero,
and the zero branch returned 95% resistance for every artifact -- with
ladders that DECREASED as protection increased.  angr's real path
divided blocks_resolved by itself for a tautological 100%.  Now: real
signal extraction, monotone resistance estimates, honest non-computable
percentages.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OBF = ('exec(compile("".join(chr(ord(c) ^ 0x42) for c in "xyz"), "<s>", "exec"))\n' * 30
       + 'lambda x: x ^ 0x11\n' * 20 + '_nX opaque opaque\n' * 10)


def _artifacts(tmp_path):
    plain = tmp_path / "plain.py"
    plain.write_text("x = 1\nprint(x)\n")
    obf = tmp_path / "obf.py"
    obf.write_text(OBF)
    return str(plain), str(obf)


def test_no_zero_implies_max_resistance():
    for mod in ("angr_bench", "bninja_bench", "ghidra_bench"):
        src = open(os.path.join(ROOT, "scripts", "evaluation",
                                mod + ".py"), encoding="utf-8").read()
        assert "if value <= 0:\n            return 95" not in src, \
            "%s: zero-evidence maximum resistance is back" % mod
        assert "return 5" in src


def test_extraction_produces_real_signals(tmp_path):
    from scripts.evaluation.angr_bench import AngrBenchmark
    plain, obf = _artifacts(tmp_path)
    bench = AngrBenchmark()
    c_plain = bench._extract_complexity(plain)
    c_obf = bench._extract_complexity(obf)
    assert c_obf.get("protected_blocks", 0) > c_plain.get("protected_blocks", 0), \
        "extraction does not differentiate protection"


def test_resistance_monotone_in_protection(tmp_path):
    from scripts.evaluation.angr_bench import AngrBenchmark, AngrSimulator
    plain, obf = _artifacts(tmp_path)
    bench = AngrBenchmark()
    sim = AngrSimulator()
    s_plain = sim.composite_score(sim.simulate(bench._extract_complexity(plain)))
    s_obf = sim.composite_score(sim.simulate(bench._extract_complexity(obf)))
    assert s_obf > s_plain, \
        "protected artifact must score higher resistance (%.1f vs %.1f)" % (s_obf, s_plain)
    assert s_plain < 30, "unprotected artifact must score low, got %.1f" % s_plain


def test_angr_tautology_gone():
    src = open(os.path.join(ROOT, "scripts", "evaluation",
                            "angr_bench.py"), encoding="utf-8").read()
    assert "total_blocks = max(blocks_resolved, 1)" not in src, \
        "the tautological denominator must never come back"
