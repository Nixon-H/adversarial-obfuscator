"""LA-769/770 regression pins: watermark string channel + fail-closed transforms."""
import sys

sys.path.insert(0, ".")
from scripts.proofs.watermark_survivability import (
    Transformation, WatermarkSurvivabilityProver,
)


def _p():
    return WatermarkSurvivabilityProver(timeout_ms=2000)


def test_la769_identity_survives():
    t = Transformation(name="id", fn=lambda s: dict(s))
    assert _p().prove_survives_pass("wm", t).survived


def test_la769_string_corruption_detected():
    def corrupt(s):
        out = dict(s)
        out["wm_str"] = "evil"
        return out
    assert not _p().prove_survives_pass("wm", Transformation(name="c", fn=corrupt)).survived


def test_la769_string_deletion_detected():
    def delete(s):
        out = dict(s)
        del out["wm_str"]
        return out
    assert not _p().prove_survives_pass("wm", Transformation(name="d", fn=delete)).survived


def test_la770_raiser_fail_closed():
    def raiser(s):
        raise RuntimeError("boom")
    pr = _p().prove_survives_pass("wm", Transformation(name="r", fn=raiser))
    assert pr.survived is False
    assert "raised" in str(pr.counterexample)


def test_la770_non_dict_fail_closed():
    pr = _p().prove_survives_pass("wm", Transformation(name="n", fn=lambda s: None))
    assert pr.survived is False


def test_la769_truncation_honestly_labeled():
    src = open("scripts/proofs/watermark_survivability.py").read()
    assert "TRUNCATED fingerprint" in src
