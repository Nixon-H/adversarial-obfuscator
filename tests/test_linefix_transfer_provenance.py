"""LA-917: experiment pass-set provenance records the consumed variant.

Generation uses start=i so build i consumes pass_sets[i % len], but
metadata recorded psets[0] for every build -- reproducibility evidence
falsified for all but the first.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_metadata_records_consumed_variant():
    src = open(ROOT + "/scripts/transfer/experiment.py", encoding="utf-8").read()
    assert "psets[i % len(psets)]" in src, \
        "recording psets[0] everywhere was the LA-917 provenance fraud"


def test_generator_indexing_matches():
    """The provenance must mirror the generator's own selection logic."""
    src = open(ROOT + "/scripts/diversity/generator.py", encoding="utf-8").read()
    assert "pass_sets[variant_id % len(pass_sets)]" in src, \
        "the indexing contract this fix mirrors"


def test_positive_control_first_build_unchanged():
    """Build 0's provenance is identical under either formula."""
    psets = [["a"], ["b"], ["c"]]
    assert psets[0 % len(psets)] == psets[0]
    assert psets[1 % len(psets)] == ["b"], "build 1 must provence pass set b"


def test_la942_authoring_inventory_claim_is_derived_not_stale():
    from scripts.transfer.reproduce import table_authoring
    from scripts.transfer.tasks import TASKS
    name, got, _extra, claim = table_authoring()
    expected = sum(len(t["props"]) for t in TASKS.values())
    assert name == "authoring"
    assert got["properties"] == expected
    assert claim["text"] == "%d properties across %d tasks" % (expected, len(TASKS))
    assert claim["contract_version"] == "transfer-document-claims-v1-2026-12-08"


def test_la942_versioned_claim_contract_exists():
    import scripts.transfer.reproduce as R
    assert R.CLAIM_PROVENANCE == "versioned_expected_data_for_document_verification"
    assert callable(R._claim_text)
