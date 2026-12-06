"""LA-1087: selfcheck bypass probes must not leak temp artifact/licence copies.

Both probes created tempdirs, copied the protected artifact and the licence
into them, and never cleaned up -- sensitive material persisted after the
probe exited.  Every tempdir is now removed in a finally immediately after
its run completes, and cleanup failure is loud.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BYPASS1 = os.path.join(ROOT, "pydeobsbench", "selfcheck_bypass.py")
BYPASS2 = os.path.join(ROOT, "pydeobsbench", "selfcheck_bypass2.py")


def _leftovers(tmpdir):
    return [e for e in os.listdir(tmpdir)
            if e.startswith(("sc-", "bypass-"))]


def _run_probe(script, artifact, licence, tmpdir):
    env = dict(os.environ, TMPDIR=str(tmpdir), NIXON_LOG_REDIRECT="0")
    return subprocess.run(
        [sys.executable, script, str(artifact), str(licence)],
        capture_output=True, text=True, timeout=120, env=env)


def _write_inputs(tmp_path):
    art = tmp_path / "art.py"
    # minimal stand-in artifact: prints a payload marker and exits
    art.write_text("print('AUDIT control ran')\n", encoding="utf-8")
    lic = tmp_path / "acme.licence"
    lic.write_text("SENSITIVE-LICENCE-MATERIAL", encoding="utf-8")
    return art, lic


def test_bypass2_leaves_no_tempdirs(tmp_path):
    art, lic = _write_inputs(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    proc = _run_probe(BYPASS2, art, lic, scratch)
    assert proc.returncode == 0, proc.stderr[-400:]
    assert not _leftovers(scratch), \
        "bypass2 leaked sensitive probe dirs: %s" % _leftovers(scratch)


def test_bypass1_leaves_no_tempdirs(tmp_path):
    art, lic = _write_inputs(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    proc = _run_probe(BYPASS1, art, lic, scratch)
    assert proc.returncode == 0, proc.stderr[-400:]
    assert not _leftovers(scratch), \
        "bypass1 leaked sensitive probe dirs: %s" % _leftovers(scratch)


def test_no_licence_bytes_survive_in_scratch(tmp_path):
    art, lic = _write_inputs(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    for script in (BYPASS1, BYPASS2):
        _run_probe(script, art, lic, scratch)
    for dirpath, _dirs, files in os.walk(scratch):
        for f in files:
            data = open(os.path.join(dirpath, f), "rb").read()
            assert b"SENSITIVE-LICENCE-MATERIAL" not in data, \
                "licence material persisted after probe exit"
