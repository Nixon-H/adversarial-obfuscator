"""LA-648: feature registry unique-ID invariant enforced.

Both 'challenge_response' and 'class_dispatch' were registered twice;
the dict-comprehension consumers silently overwrote one registration,
dropping a feature from every consumer.  Now: distinct ids for distinct
features, dedup of the true duplicate, load-time invariant that raises.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_all_ids_unique():
    from scripts.knowledge_graph.feature_registry import ALL_FEATURES
    ids = [f["id"] for f in ALL_FEATURES]
    assert len(ids) == len(set(ids)), \
        "duplicate ids violate the registry invariant -- that was LA-648"


def test_distinct_features_both_survive():
    from scripts.knowledge_graph.feature_registry import ALL_FEATURES
    ids = [f["id"] for f in ALL_FEATURES]
    assert "challenge_response" in ids
    assert "attestation_challenge_response" in ids
    assert ids.count("class_dispatch") == 1


def test_load_time_invariant_present():
    src = open(ROOT + "/scripts/knowledge_graph/feature_registry.py", encoding="utf-8").read()
    assert "unique-ID invariant violated" in src
    assert "raise RuntimeError" in src


def test_canonical_cr_meaning_preserved():
    from scripts.knowledge_graph.feature_registry import FEATURE_NAMES
    assert FEATURE_NAMES["challenge_response"] == "Challenge-Response Protocol"
    assert FEATURE_NAMES["attestation_challenge_response"] == "Challenge-Response Attestation"
