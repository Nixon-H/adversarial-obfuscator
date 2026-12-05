"""LA-272: IR watermark "embedding" never read or modified the IR.

The advanced-protection watermark stage called generate_watermark() and
wrote watermark_meta.json, but never opened the IR module -- builds
produced metadata for a watermark absent from the artefact.  The fix
wires the existing round-trip infrastructure (load_ir / embed_watermark /
ir_module_to_text) so the bits are genuinely topology-spliced into the
control flow, and refuses to write metadata when there is nothing to
embed into.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_stage_reads_and_rewrites_the_ir():
    src = open(os.path.join(
        ROOT, "scripts", "stages", "stage07_advanced_protection.py"),
        encoding="utf-8").read()
    i = src.index("def stage_watermark_embedding")
    body = src[i:src.index("\ndef ", i + 10)]
    assert "load_ir" in body, "the stage must parse the IR module"
    assert "embed_watermark" in body, "the stage must embed into the IR"
    assert "ir_module_to_text" in body, "the stage must serialise back"
    assert 'open(ir_module, "w"' in body, "the IR file must be rewritten"


def test_metadata_is_never_written_for_an_absent_watermark():
    src = open(os.path.join(
        ROOT, "scripts", "stages", "stage07_advanced_protection.py"),
        encoding="utf-8").read()
    i = src.index("def stage_watermark_embedding")
    body = src[i:src.index("\ndef ", i + 10)]
    meta_write = body.index("watermark_meta.json")
    guard = body.index('if wm_markers == 0')
    assert guard < meta_write, (
        "the zero-marker refusal must precede the metadata write")
    assert "refusing to write metadata" in body


def test_embedding_actually_lands_in_the_ir(tmp_path):
    """End-to-end: compile a real payload, run the stage, count blocks."""
    pytest.importorskip("irgen.compile")
    from irgen.compile import compile_py_to_ir, ir_module_to_text
    src = "def f(x):\n    if x > 3:\n        return x * 2\n    return x + 1\nprint(f(5))\n"
    module = compile_py_to_ir(src)
    ir_path = tmp_path / "program.ir"
    ir_path.write_text(ir_module_to_text(module))
    before = ir_path.read_text().count("_wm_")
    assert before == 0

    from scripts.stages.stage07_advanced_protection import (
        stage_watermark_embedding)
    stage_watermark_embedding(str(ir_path), {"build_seed": "pin-seed"})
    after = ir_path.read_text()
    assert after.count("_wm_") > 0, (
        "no watermark blocks in the IR after the stage: the phantom is back")

    from irgen.watermark import load_ir
    from irgen.compile import ir_module_to_text as to_text
    roundtrip = to_text(load_ir(str(ir_path)))
    assert roundtrip.count("_wm_") == after.count("_wm_"), (
        "the embedded IR must survive the load/serialise round-trip")


def test_missing_ir_file_fails_closed(tmp_path):
    from scripts.stages.stage07_advanced_protection import (
        stage_watermark_embedding)
    with pytest.raises(RuntimeError, match="absent watermark"):
        stage_watermark_embedding(
            str(tmp_path / "does-not-exist.ir"), {"build_seed": "pin-seed"})
