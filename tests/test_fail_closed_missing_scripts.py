"""Regression: missing in-repo security scripts must abort, not SKIP.

stage_encrypt_binary and stage_runtime_manifest only run when their output
was requested (the default).  Both used to log SKIP and return when the
in-repo script was missing, so a broken checkout shipped an unencrypted
artifact -- or no runtime manifest -- while the build reported success.
"""
import argparse
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_encrypt_missing_script_aborts(monkeypatch, tmp_path):
    from scripts.stages import stage04_encrypt as mod
    monkeypatch.setattr(mod.os.path, "exists", lambda p: False)
    with pytest.raises(SystemExit, match="unencrypted artifact"):
        mod.stage_encrypt_binary(str(tmp_path / "in.o"), str(tmp_path / "out.enc"))


def test_encrypt_present_script_runs(monkeypatch, tmp_path):
    """The fail-closed branch must not disturb the normal path."""
    from scripts.stages import stage04_encrypt as mod
    real_exists = os.path.exists
    monkeypatch.setattr(mod.os.path, "exists",
                        lambda p: True if p.endswith("encrypt.py") else real_exists(p))
    calls = []
    monkeypatch.setattr(mod, "run", lambda cmd: calls.append(cmd))
    inp = tmp_path / "in.o"
    inp.write_bytes(b"\x00")
    mod.stage_encrypt_binary(str(inp), str(tmp_path / "out.enc"))
    assert calls and calls[0][:3] == [sys.executable, "-m", "encrypt"]


def test_manifest_missing_script_aborts(monkeypatch, tmp_path):
    from scripts.stages import stage05_payload_h as mod
    monkeypatch.setattr(mod.os.path, "exists", lambda p: False)
    with pytest.raises(SystemExit, match="runtime manifest"):
        mod.stage_runtime_manifest(str(tmp_path / "manifest.json"))
