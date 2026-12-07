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
