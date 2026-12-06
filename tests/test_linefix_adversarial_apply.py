"""LA-277 regression pins: the adversarial evolution loop must apply the
evolved configuration to the artifact — write-only history is theatre."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_stage_returns_evolved_config():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage09_adversarial.py")).read()
    assert "return evolved_config" in src


def test_driver_applies_evolved_flags():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert "_evolved" in src
    assert "extra_options=dict(_evo_flags)" in src
    assert "atomic_write(obfuscated_output, _out)" in src


def test_application_validates_output_parses():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    region = src.split("_evo_flags", 1)[-1][:900]
    assert "_evo_ast.parse(_out)" in region


def test_failed_application_is_error_not_silent():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert 'log("ERROR", f"Evolved config application failed' in src


def test_application_path_behavioral():
    # the exact machinery the driver uses must produce valid differing output
    from obfuscator.core.pipeline import build_pipeline
    src = "def compute(n):\n    return n * 7 + 3\n"
    out = build_pipeline(src, extra_options={"opaque_predicates": True})
    import ast
    ast.parse(out)
    assert out != src
