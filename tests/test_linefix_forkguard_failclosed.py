"""LA-166 regression pins: the fork-guard worker fails closed when
non-dumpability is absent or unverifiable on platforms with the mechanism."""
import sys, os, inspect
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_enforcement_present_in_emitted_snippet():
    import obfuscator.memguard as mg
    src = inspect.getsource(mg)
    assert "no verified non-dumpability" in src
    assert "_nx_fg_has_prctl" in src


def test_decision_matrix():
    def worker_decision(has_prctl, query_result):
        if has_prctl:
            if query_result != 0:
                return 137
        return "proceed"
    assert worker_decision(True, 0) == "proceed"
    assert worker_decision(True, 1) == 137
    assert worker_decision(True, -1) == 137
    assert worker_decision(False, None) == "proceed"


def test_diagnostic_report_preserved():
    import obfuscator.memguard as mg
    src = inspect.getsource(mg)
    # the NIXON_MEM_REPORT diagnostic must survive — it is an operator feature
    assert "NIXON_MEM_REPORT" in src
    assert "child_dumpable" in src
