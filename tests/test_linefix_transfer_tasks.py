"""LA-982/983/985/986 regression pins: task-suite oracle + validity honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la982_oracle_model_declared():
    from scripts.transfer.tasks import ATTACKER_MODEL
    assert ATTACKER_MODEL["properties_encode_expected_outputs"] is True
    assert ATTACKER_MODEL["model"] == "oracle_assisted"


def test_la983_validity_boundary_declared():
    from scripts.transfer.tasks import ECOLOGICAL_VALIDITY
    assert ECOLOGICAL_VALIDITY["generalizes_to_real_software"] is False
    assert "state" in ECOLOGICAL_VALIDITY["omitted_dimensions"]


def test_la982_false_claim_removed():
    src = open(ROOT + "/scripts/transfer/tasks.py", encoding="utf-8").read()
    assert 'properties are the attacker\'s asset and contain no reference outputs.\n"""' not in src
    assert "LA-982 honesty correction" in src


def test_la985_real_tasks_oracle_declared():
    from scripts.transfer.real_tasks import ATTACKER_MODEL
    assert ATTACKER_MODEL["properties_encode_expected_outputs"] is True
    assert ATTACKER_MODEL["edge_coverage"] == "benign_cases_only"


def test_la986_candidate_semantics_declared():
    from scripts.transfer.real_tasks import CANDIDATE_SET_SEMANTICS
    assert CANDIDATE_SET_SEMANTICS["siblings_are_same_specification_adversaries"] is False
    assert CANDIDATE_SET_SEMANTICS["comparable_to_synthetic_sibling_suite"] is False


def test_la987_real_task_function_inventory_is_static_and_side_effect_free(tmp_path):
    from scripts.transfer.real_tasks import module_function_names
    marker = tmp_path / "side-effect"
    src = (
        "open(%r, 'w').write('executed')\n"
        "def f():\n    return 1\n"
        "async def af():\n    return 2\n"
        "class C:\n    pass\n" % str(marker)
    )
    assert module_function_names(src) == ["f", "af"]
    assert not marker.exists()


def test_la987_raw_exec_helper_removed():
    import scripts.transfer.real_tasks as rt
    assert not hasattr(rt, "functions")
