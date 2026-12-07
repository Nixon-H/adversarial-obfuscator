"""LA-1014/1015 regression pins: verification-diversity honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la1014_no_fabricated_five():
    src = open(ROOT + "/scripts/verification_diversity/diversity.py", encoding="utf-8").read()
    assert '"adversarial_inputs_tested": 5' not in src
    assert "_scan_adversarial_test_evidence" in src


def test_la1014_formal_honestly_not_formal():
    from scripts.verification_diversity.diversity import VerificationDiversityAnalyzer
    fm = VerificationDiversityAnalyzer().formal_verify()
    assert all(f.get("is_formal_verification") is False for f in fm)
    assert all("measurement_semantics" in f for f in fm)


def test_la1014_adversarial_real_evidence():
    from scripts.verification_diversity.diversity import VerificationDiversityAnalyzer
    adv = VerificationDiversityAnalyzer().adversarial_verify()
    assert all("measurement_basis" in f for f in adv)
    assert all(isinstance(f["adversarial_inputs_tested"], int) for f in adv)


def test_la1015_shared_key_namespace():
    from scripts.verification_diversity.diversity import VerificationDiversityAnalyzer
    res = VerificationDiversityAnalyzer().run_all()
    keysets = []
    for strat, rows in res["per_strategy_results"].items():
        keysets.append(set(r["module"] for r in rows))
    if len(keysets) >= 2:
        inter = keysets[0]
        for ks in keysets[1:]:
            inter &= ks
        assert len(inter) > 0


def test_la1016_no_arbitrary_score():
    src = open(ROOT + "/scripts/verification_diversity/diversity.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "len(self.disagreements) * 15" not in code
    assert "breadth_measurements" in src


def test_la1016_breadth_semantics_declared():
    from scripts.verification_diversity.diversity import VerificationDiversityAnalyzer
    res = VerificationDiversityAnalyzer().run_all()
    bm = res["breadth_measurements"]
    assert "measurement_semantics" in bm
    assert "does NOT measure correctness" in bm["measurement_semantics"]
    assert "diversity_score" not in res
