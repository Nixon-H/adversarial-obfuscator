"""LA-258 regression pins: the IR stage must provide the exact module it
writes so verification consumers are not silently starved or given a
separately compiled IR object."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_build_uses_module_returned_by_ir_stage():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert "ir_module = stage_ir_compile(obfuscated_output, ir_output)" in src


def test_preservation_checks_do_not_replace_pipeline_ir_module():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert not any(
        line.strip() == "ir_module = compile_py_to_ir(source)"
        for line in src.splitlines())
    assert "preservation_ir_module = compile_py_to_ir(source)" in src


def test_ir_stage_returns_the_written_module(tmp_path):
    from irgen.compile import ir_module_to_text
    from scripts.stages.stage03_compile import stage_ir_compile

    source = tmp_path / "in.py"
    output = tmp_path / "out.ir"
    source.write_text("def f(x):\n    return x + 1\nprint(f(2))\n", encoding="utf-8")
    module = stage_ir_compile(str(source), str(output))
    assert module is not None
    assert output.read_text(encoding="utf-8") == ir_module_to_text(module)


def test_ir_stage_matches_cli_output(tmp_path):
    from scripts.stages.stage03_compile import stage_ir_compile

    source = tmp_path / "in.py"
    direct = tmp_path / "direct.ir"
    cli = tmp_path / "cli.ir"
    source.write_text("def f(x):\n    return x + 1\nprint(f(2))\n", encoding="utf-8")
    stage_ir_compile(str(source), str(direct))
    subprocess.run(
        [sys.executable, "-m", "irgen", str(source), "-o", str(cli)],
        check=True, cwd=os.path.join(os.path.dirname(__file__), ".."),
        stdout=subprocess.DEVNULL)
    assert direct.read_text(encoding="utf-8") == cli.read_text(encoding="utf-8")
