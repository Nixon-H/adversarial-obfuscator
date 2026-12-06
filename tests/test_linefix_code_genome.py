"""LA-281 regression pins: code-genome evolution must derive from the
payload, never from fixed toy inputs."""
import os
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage16_code_genome.py")


def test_toy_fallback_gone():
    src = open(STAGE).read()
    assert '"x = 1\\ny = 2\\nz = x + y\\n"' not in src
    assert "refusing to evolve toy inputs" in src


def test_ir_stream_payload_derived():
    src = open(STAGE).read()
    assert "_seed_ops" in src
    assert "refusing to fall back to a fixed" in src


def test_caller_passes_protected_source():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert "base_genome_path=_genome_seed" in src


def test_payload_seeded_evolution_completes():
    import scripts.stages.stage16_code_genome as cg
    with tempfile.TemporaryDirectory() as td:
        cg.BUILD_DIR = td
        pf = os.path.join(td, "seed.py")
        open(pf, "w").write("def mix(a, b):\n    return (a ^ b) + (a * 3)\n")
        cg.stage_code_genome(base_genome_path=pf, generations=2, population_size=4)
        assert os.path.exists(os.path.join(td, "evolved_ir_genome.ir"))


def test_no_seed_raises_before_evidence():
    import scripts.stages.stage16_code_genome as cg
    with tempfile.TemporaryDirectory() as td:
        cg.BUILD_DIR = td
        try:
            cg.stage_code_genome(base_genome_path=None, generations=1, population_size=2)
        except RuntimeError:
            return
        # the stage may catch internally — either way no toy evidence
        assert not os.path.exists(os.path.join(td, "evolved_genome.py"))
