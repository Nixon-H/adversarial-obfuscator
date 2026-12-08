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


def test_la984_finite_evidence_contract_declared():
    from scripts.transfer.tasks import FINITE_EVIDENCE_CONTRACT
    assert FINITE_EVIDENCE_CONTRACT["properties_are_identity_proof"] is False
    assert FINITE_EVIDENCE_CONTRACT["functional_identity_established"] is False
    assert FINITE_EVIDENCE_CONTRACT["passing_means"] == "unrefuted_by_finite_pointwise_suite"


def test_la984_declared_suites_refute_all_declared_wrong_siblings():
    from scripts.transfer.tasks import TASKS, validate_suite_discrimination
    for name in TASKS:
        result = validate_suite_discrimination(name)
        assert result["valid"] is True, (name, result)
        assert result["target_passes"] is True
        assert result["tied_siblings"] == []
        assert result["evidence_scope"] == "declared finite sibling universe only"


def test_la984_tied_wrong_sibling_invalidates_suite(tmp_path):
    from scripts.transfer.tasks import _validate_task_record
    target = "def tie(x):\n    return x + 1\n"
    sibling = "def wrong(x):\n    return x - 1\n"
    mod = tmp_path / "tie_tasks.py"
    mod.write_text(
        "TASKS = {\n"
        " 'tie': {\n"
        "  'target': %r,\n"
        "  'siblings': [%r],\n"
        "  'props': [lambda f: True],\n"
        " }\n"
        "}\n" % (target, sibling)
    )
    task = {"target": target, "siblings": [sibling], "props": [lambda f: True]}
    result = _validate_task_record("tie", task, module_path=str(mod))
    assert result["valid"] is False
    assert result["invalid_reason"] == "sibling-tie"
    assert result["tied_siblings"] == ["wrong"]
