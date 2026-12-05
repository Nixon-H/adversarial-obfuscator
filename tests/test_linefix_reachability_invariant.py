"""LA-620: feature-reachability invariant checks real stage_* exports.

The pre-fix searched scripts/stages/__init__.py for retired 'phase_*'
names AND skipped every line containing 'import'/'from' -- but exports
live exactly in those lines, so the invariant found zero functions and
vacuously passed while checking nothing.  Call detection also missed
assigned/conditional call sites.  Now: real export extraction, regex
call detection, vacuous-pass forbidden.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_exports_actually_extracted():
    from scripts.invariant_engine.engine import SecurityInvariantEngine
    eng = SecurityInvariantEngine(ROOT)
    r = eng._check_no_feature_unreachable()
    assert r.checks_performed > 50, \
        "an invariant checking zero exports is vacuous -- that was LA-620"


def test_vacuous_pass_forbidden():
    src = open(ROOT + "/scripts/invariant_engine/engine.py", encoding="utf-8").read()
    assert "vacuous pass is forbidden" in src
    assert "not exported_stages" in src


def test_call_detection_handles_assignments():
    src = open(ROOT + "/scripts/invariant_engine/engine.py", encoding="utf-8").read()
    assert 're.findall(r"\\b(stage_\\w+)\\s*\\(", build_text)' in src or \
           "re.findall" in src and "build_text" in src, \
        "call detection must scan beyond line-initial positions"


def test_unreachable_stage_detected(tmp_path):
    """Negative control: an exported-but-uncalled stage must violate."""
    import os
    stages = tmp_path / "scripts" / "stages"
    stages.mkdir(parents=True)
    (stages / "__init__.py").write_text(
        "from .stage01_x import stage_reachable\nfrom .stage02_y import stage_orphan\n")
    (tmp_path / "scripts" / "build.py").write_text(
        "def main():\n    result = stage_reachable(opts)\n")
    from scripts.invariant_engine.engine import SecurityInvariantEngine
    eng = SecurityInvariantEngine(str(tmp_path))
    r = eng._check_no_feature_unreachable()
    assert not r.passed
    assert any("stage_orphan" in v.description for v in r.violations)
    assert not any("stage_reachable" in v.description for v in r.violations)
