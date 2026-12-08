"""LA-978 regression pins: pilot measurement semantics honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la978_cross_seed_measured():
    src = open(ROOT + "/scripts/transfer/pilot_min.py", encoding="utf-8").read()
    assert "cross_seed_top1_agreement" in src
    assert "generate_variant(src, 1," in src  # second independent seed


def test_la978_semantics_declared():
    src = open(ROOT + "/scripts/transfer/pilot_min.py", encoding="utf-8").read()
    assert "measurement_semantics" in src
    assert "calibration only" in src
    assert "not_measured" in src


def test_la978_behavioral_rows():
    from scripts.transfer.pilot_min import run
    rows = run(hard=False, timing_repeats=1)
    assert rows
    r0 = rows[0]
    assert isinstance(r0["cross_seed_top1_agreement"], bool)
    assert "not_measured" in r0["measurement_semantics"]


def test_la979_finite_evidence_reports_coverage_and_not_identity(tmp_path):
    from scripts.transfer.pilot_min import _behavioural_evidence
    src = (
        "def target(xs, lo, hi):\n    return sum(x for x in xs if lo <= x < hi)\n"
        "def sibling(xs, lo, hi):\n    return sum(x for x in xs if lo < x <= hi)\n"
    )
    art = tmp_path / "art.py"
    art.write_text(src)
    ev = _behavioural_evidence(str(art), str(art), "target",
                               ["target", "sibling"],
                               [([1, 2], 0, 2), ([0], 0, 1)])
    assert ev["coverage"]["base_cases"] == 2
    assert ev["coverage"]["supplementary_boundary_cases"] > 0
    assert ev["coverage"]["total_cases"] > 3
    assert ev["identity_evidence"] == "finite-pointwise-outcome-equality-not-functional-identity"
    assert ev["functional_identity_established"] is False
    assert ev["confidence"]["statistical_identity_probability"] is None
    assert ev["per_candidate"]["target"]["total"] == ev["coverage"]["total_cases"]


def test_la980_rank_scratch_is_context_managed_and_timing_repeated():
    src = open(ROOT + "/scripts/transfer/pilot_min.py", encoding="utf-8").read()
    assert "tempfile.mkdtemp" not in src
    assert "TemporaryDirectory(prefix=\"nxk_rank_dev_\")" in src
    assert "build_timing" in src and "rank_both_timing" in src
    assert "timing_repeats=3" in src


def test_la981_hard_condition_scores_every_sibling():
    from scripts.transfer.pilot_min import FIXTURES_HARD, INPUTS_HARD
    assert set(INPUTS_HARD) == set(FIXTURES_HARD)
    assert len(INPUTS_HARD) >= 4
