"""LA-482/483/484 regression pins."""
import os
import sys

sys.path.insert(0, ".")
from scripts.evaluation.ai_resistance import _redact_for_provider, score_ai_resistance
from scripts.evaluation.ai_proof import SAMPLE_B


def test_la483_known_secrets_redacted():
    os.environ["NX_LICENCE_KEY"] = "pin-licence-material-abcdef99"
    try:
        tainted = 'k = "pin-licence-material-abcdef99"\n'
        out = _redact_for_provider(tainted)
        assert "pin-licence-material-abcdef99" not in out
        assert "<redacted-benchmark-secret>" in out
    finally:
        del os.environ["NX_LICENCE_KEY"]


def test_la483_clean_text_identity():
    assert _redact_for_provider("x = 1\n") == "x = 1\n"


def test_la483_operator_warning_present():
    src = open("scripts/evaluation/ai_resistance.py").read()
    assert "remote AI endpoint" in src, "operator disclosure warning must exist"
    fn = src[src.index("def call_model"):]
    fn = fn[:fn.index("\ndef ", 10) if "\ndef " in fn[10:] else len(fn)]
    assert "_redact_for_provider" in fn, "redaction must be wired at the provider boundary"


def test_la482_scoring_is_semantic():
    good = 'import sys\nsys.stdout.write("test" + chr(10))\n'
    r = score_ai_resistance(SAMPLE_B, good)
    assert r["verdict"] == "deobfuscated"
    assert r.get("evidence_type") == "behavioral_comparison"


def test_la482_irrelevant_not_resistance():
    r = score_ai_resistance(SAMPLE_B, 'print("irrelevant")\n')
    assert r["verdict"] == "invalid_evidence"


def test_la484_single_analysis_text_impl():
    src = open("scripts/evaluation/ai_resistance.py").read()
    assert src.count("def _is_analysis_text") == 1
