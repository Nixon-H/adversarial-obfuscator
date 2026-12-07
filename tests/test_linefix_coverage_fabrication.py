"""LA-370 regression pins: coverage must not fabricate per-function
application from global CLI flags — requested is intent, not evidence."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CM = os.path.join(os.path.dirname(__file__), "..", "scripts", "coverage",
                  "coverage_map.py")


def _fake_ir():
    class FakeBlock:
        instructions = []
        terminator = None

    class FakeFunc:
        def __init__(self, name):
            self.name = name
            self.blocks = [FakeBlock()]

    class FakeIR:
        name = "test"
        functions = [FakeFunc("trivial")]
    return FakeIR()


def _ps_with_rop():
    class Opts:
        rop = True

    class PS:
        opts = Opts()
        function_overrides = {}
        globals = {}
    return PS()


def test_default_is_fail_closed():
    src = open(CM).read()
    assert "fn_cov.protections[pname] = False" in src


def test_requested_is_provenance_only():
    src = open(CM).read()
    assert "requested" in src
    # requested never feeds the applied verdict directly
    assert "protections[pname] = requested" not in src


def test_audit_reproduction_honest_zero():
    from scripts.coverage.coverage_map import generate_coverage_map
    cov = generate_coverage_map(_fake_ir(), _ps_with_rop())
    stats = cov.per_protection_stats.get("ROP", {})
    # the audit reproduction: only opts.rop=True must NOT yield 1.0
    assert stats.get("coverage_ratio") == 0.0
    # but the request is honestly recorded as provenance
    assert cov.functions["trivial"].protection_details["requested"]["ROP"] is True


def test_tracker_evidence_still_counts():
    from scripts.coverage.coverage_map import generate_coverage_map
    from scripts.coverage.pipeline_tracker import PipelineTracker
    tracker = PipelineTracker()
    tracker.record_protection("trivial", "ROP", {"detail": "test"}, evidence={"before": "x", "after": "y"})

    class Opts:
        rop = True

    class PS:
        opts = Opts()
        function_overrides = {}
        globals = {"tracker": tracker}

    cov = generate_coverage_map(_fake_ir(), PS())
    stats = cov.per_protection_stats.get("ROP", {})
    assert stats.get("coverage_ratio") == 1.0  # real evidence -> honest 1.0
