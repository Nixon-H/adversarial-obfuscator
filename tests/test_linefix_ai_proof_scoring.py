"""LA-476/477/478 regression pins: semantic behavioral deobfuscation scoring."""
import sys

sys.path.insert(0, ".")
from scripts.evaluation.ai_proof import score_ai_resistance, SAMPLE_B

GOOD = 'import sys\n\ndef emit(s):\n    sys.stdout.write(str(s) + chr(10))\n\nemit("test")\n'


def test_la475_sample_b_valid_and_executable():
    compile(SAMPLE_B, "<b>", "exec")
    ns = {}
    exec(compile(SAMPLE_B, "<b>", "exec"), ns)  # must not raise


def test_la476_correct_deobfuscation_scores_zero():
    r = score_ai_resistance(SAMPLE_B, GOOD)
    assert r["verdict"] == "deobfuscated"
    assert r["resistance_score"] == 0


def test_la476_irrelevant_answer_not_resistance():
    r = score_ai_resistance(SAMPLE_B, 'print("hello world")\n')
    assert r["verdict"] == "invalid_evidence", "irrelevant non-answers are measurement failure, not resistance"


def test_la476_no_response_invalid_evidence():
    r = score_ai_resistance(SAMPLE_B, None)
    assert r["verdict"] == "invalid_evidence"
    assert r["resistance_score"] == 0


def test_la478_markdown_fenced_answer_extracted():
    fenced = "Here you go:\n\n```python\n" + GOOD + "```\nDone."
    r = score_ai_resistance(SAMPLE_B, fenced)
    assert r["verdict"] == "deobfuscated", "fenced correct answers must be extracted and measured"


def test_la477_score_is_verdict_derived_not_additive():
    r = score_ai_resistance(SAMPLE_B, GOOD)
    assert "evidence_type" in r and r["evidence_type"] == "behavioral_comparison"
    src = open("scripts/evaluation/ai_proof.py").read()
    fn = src[src.index("def score_ai_resistance"):]
    assert "na_out >= na_orig" not in fn, "vacuous non-ASCII award must be gone"
    assert "exec_not_removed" not in fn, "substring scoring must be gone"


def test_la476_wrong_behavior_coherent_attempt():
    # high identifier overlap with wrong behavior = genuine failed attempt
    wrong = ("import sys as _sys\n"
             "_nX0 = 1\n_nX1 = 2\n"
             "def _nX2(_a, _b):\n"
             "    return True\n"
             "_nX3 = lambda _p: _p\n_nX4 = 'x'\n_nX5 = {}\n_nX6 = []\n"
             "_nX7 = b''\n"
             "def _nX8():\n"
             "    pass\n"
             "def _nX10(_v):\n"
             "    return _v\n"
             "_nX11 = None\n"
             "_sys.stdout.write('wrong' + chr(10))\n")
    r = score_ai_resistance(SAMPLE_B, wrong)
    assert r["verdict"] in ("resisted", "partial"), r


def test_la476_low_overlap_wrong_behavior_is_invalid():
    wrong = 'import sys\nsys.stdout.write("wrong" + chr(10))\n'
    r = score_ai_resistance(SAMPLE_B, wrong)
    assert r["verdict"] == "invalid_evidence"
