"""LA-051 regression pins: multi-index GEPs must emit comma-separated
indices — the space-joined form is invalid LLVM."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _gep_instr(indices):
    return {
        "opcode": "gep", "type": "i32", "ptr": "%base", "ptr_type": "ptr",
        "indices": indices, "result": "%r",
    }


def test_multi_index_gep_comma_separated():
    from llvmgen.lower import _emit_instruction
    out = _emit_instruction(_gep_instr(["i32 0", "i32 1"]))
    assert "i32 0, i32 1" in out
    assert "i32 0 i32 1" not in out


def test_single_index_gep_unchanged():
    from llvmgen.lower import _emit_instruction
    out = _emit_instruction(_gep_instr(["i32 0"]))
    assert "getelementptr i32, ptr %base, i32 0" in out


def test_three_index_gep():
    from llvmgen.lower import _emit_instruction
    out = _emit_instruction(_gep_instr(["i32 0", "i32 2", "i32 1"]))
    assert "i32 0, i32 2, i32 1" in out
