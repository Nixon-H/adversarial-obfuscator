"""LA-505/506 regression pins: real objdump analysis, honest composite."""
import subprocess
import sys

sys.path.insert(0, ".")
from scripts.evaluation.multi_tool import MultiToolEvaluator


def test_la505_objdump_branch_invokes_objdump():
    src = open("scripts/evaluation/multi_tool.py").read()
    # find the objdump elif branch and verify it does not call readelf
    i = src.index("elif self._objdump_available:")
    branch = src[i:i + 300]
    assert "_run_objdump" in branch
    assert "_run_readelf" not in branch


def test_la505_objdump_runner_exists_and_measures(tmp_path):
    src_c = tmp_path / "t.c"
    src_c.write_text("int main(){return 0;}\n")
    exe = tmp_path / "t"
    r = subprocess.run(["gcc", str(src_c), "-o", str(exe)], capture_output=True)
    if r.returncode != 0:
        import pytest
        pytest.skip("gcc unavailable")
    res = MultiToolEvaluator()._run_objdump(str(exe))
    assert res.get("evidence_type") == "measured_disassembly"
    assert res["instructions_disassembled"] > 0
    assert res["functions_identified"] > 0


def test_la506_composite_honestly_labeled():
    src = open("scripts/evaluation/multi_tool.py").read()
    assert "heterogeneous_heuristic" in src
    assert "never a measurement" in src or "NOT measurements of shared dimensions" in src
