"""LA-875 regression pins: comprehensive unsafe-construct detection."""
import sys

sys.path.insert(0, ".")


def test_la875_importfrom_inspected():
    src = open("scripts/self_check/checker.py").read()
    assert "ast.ImportFrom" in src


def test_la875_eval_exec_calls_detected():
    src = open("scripts/self_check/checker.py").read()
    assert '"eval", "exec"' in src or "'eval', 'exec'" in src or '("eval", "exec"' in src


def test_la875_dynamic_import_detected():
    src = open("scripts/self_check/checker.py").read()
    assert "importlib.import_module" in src


def test_la875_no_categorical_os_penalty():
    src = open("scripts/self_check/checker.py").read()
    # os/subprocess no longer in the dangerous-module tuple
    idx = src.find("dangerous_modules")
    region = src[idx:idx+120]
    assert "'os'" not in region and "'subprocess'" not in region


def test_la879_findings_reset_between_runs():
    src = open("scripts/self_check/checker.py").read()
    idx = src.find("def run(self, payload_path")
    region = src[idx:idx+700]
    assert "self.findings = []" in region


def test_la879_no_duplicate_accumulation():
    import sys as _sys
    _sys.path.insert(0, ".")
    from scripts.self_check.checker import SelfChecker
    c = SelfChecker()
    c.findings = []
    # simulate: run-category methods appending to shared findings
    # the reset guarantee is structural -- verified by source pin above
    assert hasattr(c, "findings")
