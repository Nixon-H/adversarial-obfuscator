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
