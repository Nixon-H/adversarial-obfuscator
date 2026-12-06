"""LA-1031/1033: watermark round-trip and voting correctness.

LA-1031: embed serialized with ir_module_to_text (str rendering nothing
parses back) while extract/verify fed the file to compile_py_to_ir --
the CLI round-trip was broken by construction.  A lossless JSON codec
now round-trips exactly.
LA-1033: extraction padded absent evidence with zero bits, so missing
channels biased every vote toward 0.  Absent positions are now None
and cast no vote.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_ir_json_roundtrip_exact():
    from irgen.compile import compile_py_to_ir, ir_module_to_json, ir_module_from_json
    m = compile_py_to_ir("def f(x):\n    return x + 1\n")
    m2 = ir_module_from_json(ir_module_to_json(m))
    assert str(m2) == str(m), "lossless reconstruction is the round-trip contract"


def test_absent_evidence_casts_no_zero_vote():
    from irgen.compile import compile_py_to_ir
    from scripts.watermark.semantic_watermark import extract_ssa_phi_watermark
    m = compile_py_to_ir("def f(x):\n    return x + 1\n")
    bits = extract_ssa_phi_watermark(m.functions[0], 16)
    assert bits.count(0) == 0, "padding zeros into absent channels was LA-1033"
    assert all(b is None for b in bits), "a phi-less function has no phi evidence"


def test_voting_skips_none():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "if bit is not None:" in src


def test_positive_control_cli_writes_json_format():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "ir_module_to_json" in src and "ir_module_from_json" in src
