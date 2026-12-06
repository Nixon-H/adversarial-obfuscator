"""Regression pins for irgen/fragmentation CLI input handling (LA-020):
the documented IR-file input must actually parse serialized Nixon IR,
not feed it to the Python-source compiler."""

import os
import subprocess
import sys

from irgen.compile import compile_py_to_ir, ir_module_to_json

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run_cli(path, *extra):
    env = dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    return subprocess.run(
        [sys.executable, "-m", "irgen.fragmentation", "analyze", path,
         "--function", "f"] + list(extra),
        capture_output=True, text=True, env=env, cwd=REPO, timeout=120)


def test_cli_parses_serialized_ir_json(tmp_path):
    mod = compile_py_to_ir("def f(x):\n    return x + 1\n", "f")
    irf = tmp_path / "mod.ir.json"
    irf.write_text(ir_module_to_json(mod))
    proc = _run_cli(str(irf))
    assert proc.returncode == 0, proc.stderr[-500:]
    assert "frag_f_0" in proc.stdout


def test_cli_still_compiles_python_source(tmp_path):
    pyf = tmp_path / "mod.py"
    pyf.write_text("def f(x):\n    return x + 1\n")
    proc = _run_cli(str(pyf))
    assert proc.returncode == 0, proc.stderr[-500:]
    assert "frag_f_0" in proc.stdout
