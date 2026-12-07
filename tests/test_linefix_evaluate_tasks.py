"""LA-988/991 regression pins: external-suite oracle honesty + identification metrics."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la988_external_oracle_declared():
    from scripts.transfer.external_tasks import ATTACKER_MODEL
    assert ATTACKER_MODEL["properties_encode_expected_outputs"] is True
    assert ATTACKER_MODEL["independent_authorship_removes_oracle_strength"] is False


def test_la988_blind_oracle_declared():
    from scripts.transfer.blind_tasks import ATTACKER_MODEL
    assert ATTACKER_MODEL["passing_implies_functional_equivalence"] is False


def test_la991_identification_metrics_present():
    src = open(ROOT + "/scripts/transfer/evaluate_tasks.py", encoding="utf-8").read()
    for key in ("unique_identification", "exact_match", "precision", "false_positive_count"):
        assert key in src, key


def test_la991_overlap_not_identification():
    src = open(ROOT + "/scripts/transfer/evaluate_tasks.py", encoding="utf-8").read()
    assert "overlap_hit_is_identification" in src


def test_la991_uid_cannot_be_gamed():
    # structural: uid requires exactly one passing candidate that is truth
    src = open(ROOT + "/scripts/transfer/evaluate_tasks.py", encoding="utf-8").read()
    assert "len(passing) == 1 and passing[0] in truth" in src
