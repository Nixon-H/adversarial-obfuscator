"""LA-491/492/493 regression pins: honest tool-bench evidence, semantic deobf scoring."""
import sys

sys.path.insert(0, ".")
from scripts.evaluation.bninja_bench import BinaryNinjaBenchmark
from scripts.evaluation.ghidra_bench import GhidraBenchmark
from scripts.evaluation.deobf_models import score_deobfuscation
from scripts.evaluation.ai_proof import SAMPLE_B


def test_la492_absent_tool_labeled_simulation(tmp_path):
    art = tmp_path / "a.py"
    art.write_text("x = 1\n")
    for cls in (BinaryNinjaBenchmark, GhidraBenchmark):
        r = cls().run(str(art))
        if r["tool"] == "simulator":
            assert r.get("evidence_type") == "simulated_projection"
            assert "simulation_boundary" in r
        else:
            # real tool present: outcome must carry explicit evidence typing
            assert "evidence_type" in r


def test_la492_no_silent_exception_fallback():
    for mod in ("scripts/evaluation/bninja_bench.py", "scripts/evaluation/ghidra_bench.py"):
        src = open(mod).read()
        assert "except Exception:\n                pass" not in src, \
            "swallowed exceptions must not fall through to simulation"
        assert "invalid_evidence" in src, "real-tool failure must surface as invalid evidence"


def test_la491_no_stdout_word_counting():
    for mod in ("scripts/evaluation/bninja_bench.py", "scripts/evaluation/ghidra_bench.py"):
        src = open(mod).read()
        assert "output.count(" not in src, "stdout vocabulary counting must be gone"
        assert "measured_recovery" in src, "real path must require structured recovery evidence"


def test_la491_missing_script_fails_honestly(tmp_path):
    # analysis scripts are absent from the repo: real path must be invalid evidence
    art = tmp_path / "a.py"
    art.write_text("x = 1\n")
    bn = BinaryNinjaBenchmark()
    if bn._bn_available:
        r = bn._run_bn_real(str(art))
        assert r.get("evidence_type") == "invalid_evidence"


def test_la493_faithful_deobfuscation_outscores_wrong():
    good = 'import sys\nsys.stdout.write("test" + chr(10))\n'
    faithful = score_deobfuscation(SAMPLE_B, good)
    wrong = score_deobfuscation(SAMPLE_B, "print(1)\n")
    assert faithful["score"] > wrong["score"], \
        "faithful deobfuscation must outscore a semantically wrong program"
    assert faithful["verdict"] == "deobfuscated"
    assert wrong["verdict"] == "invalid_evidence"


def test_la493_evidence_type_honest():
    good = 'import sys\nsys.stdout.write("test" + chr(10))\n'
    r = score_deobfuscation(SAMPLE_B, good)
    assert r.get("evidence_type") == "behavioral_comparison"
