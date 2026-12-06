"""LA-795/796/797: reality scorer correctness and honesty.

LA-795: _VERIFY_CATALOG was excluded from catalog extraction, so no
--verify control could ever resolve.  LA-796: file presence scored as
runtime execution.  LA-797: unlinked global attacks inflated every
feature's impact score.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_verify_catalog_extracted():
    from scripts.reality.scorer import _literal_catalogs
    src = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    cats = _literal_catalogs(src)
    assert len(cats.get("_VERIFY_CATALOG", {})) > 0, \
        "verify catalog must extract -- exclusion made entries unresolvable (LA-795)"


def test_verify_control_resolves():
    from scripts.reality.scorer import _literal_catalogs, _check_cli_flag_exists
    src = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    sample = next(iter(_literal_catalogs(src)["_VERIFY_CATALOG"]))
    assert _check_cli_flag_exists({"cli_flag": f"--verify {sample}"}, src)


def test_no_presence_inflation():
    from scripts.reality.scorer import compute_feature_reality
    feat = {"name": "somefeature", "cli_flag": "", "category": "x"}
    fr = compute_feature_reality(feat, {"manifest": {}, "redteam_report": {},
                                        "metrics_report": {}, "security_gate_report": {}})
    d = fr.to_dict() if hasattr(fr, "to_dict") else fr.__dict__
    rt = d.get("runtime_execution_score", d.get("runtime_execution", 0))
    assert rt == 0.0, "file presence must never score as runtime execution -- LA-796"


def test_attack_impact_feature_linked():
    from scripts.reality.scorer import compute_feature_reality
    feat = {"name": "somefeature", "cli_flag": "", "category": "x"}
    base = {"manifest": {}, "metrics_report": {}, "security_gate_report": {}}
    unlinked = compute_feature_reality(feat, {**base, "redteam_report": {
        "angr_result": {"status": "completed"}}})
    d = unlinked.to_dict() if hasattr(unlinked, "to_dict") else unlinked.__dict__
    assert d.get("attack_impact_score", d.get("attack_impact", 0)) == 0.0, \
        "unlinked global attacks must not inflate features -- LA-797"
    linked = compute_feature_reality(feat, {**base, "redteam_report": {
        "angr_result": {"status": "completed", "features": ["somefeature"]}}})
    d2 = linked.to_dict() if hasattr(linked, "to_dict") else linked.__dict__
    assert d2.get("attack_impact_score", d2.get("attack_impact", 0)) > 0, \
        "positive control: feature-linked attacks must still score"


"""LA-1603 addition: benchmark-presence helper must cover both branches."""


def test_benchmark_exists_positive_and_negative_branches():
    from scripts.reality.scorer import _check_benchmark_exists
    assert _check_benchmark_exists("reality") is True, \
        "bench_reality.py is tracked; the positive branch must be exercised"
    assert _check_benchmark_exists("nonexistent_benchmark_xyz_abc_123") is False, \
        "a missing benchmark must be false, not merely untested"
