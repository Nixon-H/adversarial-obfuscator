"""LA-819/820/821: reproducibility scorer correctness and honesty.

LA-819: env-mismatch check compared a fingerprint to itself -- could
never fire.  LA-820: empty artifact directory scored a perfect 100.
LA-821: extension/keyword heuristics presented as reproducibility.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_vacuous_env_check_removed():
    src = open(ROOT + "/scripts/reproducibility/scorer.py", encoding="utf-8").read()
    assert "env_fp_file = environment_fingerprint(env)" not in src, \
        "comparing a fingerprint to itself can never fire -- that was LA-819"


def test_empty_dir_scores_zero(tmp_path):
    from scripts.reproducibility.scorer import compute_reproducibility
    r = compute_reproducibility(str(tmp_path))
    assert r.overall_score == 0.0, \
        "absence of evidence reported as full reproducibility was LA-820"
    assert any("unverified" in rec for rec in r.recommendations)


def test_positive_control_real_artifact_scores(tmp_path):
    """Genuine static artifacts must still score."""
    (tmp_path / "artifact.json").write_text('{"value": 1}')
    from scripts.reproducibility.scorer import compute_reproducibility
    r = compute_reproducibility(str(tmp_path))
    assert r.overall_score > 0


def test_heuristic_basis_documented():
    src = open(ROOT + "/scripts/reproducibility/scorer.py", encoding="utf-8").read()
    assert "heuristic triage evidence" in src or "extension/keyword heuristic" in src.replace("-", "/"), \
        "consumers must know these are heuristics, not rebuild comparison -- LA-821"
