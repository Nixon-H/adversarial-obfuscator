"""LA-989/990/992/993/996 regression pins: controlled candidate universes,
subprocess-isolated evaluation, stratified hit aggregation, and strengthened
pointwise identity evidence for the transfer-evaluation instruments."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# --------------------------------------------------------------------------
# LA-989: controlled sibling sets -- arity-compatible candidate universes
# --------------------------------------------------------------------------

def test_la989_arity_filter_excludes_incompatible_candidates():
    from scripts.transfer.candidate_universe import enumerate_universe
    src = (
        "def target(x):\n"
        "    return x + 1\n"
        "def sibling_one_arg(x):\n"
        "    return x * 2\n"
        "def wrong_arity_two(a, b):\n"
        "    return a + b\n"
        "def wrong_arity_zero():\n"
        "    return 0\n"
    )
    ns = {}
    exec(compile(src, "<t>", "exec"), ns)
    uni = enumerate_universe(src, ns, input_arities={1})
    names = sorted(uni["candidates"])
    assert "target" in names and "sibling_one_arg" in names
    assert "wrong_arity_two" not in names
    assert "wrong_arity_zero" not in names
    assert uni["arity_excluded"] == 2
    assert sorted(uni["arity_excluded_names"]) == ["wrong_arity_two", "wrong_arity_zero"]


def test_la989_variadic_and_default_args_compatible():
    from scripts.transfer.candidate_universe import compatible_with_arities

    def variadic(*args):
        return len(args)

    def defaulted(a, b=5):
        return a + b

    def keyword_only(a, *, flag=True):
        return a

    assert compatible_with_arities(variadic, {1, 3, 5})
    assert compatible_with_arities(defaulted, {1})       # b optional
    assert compatible_with_arities(defaulted, {2})
    assert not compatible_with_arities(defaulted, {3})   # no third positional
    assert compatible_with_arities(keyword_only, {1})
    assert not compatible_with_arities(keyword_only, {2})


def test_la989_universe_excludes_imported_and_aliased():
    """The LA-974/994 contract unified: the evaluator and the attacker share
    one universe construction -- artifact-DEFINED functions, imports and
    assignment aliases excluded, accounting surfaced."""
    from scripts.transfer.candidate_universe import enumerate_universe
    src = (
        "from statistics import mean\n"  # a Python-level function import
        "def real(x):\n"
        "    return x\n"
        "alias = real\n"
    )
    ns = {}
    exec(compile(src, "<t>", "exec"), ns)
    uni = enumerate_universe(src, ns)
    assert sorted(uni["candidates"]) == ["real"]
    assert "mean" in uni["excluded_not_defined_names"]
    assert "alias" in uni["excluded_not_defined_names"]


# --------------------------------------------------------------------------
# LA-996: strengthened pointwise identity evidence
# --------------------------------------------------------------------------

def test_la996_mutate_inputs_deterministic_and_typed():
    from scripts.transfer.candidate_universe import mutate_eval_inputs, _mutants
    inputs = [([1, 3, 5],), ("ab",), (2, -3)]
    first = mutate_eval_inputs(inputs)
    second = mutate_eval_inputs(inputs)
    assert first == second, "mutation must be deterministic for reproducibility"
    assert first, "supplementary inputs were generated"
    # every supplementary input has the same arity as its source input
    arities = {len(t) for t in inputs}
    assert all(len(t) in arities for t in first)
    # type shape preserved per position: a list mutates to lists, str to
    # str, int to int -- checked at the per-value mutation primitive.
    for value, want_types in (([1, 3, 5], list), ("ab", str), (2, int), (4.5, float)):
        for mutant in _mutants(value):
            assert type(mutant) is want_types
            assert mutant != value
    # boundary content: empty and reversed forms are the edge discriminators
    assert [] in _mutants([1, 3, 5])
    assert [5, 3, 1] in _mutants([1, 3, 5])
    assert "" in _mutants("ab")


def test_la996_partial_implementation_detected_only_with_supplementary():
    """The core instrument-strengthening control: a candidate that is correct
    on the hand-picked evaluator inputs but wrong on edge inputs is a false
    match under the old evidence and a non-match under the strengthened
    evidence."""
    from scripts.transfer.isolated_eval import evaluate_cell
    artifact = (
        "def f(seq):\n"
        "    # partial: correct for the eval inputs, wrong for the empty input\n"
        "    if not seq:\n"
        "        return 999\n"
        "    return max(seq) - min(seq)\n"
    )
    reference = (
        "def f(seq):\n"
        "    if not seq:\n"
        "        return 0\n"
        "    return max(seq) - min(seq)\n"
    )
    spec = {
        "artifact_source": artifact,
        "reference_source": reference,
        "reference_target": "f",
        "eval_inputs": [([3, 1, 2],), ([5, 5],), ([10, -2, 4],)],
        "supplementary": False,
        "arity_controlled": True,
        "with_attack": False,
    }
    weak = evaluate_cell(spec, timeout=60)
    assert weak["ok"] is True, weak
    assert "f" in weak["matches_full"], "without supplementary inputs the partial implementation passes"
    spec["supplementary"] = True
    strong = evaluate_cell(spec, timeout=60)
    assert strong["ok"] is True, strong
    assert strong["n_supplementary_inputs"] > 0
    assert "f" not in strong["matches_full"], \
        "edge-input evidence must expose the partial implementation"
    assert strong["identity_evidence"] == "finite-pointwise-equality"


# --------------------------------------------------------------------------
# LA-993: generated code never executes in the measurement process
# --------------------------------------------------------------------------

def test_la993_printing_artifact_does_not_corrupt_results():
    from scripts.transfer.isolated_eval import evaluate_cell
    artifact = (
        "print('artifact import noise pollutes stdout')\n"
        "def f(x):\n"
        "    print('call noise')\n"
        "    return x + 1\n"
    )
    reference = "def f(x):\n    return x + 1\n"
    spec = {
        "artifact_source": artifact,
        "reference_source": reference,
        "reference_target": "f",
        "eval_inputs": [(1,), (2,)],
        "supplementary": False,
        "arity_controlled": True,
        "with_attack": False,
    }
    row = evaluate_cell(spec, timeout=60)
    assert row["ok"] is True, row
    assert row["matches_full"] == ["f"]


def test_la993_broken_artifact_is_honest_error_not_zero():
    from scripts.transfer.isolated_eval import evaluate_cell
    spec = {
        "artifact_source": "def broken(:\n    pass\n",
        "reference_source": "def f(x):\n    return x\n",
        "reference_target": "f",
        "eval_inputs": [(1,)],
        "supplementary": False,
        "arity_controlled": True,
        "with_attack": False,
    }
    row = evaluate_cell(spec, timeout=60)
    assert row["ok"] is False
    assert row["stage"] == "artifact"
    assert "error" in row


def test_la993_hanging_artifact_times_out_as_evidence():
    from scripts.transfer.isolated_eval import evaluate_cell
    artifact = (
        "def f(x):\n"
        "    while True:\n"
        "        pass\n"
    )
    spec = {
        "artifact_source": artifact,
        "reference_source": "def f(x):\n    return x\n",
        "reference_target": "f",
        "eval_inputs": [(1,)],
        "supplementary": False,
        "arity_controlled": True,
        "with_attack": False,
    }
    row = evaluate_cell(spec, timeout=8)
    assert row["ok"] is False
    assert row["stage"] == "timeout"


def test_la993_reference_side_effecting_import_is_confined():
    """LA-990: vendored/reference source executes only in the child.  A
    reference module that mutates process-global state must not mutate the
    measurement process -- trivially true across a subprocess boundary, and
    the evaluation must still complete."""
    import os as _os
    from scripts.transfer.isolated_eval import evaluate_cell
    marker = "NXK_LA990_MARKER"
    _os.environ.pop(marker, None)
    reference = (
        "import os\n"
        "os.environ['%s'] = 'child-only'\n"
        "def f(x):\n"
        "    return x * 2\n" % marker
    )
    spec = {
        "artifact_source": "def f(x):\n    return x * 2\n",
        "reference_source": reference,
        "reference_target": "f",
        "eval_inputs": [(2,)],
        "supplementary": False,
        "arity_controlled": True,
        "with_attack": False,
    }
    row = evaluate_cell(spec, timeout=60)
    assert row["ok"] is True, row
    assert row["matches_full"] == ["f"]
    assert _os.environ.get(marker) is None, \
        "reference import side effects leaked into the measurement process"


def test_la990_inprocess_exec_helpers_removed():
    root = os.path.join(os.path.dirname(__file__), "..")
    for rel in ("scripts/transfer/external_tasks.py", "scripts/transfer/blind_tasks.py"):
        src = open(os.path.join(root, rel), encoding="utf-8").read()
        assert "def functions(" not in src, \
            "%s still execs vendored source in-process" % rel


def test_la993_evaluators_have_no_inprocess_artifact_exec():
    """Structural pin: the three evaluator drivers must not execute module
    code in-process -- no exec_module, no exec(compile in their own bodies."""
    import inspect
    from scripts.transfer import evaluate_tasks, evaluate_blind, evaluate_external
    for mod in (evaluate_tasks, evaluate_blind, evaluate_external):
        src = inspect.getsource(mod)
        assert "exec_module" not in src, mod.__name__
        assert "exec(compile" not in src, mod.__name__


# --------------------------------------------------------------------------
# LA-992: ambiguous evaluator truth does not enter hit aggregates
# --------------------------------------------------------------------------

def test_la992_aggregate_stratifies_unique_and_ambiguous():
    from scripts.transfer.evaluate_tasks import aggregate_rows
    rows = [
        {"task": "a", "k": 0, "unique": True, "attacker_hit": True,
         "unique_identification": True},
        {"task": "a", "k": 2, "unique": True, "attacker_hit": False,
         "unique_identification": False},
        # ambiguous cell: the evaluator itself cannot name one target; its
        # 'hit' is not identification evidence and must not enter the rate.
        {"task": "b", "k": 0, "unique": False, "attacker_hit": True,
         "unique_identification": False},
    ]
    agg = aggregate_rows(rows)
    assert agg["cells"] == 3
    assert agg["evaluator_unique_cells"] == 2
    assert agg["ambiguous_cells"] == 1
    assert agg["hits_unique_cells"] == 1
    assert agg["hit_rate_unique_cells"] == 0.5
    assert agg["hit_rate_ambiguous_cells"] == 1.0
    assert "hit_rate" not in agg or agg.get("hit_rate_scope") == "unique_cells_only", \
        "an unscoped pooled hit rate must not survive"


# --------------------------------------------------------------------------
# end-to-end: one real internal task through the isolated machinery
# --------------------------------------------------------------------------

def test_end_to_end_internal_task_isolated():
    from scripts.transfer.evaluate_tasks import evaluate
    row = evaluate("is_even", 0, 5501)
    assert row["ok"] is True, row
    assert row["identity_evidence"] == "finite-pointwise-equality"
    assert row["n_eval_inputs"] == 3
    # the obfuscation target itself must remain behaviorally present
    assert row["matches_count"] >= 1
    assert "universe" in row
    assert row["universe"]["candidates_count"] >= 1


def test_end_to_end_blind_task_isolated():
    from scripts.transfer.evaluate_blind import evaluate_cell_for
    row = evaluate_cell_for("a10n", 0)
    assert row["ok"] is True, row
    assert row["matches_count"] >= 1
    assert "candidates" in row
