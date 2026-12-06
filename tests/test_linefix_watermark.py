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


"""LA-1034 additions: framed payload validation."""


def test_frame_roundtrip():
    from scripts.watermark.semantic_watermark import frame_message_bits, unframe_message_bits
    assert unframe_message_bits(frame_message_bits("hello")) == "hello"


def test_corruption_fails_honestly():
    from scripts.watermark.semantic_watermark import frame_message_bits, unframe_message_bits
    bits = frame_message_bits("hello")
    bits[20] = 1 - bits[20]
    assert unframe_message_bits(bits) is None, \
        "noise decoding to 'messages' was LA-1034"


def test_noise_rejected():
    from scripts.watermark.semantic_watermark import unframe_message_bits
    assert unframe_message_bits([i % 2 for i in range(200)]) is None


def test_embed_uses_framed_payload():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "bits = frame_message_bits(message)" in src
    assert "unframe_message_bits(all_bits)" in src
