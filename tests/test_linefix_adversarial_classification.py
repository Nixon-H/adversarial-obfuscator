"""LA-307: adversarial benchmark exception classification.

Ordinary rejection is not attacker success; timeout/memory/recursion resource
exhaustion is the vulnerability class being probed.  Controlled target doubles
are injected at construction time for these classification unit tests and are
marked non-authoritative in reports.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _run(exception=None, result="compiled:1", count=2):
    from scripts.adversarial_bench.suite import AdversarialTestSuite
    from scripts.adversarial_bench.generator import AdversarialBenchGenerator
    from scripts.adversarial_bench.targets import AdversarialTargetRunner

    class _Runner(AdversarialTargetRunner):
        def execute(self, test):
            if exception is not None:
                raise exception
            return result

    gen = AdversarialBenchGenerator(seed=42)
    suite = AdversarialTestSuite(target_runner=_Runner())
    suite.load_tests(gen, count=count)
    suite.run_all()
    return suite.generate_report()


def test_timeout_counts_as_vulnerability():
    rep = _run(exception=TimeoutError("hang"), count=2)
    assert rep["vulnerabilities_found"] == 2
    assert rep["evidence_authoritative"] is False


def test_memory_and_recursion_count_as_vulnerability():
    for exc in (MemoryError("exhausted"), RecursionError("recursion blowout")):
        rep = _run(exception=exc, count=1)
        assert rep["vulnerabilities_found"] == 1


def test_clean_rejection_not_vulnerability():
    rep = _run(exception=ValueError("unsupported construct"), count=2)
    assert rep["vulnerabilities_found"] == 0, \
        "clean rejection must not count as vulnerability"
    results = [t["actual_result"] for sd in rep["by_system"].values()
               for t in sd["tests"]]
    assert all(r.startswith("rejected:") for r in results), \
        "the rejection class must stay visible in the report"


def test_successful_processing_not_vulnerability():
    rep = _run(result="compiled:1", count=2)
    assert rep["vulnerabilities_found"] == 0
