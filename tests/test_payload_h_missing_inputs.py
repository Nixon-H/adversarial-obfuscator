"""Regression: --package python-dll=/rust-exe= with a missing file must abort.

scripts/stages/stage05_payload_h.py used to guard forwarding with
os.path.exists, so a typo'd or missing path silently dropped the flag and
generate_payload_h embedded a zero-length placeholder -- the build
"succeeded" without the artifact the user explicitly requested.
"""
import argparse
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.stages.stage05_payload_h import stage_generate_payload_h  # noqa: E402


def _opts(**kw):
    base = dict(python_dll=None, rust_exe=None, crypto_binding=False)
    base.update(kw)
    return argparse.Namespace(**base)


def test_missing_python_dll_aborts(tmp_path):
    obf = tmp_path / "obf.py"
    obf.write_text("print('x')\n")
    with pytest.raises(SystemExit, match="zero-length placeholder"):
        stage_generate_payload_h(str(obf), _opts(python_dll=str(tmp_path / "nope.dll")))


def test_missing_rust_exe_aborts(tmp_path):
    obf = tmp_path / "obf.py"
    obf.write_text("print('x')\n")
    with pytest.raises(SystemExit, match="zero-length placeholder"):
        stage_generate_payload_h(str(obf), _opts(rust_exe=str(tmp_path / "nope.exe")))


def test_unset_inputs_do_not_abort(tmp_path, monkeypatch):
    """The default path (no embedding requested) must reach the generator
    unchanged -- abort only fires on explicitly requested inputs."""
    obf = tmp_path / "obf.py"
    obf.write_text("print('x')\n")
    import scripts.stages.stage05_payload_h as mod
    calls = []
    monkeypatch.setattr(mod, "run", lambda cmd, **_kw: calls.append(cmd))
    monkeypatch.setattr(mod.os.path, "exists", lambda p: False)
    stage_generate_payload_h(str(obf), _opts())
    assert calls, "generator must still run when no embedding was requested"
    assert "--python-dll" not in calls[0] and "--rust-exe" not in calls[0]
