"""LA-976 regression pins: oracle-attacker model honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la976_attacker_model_declared():
    from scripts.transfer.spec_attack import ATTACKER_MODEL
    assert ATTACKER_MODEL["properties_encode_expected_outputs"] is True
    assert ATTACKER_MODEL["stronger_than_artifact_only"] is True
    assert ATTACKER_MODEL["model"] == "oracle_assisted_spec_derived"


def test_la976_false_claim_removed():
    src = open(ROOT + "/scripts/transfer/spec_attack.py", encoding="utf-8").read()
    # the false docstring claim is corrected, not repeated as fact
    assert "properties,\nnot answers" not in src
    assert "That claim was FALSE" in src or "oracle" in src.lower()


def test_la976_properties_still_functional(tmp_path):
    from scripts.transfer.spec_attack import spec_rank, PROPS
    art = tmp_path / "art.py"
    art.write_text(
        "def sumselected(vals, lo, hi):\n"
        "    return sum(v for v in vals if lo <= v < hi)\n")
    passing, failing = spec_rank(str(art), PROPS["sumselected"], "t1")
    assert "sumselected" in passing


def test_la977_imported_classes_aliases_and_wrong_arity_are_not_probe_candidates(tmp_path):
    from scripts.transfer.spec_attack import spec_rank_detailed, PROPS
    art = tmp_path / "art.py"
    art.write_text(
        "from math import sqrt\n"
        "class C:\n    pass\n"
        "def wrong_arity(a):\n    return 0\n"
        "def sumselected(vals, lo, hi):\n"
        "    return sum(v for v in vals if lo <= v < hi)\n"
        "alias = sumselected\n")
    row = spec_rank_detailed(str(art), PROPS["sumselected"], "t_iso")
    assert row["status"] == "ok"
    assert row["passing"] == ["sumselected"]
    uni = row["candidate_universe"]
    assert uni["candidates_count"] == 1
    assert "sqrt" in uni["noncandidate_callable_names"]
    assert "C" in uni["noncandidate_callable_names"]
    assert "alias" in uni["excluded_not_defined_names"]
    assert uni["arity_excluded_names"] == ["wrong_arity"]


def test_la977_timeout_and_import_crash_are_invalid_not_neutral(tmp_path):
    from scripts.transfer.spec_attack import spec_rank_detailed, PROPS
    hanging = tmp_path / "hang.py"
    hanging.write_text("while True:\n    pass\n")
    row = spec_rank_detailed(str(hanging), PROPS["sumselected"], "t_to", timeout=1)
    assert row["status"] == "invalid" and row["invalid_reason"] == "timeout"

    crashing = tmp_path / "crash.py"
    crashing.write_text("raise SystemExit(9)\n")
    row2 = spec_rank_detailed(str(crashing), PROPS["sumselected"], "t_crash", timeout=5)
    assert row2["status"] == "invalid"
    assert row2["invalid_reason"] == "artifact-import-failed"


def test_la977_unserializable_custom_props_fail_closed():
    from scripts.transfer.spec_attack import spec_rank_detailed, SpecAttackError
    import pytest
    with pytest.raises(SpecAttackError):
        spec_rank_detailed("x.py", [lambda f: True], "bad")
