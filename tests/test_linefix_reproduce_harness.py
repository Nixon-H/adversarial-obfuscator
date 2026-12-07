"""LA-939 regression pins: reproduction harness tempdir hygiene."""
import sys

sys.path.insert(0, ".")
import scripts.transfer.reproduce as rep


def test_la939_cleanup_removes_workdirs():
    td = rep._mkdtemp()
    import os
    assert os.path.isdir(td)
    rep._cleanup_workdirs()
    assert not os.path.exists(td)
    assert len(rep._WORKDIRS) == 0


def test_la939_no_bare_mkdtemp_in_probes():
    src = open("scripts/transfer/reproduce.py").read()
    # bare tempfile.mkdtemp( call sites must not exist outside the helper
    # ignore comment/prose lines; only real code lines may call it
    code_lines = [ln for ln in src.splitlines()
                  if not ln.lstrip().startswith("#")]
    body = "\n".join(code_lines).replace("td = _tf.mkdtemp(prefix=prefix)", "")
    assert "tempfile.mkdtemp(" not in body


def test_la939_atexit_registered():
    src = open("scripts/transfer/reproduce.py").read()
    assert "_atexit.register(_cleanup_workdirs)" in src
