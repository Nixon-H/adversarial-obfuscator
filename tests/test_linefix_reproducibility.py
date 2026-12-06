"""LA-813: reproducibility means comparing independent rebuilds.

The checker hashed one artifact and keyword-scanned it -- never a
reproducibility measurement.  Genuine two-build comparison now exists
and single-artifact scanning is honestly capped as indirect evidence.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_identical_rebuilds_reproducible(tmp_path):
    from scripts.reproducibility.checker import verify_rebuild_equivalence
    a = tmp_path / "a"; b = tmp_path / "b"
    a.write_bytes(b"same-output"); b.write_bytes(b"same-output")
    assert verify_rebuild_equivalence(str(a), str(b))["reproducible"] is True


def test_differing_rebuilds_not_reproducible(tmp_path):
    from scripts.reproducibility.checker import verify_rebuild_equivalence
    a = tmp_path / "a"; b = tmp_path / "b"
    a.write_bytes(b"output-one"); b.write_bytes(b"output-two")
    r = verify_rebuild_equivalence(str(a), str(b))
    assert r["reproducible"] is False
    assert "first_diff_offset" in r


def test_single_artifact_capped(tmp_path):
    from scripts.reproducibility.checker import check_result_reproducibility
    a = tmp_path / "a"
    a.write_bytes(b"clean deterministic content")
    r = check_result_reproducibility(str(a))
    assert r.reproducibility_score <= 50.0, \
        "single-artifact scanning can never certify reproducibility -- LA-813"


def test_comparison_basis_labeled(tmp_path):
    from scripts.reproducibility.checker import verify_rebuild_equivalence
    a = tmp_path / "a"; b = tmp_path / "b"
    a.write_bytes(b"x"); b.write_bytes(b"x")
    assert verify_rebuild_equivalence(str(a), str(b))["basis"] == "two_build_comparison"
