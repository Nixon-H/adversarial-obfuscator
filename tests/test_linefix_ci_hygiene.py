"""LA-349/352/353 regression pins: CI helper portability and cwd independence."""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---- LA-349: requirements_without default output is the runtime tempdir ----

def test_la349_default_output_not_hardcoded_tmp():
    src = open(os.path.join(ROOT, "scripts/ci/requirements_without.py"),
               encoding="utf-8").read()
    assert 'os.path.join("/tmp"' not in src, "hard-coded /tmp default is back"
    assert "tempfile.gettempdir()" in src


def test_la349_output_lands_in_tmpdir_when_unset(monkeypatch, tmp_path):
    # Execute the real script with TMPDIR pointing at a scratch dir: the
    # default output path must follow the runtime-selected tempdir.
    env = dict(os.environ)
    env["TMPDIR"] = str(tmp_path)
    # Python caches the tempdir per-process, so use a fresh interpreter.
    out = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts/ci/requirements_without.py"),
         "numpy"],
        capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode == 0, out.stderr
    expected = tmp_path / "requirements-no-numpy.txt"
    assert expected.exists(), (
        f"default output must land in the TMPDIR-selected tempdir; stdout: {out.stdout}")
    content = expected.read_text(encoding="utf-8")
    assert "numpy==" not in content


# ---- LA-352: placeholder scan is anchored at ROOT, fails closed when empty ----

def test_la352_scan_sources_anchored_at_root():
    src = open(os.path.join(ROOT, "scripts/ci/build_on_platform.py"),
               encoding="utf-8").read()
    assert 'open(os.path.join(ROOT, _src)' in src, (
        "placeholder scan must read ROOT-anchored sources, not cwd-relative")


def test_la352_empty_prefix_set_fails_closed():
    src = open(os.path.join(ROOT, "scripts/ci/build_on_platform.py"),
               encoding="utf-8").read()
    assert "if not _prefixes:" in src
    # And the scan is non-vacuous TODAY: the real templates still carry
    # underscored placeholder prefixes, so the guard is live.
    import re
    prefixes = set()
    for s in ("obfuscator/core/sources.py", "obfuscator/core/pipeline.py"):
        for n in re.findall(r"\{([A-Z][A-Z0-9_]{2,})\}",
                            open(os.path.join(ROOT, s), encoding="utf-8").read()):
            if "_" in n:
                prefixes.add(n.split("_")[0])
    assert len(prefixes) > 10, "scan must be non-vacuous on the real tree"


# ---- LA-353: e2e workspace has no machine-specific baked-in root ----

def test_la353_no_hardcoded_tmp_root():
    src = open(os.path.join(ROOT, "scripts/ci/e2e_protected_app.py"),
               encoding="utf-8").read()
    assert "/home/nixon/absmax-tmp" not in src, (
        "operator-specific temp path is baked into the e2e test again")
    assert 'tempfile.mkdtemp(prefix="e2e-protected-")' in src
