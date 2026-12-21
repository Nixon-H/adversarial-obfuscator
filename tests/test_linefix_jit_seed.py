"""LA-273 regression pins: JIT template generation must target real module
functions and must not fall back to a fixed predictable seed for unseeded
builds."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage07_advanced_protection.py")


def test_no_literal_target_or_fixed_seed():
    src = open(STAGE).read()
    assert 'generate_template("target"' not in src
    assert 'config.get("seed", 42)' not in src


def test_seeded_path_stays_deterministic():
    src = open(STAGE).read()
    assert 'config.get("seed") is not None' in src
    assert "hashlib.sha256" in src


def test_unseeded_path_uses_fresh_entropy():
    src = open(STAGE).read()
    # LA-273's invariant is behavioural: no fixed predictable seed for
    # unseeded builds.  The entropy-authority campaign rerouted the fresh
    # draw through build_bytes (which delegates to secrets when unseeded,
    # so the diversity semantics are unchanged), so the bare
    # "token_bytes(32)" literal no longer appears in this file.  Pin the
    # authority routing and the continued absence of any fixed fallback;
    # end-to-end unseeded diversity of authority-backed draws is pinned
    # behaviourally in tests/test_gated_shape_reproducibility.py.
    assert "build_bytes" in src and "stage07.jit-templates" in src
    assert 'config.get("seed", 42)' not in src


def test_real_functions_iterated():
    src = open(STAGE).read()
    assert "for func in module.functions:" in src


def test_pipeline_ir_module_is_reused(tmp_path, monkeypatch):
    """stage_ir_compile already holds the large module in memory; JIT
    generation must not parse/compile it a second time."""
    from irgen.compile import compile_py_to_ir
    from scripts.stages import stage07_advanced_protection as stage07

    module = compile_py_to_ir("def f(x):\n    return x + 1\n")
    monkeypatch.setattr(stage07, "BUILD_DIR", str(tmp_path))
    missing_source = str(tmp_path / "missing.py")
    stage07.stage_jit_generate(missing_source, {"seed": 123}, ir_module=module)
    assert (tmp_path / "template.jit").is_file()
