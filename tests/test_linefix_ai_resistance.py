"""LA-480/LA-481: AI benchmark measurement validity.

call_model truncated artifacts to an 8,000-char prefix but scored as
full coverage; the passes list was hard-coded regardless of the build.
Now: whole-artifact line-boundary chunking, manifest-measured passes,
honest unmeasured label.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_chunking_covers_whole_artifact():
    from scripts.evaluation.ai_resistance import _chunk_code
    big = "\n".join("x%d = %d" % (i, i) for i in range(1000)) * 3
    chunks = _chunk_code(big)
    assert len(chunks) > 1, "large artifact not chunked"
    assert sum(len(c) for c in chunks) == len(big), "coverage loss"
    assert "".join(chunks) == big, "content corruption"


def test_small_artifact_single_chunk():
    from scripts.evaluation.ai_resistance import _chunk_code
    assert _chunk_code("x = 1\n") == ["x = 1\n"]


def test_no_hardcoded_pass_list():
    src = open(os.path.join(ROOT, "scripts", "evaluation",
                            "ai_resistance.py"), encoding="utf-8").read()
    assert "attention_poison, decoy_apis, speculation" not in src, \
        "the fabricated pass list must never come back"
    assert "_measure_applied_passes" in src


def test_measurement_honest_when_absent(tmp_path):
    from scripts.evaluation.ai_resistance import _measure_applied_passes
    pay = tmp_path / "art.py"
    pay.write_text("x = 1\n")
    assert "unmeasured" in _measure_applied_passes(pay)


def test_measurement_reads_manifest(tmp_path):
    import json
    from scripts.evaluation.ai_resistance import _measure_applied_passes
    pay = tmp_path / "art.py"
    pay.write_text("x = 1\n")
    (tmp_path / "artefact_manifest.json").write_text(
        json.dumps({"features": {"cfg_mutation": True}}))
    assert "cfg_mutation" in _measure_applied_passes(pay)
