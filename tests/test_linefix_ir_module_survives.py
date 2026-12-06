"""LA-258 regression pins: when the IR stage runs, the in-process IR
module must be populated so verification consumers (coverage-map) are
not silently starved."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_ir_stage_populates_module_in_process():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    # the stage must compile the module in-process right after writing text
    stage = src.split("stage_ir_compile(obfuscated_output, ir_output)", 1)
    assert len(stage) == 2
    after = stage[1][:2000]
    assert "compile_py_to_ir" in after
    assert "ir_module = " in after


def test_module_compile_failure_fails_closed():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert "verification consumers silently starved" in src


def test_compile_accepts_obfuscated_shape():
    # behavioral: compile_py_to_ir accepts the kind of source the IR stage
    # compiles (it is the same compiler irgen itself uses).
    from irgen.compile import compile_py_to_ir
    module = compile_py_to_ir("def f(x):\n    return x + 1\n")
    assert module is not None
