"""LA-914 regression pins: explicit null entries in transfer matrices."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.measure import transfer_matrix

_GT = {"functions": [{"name": "f"}], "constants": []}


def test_la914_dropped_recovery_explicit():
    recoveries = {
        ("d1", "t1"): {"status": "error", "per_func": {}},
        ("t1", "t1"): {"status": "ok", "per_func": {"f": {"candidate": "f", "passed": 1, "total": 1}}},
    }
    entries = transfer_matrix(recoveries, _GT, [])
    drop = [e for e in entries if e.get("flag") == "dropped_recovery"]
    assert len(drop) == 1
    assert drop[0]["T"] is None
    assert "reason" in drop[0]


def test_la914_no_self_denominator_explicit():
    recoveries = {
        ("d1", "t2"): {"status": "ok", "per_func": {"f": {"candidate": "f", "passed": 1, "total": 1}}},
    }
    entries = transfer_matrix(recoveries, _GT, [])
    noself = [e for e in entries if e.get("flag") == "no_self_denominator"]
    assert len(noself) == 1
    assert noself[0]["T"] is None


def test_la914_normal_entries_intact():
    rec = {"status": "ok", "per_func": {"f": {"candidate": "f", "passed": 1, "total": 1}}}
    recoveries = {("t1", "t1"): rec, ("d1", "t1"): rec}
    entries = transfer_matrix(recoveries, _GT, [])
    ok_entries = [e for e in entries if e.get("T") is not None]
    assert len(ok_entries) >= 1


def test_la915_attacker_model_declared():
    from scripts.transfer.measure import score_recovery
    gt = {"functions": [{"name": "f"}], "constants": []}
    rec = {"status": "ok", "per_func": {"f": {"candidate": "f", "passed": 1, "total": 1}}}
    out = score_recovery(rec, gt, [])
    assert out["attacker_model"] == "oracle_assisted_not_artifact_only"
    assert "oracle" in out["endpoint_caveat"]


def test_la916_small_sample_exact_inference_gates_impossible_claim():
    from scripts.transfer.measure import falsification_verdict

    tiny = falsification_verdict([0.0, 0.0, 0.0], [1.0, 1.0, 1.0])
    assert tiny["method"] == "exact-permutation"
    assert tiny["p"] == tiny["min_attainable_p"] == 0.1
    assert tiny["claim_transfer_resistance"] is False
    assert "do not claim" in tiny["verdict"]

    adequate = falsification_verdict([0.0] * 6, [1.0] * 6)
    assert adequate["method"] == "exact-permutation"
    assert adequate["p"] < 0.05
    assert adequate["claim_transfer_resistance"] is True


def test_la916_endpoint_family_uses_holm_correction():
    from scripts.transfer.measure import apply_endpoint_multiplicity_correction

    def fv(p, first=0.0, second=1.0):
        return {"p": p, "median_first": first, "median_second": second,
                "min_attainable_p": 0.0, "claim_transfer_resistance": True,
                "verdict": "SUPPORTS-H1"}

    tax = {
        "function": {"status": "covered", "falsification": fv(0.04)},
        "semantic": {"status": "covered", "falsification": fv(0.02)},
        "constant": {"status": "covered", "falsification": fv(0.01)},
        "name": {"status": "covered", "falsification": fv(0.03)},
        "cfg": {"status": "uncovered"},
    }
    out = apply_endpoint_multiplicity_correction(tax)
    assert out["constant"]["falsification"]["p_holm_adjusted"] == 0.04
    assert out["constant"]["falsification"]["claim_transfer_resistance"] is True
    assert out["semantic"]["falsification"]["p_holm_adjusted"] == 0.06
    assert out["semantic"]["falsification"]["claim_transfer_resistance"] is False
    assert out["function"]["falsification"]["multiplicity_correction"] == "holm"
    assert out["cfg"].get("falsification") is None


def test_la921_arm_labels_are_truthful_not_hetero_seed():
    from scripts.transfer.measure import falsification_verdict

    v = falsification_verdict([0.0] * 6, [1.0] * 6, labels=("H3", "H0"))
    assert v["first_label"] == "H3"
    assert v["second_label"] == "H0"
    assert "median_hetero" not in v
    assert "median_seed" not in v


def test_la911_taxonomy_survives_toolchain_invalid_matrix_and_gates_claims():
    from scripts.transfer.measure import taxonomy_transfer
    recoveries = {
        ("hetero:0", "hetero:0"): {"status": "skipped", "reason": "ghidra-not-found"},
        ("seed:0", "seed:0"): {"status": "skipped", "reason": "compile-failed"},
    }
    gt = {"functions": [{"name": "f"}], "constants": []}
    out = taxonomy_transfer(recoveries, gt, [])
    semantic = out["semantic"]["falsification"]
    assert semantic["evidence_gate"] == "invalid_incomplete_evidence"
    assert semantic["claim_transfer_resistance"] is False
    assert "INVALID-INCOMPLETE-EVIDENCE" in semantic["verdict"]
