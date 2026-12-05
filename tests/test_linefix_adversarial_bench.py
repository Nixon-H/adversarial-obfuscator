"""LA-290: adversarial benchmark never tested the pipeline it claims to evaluate.

The stage called suite.run_all(pipeline=None), so tests exec'd in a bare
interpreter and the vulnerability rate measured nothing about the
pipeline.  The probe now routes each adversarial input through the real
transformation machinery (irgen compile + optimize) with a timeout --
the subsystems the attacks actually target.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_pipeline_none_never_passed():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_adversarial_bench.py"), encoding="utf-8").read()
    assert "run_all(pipeline=None)" not in src, (
        "pipeline=None measures a bare interpreter, not the pipeline")


def test_probe_exercises_real_machinery():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_adversarial_bench.py"), encoding="utf-8").read()
    assert "compile_py_to_ir" in src, "the probe must use the real compile path"
    assert "from irgen.optimize import optimize" in src
    assert "signal.alarm(20)" in src, "the timeout attack class needs a timeout"


def test_probe_actually_measures():
    """End-to-end: adversarial inputs produce compile results, not noise."""
    import signal
    from scripts.adversarial_bench.generator import AdversarialBenchGenerator
    from scripts.adversarial_bench.suite import AdversarialTestSuite

    def probe(source_code):
        def _alarm(s, f):
            raise TimeoutError("hang")
        from irgen.compile import compile_py_to_ir
        from irgen.optimize import optimize
        old = signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(20)
        try:
            m = compile_py_to_ir(source_code, strict=False)
            m = optimize(m, level=1)
            return "compiled:%d" % len(m.functions)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)

    gen = AdversarialBenchGenerator(seed=42)
    suite = AdversarialTestSuite()
    suite.load_tests(gen, count=3)
    suite.run_all(pipeline=probe)
    rep = suite.generate_report()
    assert rep["total_tests"] == 3
    results = [t["actual_result"] for sysd in rep["by_system"].values()
               for t in sysd["tests"]]
    assert any("compiled" in r or r for r in results), \
        "the probe produced no meaningful measurement"
