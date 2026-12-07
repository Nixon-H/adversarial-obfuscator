"""LA-1574 pins: remote-bundle subprocess coverage is invocation-cwd independent."""

import ast
import json
import os
import time
from pathlib import Path

from tests.test_remote_exec import ROOT, SECRET
from obfuscator.remote_exec import SECRET_ENV, sign_request, split_module, write_remote_bundle

_SOURCE = (
    "from obfuscator.remote_exec import remote\n\n"
    "@remote\n"
    "def add_tax(amount, rate=0.2):\n"
    "    return amount * (1 + rate)\n"
)


def _bundle_and_request(tmp_path):
    _client, functions = split_module(_SOURCE)
    bundle = tmp_path / "bundle.py"
    write_remote_bundle(functions, str(bundle))
    request = {
        "version": 1,
        "function": "add_tax",
        "args": [100],
        "kwargs": {"rate": 0.5},
        "nonce": "pythonpath-pin",
        "timestamp": time.time(),
    }
    request["signature"] = sign_request(
        SECRET, "add_tax", [100], "pythonpath-pin",
        request["timestamp"], request["kwargs"])
    return bundle, request


def test_repo_root_pythonpath_works_from_unrelated_cwd(tmp_path, monkeypatch):
    """Positive and negative controls for the defect direction."""
    import subprocess
    import sys

    bundle, request = _bundle_and_request(tmp_path)
    elsewhere = tmp_path / "not-the-repository"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    correct = dict(os.environ, PYTHONPATH=ROOT, **{SECRET_ENV: SECRET.hex()})
    passed = subprocess.run(
        [sys.executable, str(bundle)], input=json.dumps(request),
        capture_output=True, text=True, env=correct, timeout=10)
    # LA-1573: the signed envelope is expected; verify shape then content
    _frame = json.loads(passed.stdout)
    assert len(_frame.get("response_signature", "")) == 64, passed.stderr
    assert {k: v for k, v in _frame.items()
            if k not in ("response_signature", "response_nonce")} == {"result": 150.0}, passed.stderr

    regression_shape = dict(
        os.environ, PYTHONPATH=os.getcwd(), **{SECRET_ENV: SECRET.hex()})
    failed = subprocess.run(
        [sys.executable, str(bundle)], input=json.dumps(request),
        capture_output=True, text=True, env=regression_shape, timeout=10)
    assert failed.returncode != 0
    assert "No module named 'obfuscator'" in failed.stderr


def test_bundle_test_uses_file_derived_root_not_process_cwd():
    """AST pin on the live test body; comments and prose cannot fool it."""
    tree = ast.parse(Path("tests/test_remote_exec.py").read_text(encoding="utf-8"))
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "test_bundle_main_invokes_impl_with_kwargs"
    ]
    assert len(functions) == 1
    body = functions[0]
    assert not any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "os"
        and node.func.attr == "getcwd"
        for node in ast.walk(body)
    ), "bundle test regressed to invocation-directory PYTHONPATH"
    assert any(
        isinstance(node, ast.Call)
        and any(isinstance(keyword, ast.keyword)
                and keyword.arg == "PYTHONPATH"
                and isinstance(keyword.value, ast.Name)
                and keyword.value.id == "ROOT"
                for keyword in node.keywords)
        for node in ast.walk(body)
        if isinstance(node, ast.Call)
    ), "bundle test no longer passes the file-derived repository ROOT"
