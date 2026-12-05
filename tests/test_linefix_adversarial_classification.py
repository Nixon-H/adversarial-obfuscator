"""LA-307: adversarial benchmark misclassified every exception as a vulnerability.

A pipeline that cleanly rejected hostile input scored WORSE than one
that silently accepted it -- inverted measurement.  Only the outcomes
the attacks actually probe for (timeout/hang, memory exhaustion,
recursion blowout) now count as vulnerabilities; clean rejections are
reported with their class for analysis.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _run(probe, count=3):
    from scripts.adversarial_bench.suite import AdversarialTestSuite
    from scripts.adversarial_bench.generator import AdversarialBenchGenerator
    gen = AdversarialBenchGenerator(seed=42)
    suite = AdversarialTestSuite()
    suite.load_tests(gen, count=count)
    suite.run_all(pipeline=probe)
    return suite.generate_report()


def test_timeout_counts_as_vulnerability():
    def hang_probe(src):
        raise TimeoutError("hang")
    rep = _run(hang_probe, count=2)
    assert rep["vulnerabilities_found"] == 2


def test_clean_rejection_not_vulnerability():
    def reject_probe(src):
        raise ValueError("unsupported construct")
    rep = _run(reject_probe, count=2)
    assert rep["vulnerabilities_found"] == 0, \
        "clean rejection must not count as vulnerability"
    results = [t["actual_result"] for sd in rep["by_system"].values()
               for t in sd["tests"]]
    assert all(r.startswith("rejected:") for r in results), \
        "the rejection class must stay visible in the report"


def test_successful_processing_not_vulnerability():
    def ok_probe(src):
        return "compiled:1"
    rep = _run(ok_probe, count=2)
    assert rep["vulnerabilities_found"] == 0
