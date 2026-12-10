"""Regression pins: interactive operator commands must reach the console.

2026-12-10 defect: enable_log_redirect() armed unconditionally after a
successful parse, dup2()ing stdout/stderr into build.log for EVERY command.
Build diagnostics need that; interactive operator commands do not -- their
entire output is the point.  `pipeline init` printed the SYSTEM CHECK panel
(UI writes through the saved console fd) then swallowed the wizard banner,
prompts and state report; `pipeline version` lost the version line itself.
The wizard -- the operator's single onboarding entry point -- was unusable
through its documented invocation path.  The redirect now arms only for
build-class commands (build/obfuscate/build-farm).
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(*argv):
    return subprocess.run(
        [sys.executable, '-m', 'obfuscator.core.pipeline', *argv],
        capture_output=True, text=True, cwd=str(ROOT),
        stdin=subprocess.DEVNULL, timeout=60)


def test_version_output_reaches_console():
    r = _run('version')
    out = r.stdout + r.stderr
    assert 'pipeline.py' in out or 'shadow' in out.lower(), (
        "version output swallowed by the log redirect")


def test_init_wizard_output_reaches_console():
    r = _run('init')
    out = r.stdout + r.stderr
    assert 'obfuscator init' in out, (
        "wizard banner swallowed by the log redirect")
    assert 'non-interactive mode' in out or 'SYSTEM CHECK' not in out, (
        "wizard never ran past the dependency panel")


def test_init_wizard_does_not_write_build_log_for_nonbuild(tmp_path):
    """A non-build invocation must not arm build diagnostics at all."""
    import os
    subprocess.run(
        [sys.executable, '-m', 'obfuscator.core.pipeline', 'init'],
        capture_output=True, text=True, cwd=str(tmp_path),
        stdin=subprocess.DEVNULL, timeout=60,
        env={**os.environ, 'PYTHONPATH': str(ROOT)})
    assert not (tmp_path / 'build.log').exists(), (
        "init armed the build log redirect in the working directory")
