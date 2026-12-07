"""Regression tests for adversarial bugs found in scripts/ analysis,
redteam, and CI tooling (shard B6 audit).

Each test pins one confirmed bug: wrong metrics, false certifications,
missed detections, inverted logic, and behaviour-corrupting cleanups.
"""
import ast
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.z3_optional import z3  # noqa: E402

z3_missing = z3 is None or not hasattr(z3, "Solver")


# ---------------------------------------------------------------------------
# scripts/metrics/prompt_resistance.py — bitwise-OR of name-set sizes
# ---------------------------------------------------------------------------

def test_name_overlap_uses_union_not_bitwise_or_of_lengths():
    """len(a) | len(b) is a bitwise OR of two integers, not the union size.

    With 8 original names and 4 overlapping obfuscated names the union is 8
    but 8 | 4 == 12, so overlap read 4/12 instead of 4/8 and obscurity was
    overstated.
    """
    from scripts.metrics.prompt_resistance import PromptResistanceMetrics
    m = PromptResistanceMetrics()
    original = "\n".join(f"n{i} = {i}" for i in range(8)) + "\n"
    # obfuscated keeps 4 of the 8 names, renamed others gone entirely
    obfuscated = "\n".join(f"n{i} = {i}" for i in range(4)) + "\n"
    obscurity = m.measure_intent_obscurity(original, obfuscated)
    # name_overlap with the union is 4/8 = 0.5; bitwise-or len gives 4/12.
    # type_sim and func_sim are identical for both trees here, so compare
    # against the expected composite directly.
    # The fixture is exact: name overlap 4/8 = 0.5; AST type similarity is
    # (Module 1/1 plus four node categories at 4/8) / 5 = 0.6; there are no
    # functions, so function similarity is 0. The correct composite is
    # 1 - (0.4*0.5 + 0.3*0.6) = 0.62. The bitwise-OR defect used denominator
    # 12 instead and inflated the score to about 0.6867.
    assert obscurity == pytest.approx(0.62)
    src = ast.parse(original)
    names = {n.id for n in ast.walk(src) if isinstance(n, ast.Name)}
    assert len(names) == 8  # sanity of the fixture


def test_name_overlap_jaccard_consistent_with_function_overlap():
    """The name-overlap denominator must match the union semantics the
    function-overlap computation two dozen lines below already uses."""
    import inspect
    from scripts.metrics.prompt_resistance import PromptResistanceMetrics
    src = inspect.getsource(PromptResistanceMetrics.measure_intent_obscurity)
    assert "len(orig_names) | len(obf_names)" not in src
    assert "orig_names | obf_names" in src


# ---------------------------------------------------------------------------
# scripts/metrics/resilience.py — operator-blind unreachable detection
# ---------------------------------------------------------------------------

def test_constant_true_inequality_is_not_counted_as_unreachable():
    """`if 1 != 2:` is constant-TRUE; its body always executes.  The old
    check compared operand VALUES and ignored the operator, counting live
    code as dead and inflating the dead-code metric."""
    from scripts.metrics.resilience import _count_unreachable_blocks
    src = "if 1 != 2:\n    x = 1\n"
    assert _count_unreachable_blocks(ast.parse(src)) == 0


def test_constant_true_equality_is_not_counted_as_unreachable():
    from scripts.metrics.resilience import _count_unreachable_blocks
    src = "if 2 == 2:\n    x = 1\n"
    assert _count_unreachable_blocks(ast.parse(src)) == 0


def test_constant_false_equality_is_counted_as_unreachable():
    from scripts.metrics.resilience import _count_unreachable_blocks
    src = "if 1 == 2:\n    x = 1\n"
    assert _count_unreachable_blocks(ast.parse(src)) == 1


def test_constant_false_ordering_is_counted_as_unreachable():
    from scripts.metrics.resilience import _count_unreachable_blocks
    assert _count_unreachable_blocks(ast.parse("if 2 < 1:\n    x = 1\n")) == 1
    assert _count_unreachable_blocks(ast.parse("if 1 < 2:\n    x = 1\n")) == 0


def test_constant_false_literal_still_counted():
    from scripts.metrics.resilience import _count_unreachable_blocks
    src = "if 0:\n    x = 1\n"
    assert _count_unreachable_blocks(ast.parse(src)) == 1


# ---------------------------------------------------------------------------
# scripts/metrics/resilience.py — quadratic _expr_depth overestimate
# ---------------------------------------------------------------------------

def test_expr_depth_of_attribute_chain_is_linear_not_quadratic():
    """The old accumulator returned depth + child_depth at every level, which
    compounds quadratically along chains: `self.x.y.z` returned 10, tripping
    the depth>5 opaque-predicate heuristic on ordinary attribute access.
    Depth must grow linearly: each extra chain link adds exactly one."""
    from scripts.metrics.resilience import _expr_depth

    def chain_depth(n):
        expr = "self" + "".join(f".a{i}" for i in range(n))
        return _expr_depth(ast.parse(expr, mode="eval").body)

    d1, d2, d3, d4 = (chain_depth(n) for n in (1, 2, 3, 4))
    assert d2 - d1 == 1
    assert d3 - d2 == 1
    assert d4 - d3 == 1
    # and the absolute value is small: 4 links must not trip depth>5
    assert d4 <= 5
    # the quadratic version returned 10 for a 4-node chain
    assert chain_depth(3) < 10


def test_expr_depth_scales_linearly_for_nested_binops():
    from scripts.metrics.resilience import _expr_depth
    depths = []
    for n in (1, 2, 3):
        expr = " + ".join("abcd"[:n + 1])
        depths.append(_expr_depth(ast.parse(expr, mode="eval").body))
    assert depths[1] - depths[0] == 1
    assert depths[2] - depths[1] == 1


def test_plain_arithmetic_if_test_not_counted_as_opaque_predicate():
    """depth>5 is the opaque-predicate threshold; `a + b + c + d` has true
    depth 3 and must not count."""
    from scripts.metrics.resilience import _opaque_predicate_count
    src = "def f(a, b, c, d):\n    if a + b + c + d:\n        return 1\n    return 0\n"
    assert _opaque_predicate_count(ast.parse(src)) == 0


# ---------------------------------------------------------------------------
# scripts/validation/ast_to_smt.py — chained comparison semantics
# ---------------------------------------------------------------------------

@pytest.mark.skipif(z3_missing, reason="z3 not available")
def test_chained_comparison_models_python_semantics():
    """`a < b < c` is `(a < b) and (b < c)` — the comparator feeds the next
    comparison RAW, not booleanised.  The old encoding compared the 0/1
    result against c, so it modelled different semantics than Python."""
    from scripts.validation.ast_to_smt import ast_to_smt_formula
    from scripts.validation.equivalence import EquivalenceChecker
    chained, tc = ast_to_smt_formula(
        "def f(a, b, c):\n    return 1 if a < b < c else 0\n")
    expanded, td = ast_to_smt_formula(
        "def f(a, b, c):\n    return 1 if (a < b) and (b < c) else 0\n")
    checker = EquivalenceChecker(timeout_ms=10000)
    inputs = list(set(tc.get_input_vars()) | set(td.get_input_vars()))
    res = checker.check_with_formulas(
        chained, expanded, tc.get_output_var(), td.get_output_var(), inputs)
    assert res.equivalent is True


# ---------------------------------------------------------------------------
# scripts/validation/ast_to_smt.py — vacuous-unsat false certifications
# ---------------------------------------------------------------------------

@pytest.mark.skipif(z3_missing, reason="z3 not available")
def test_reassignment_does_not_false_certify():
    """`x = 1; x = x + 1` originally constrained the SAME z3 variable twice,
    making the formula UNSAT — and unsat reads back as 'equivalent' in the
    checker. Verified pre-fix: two programs returning different constants
    were certified equivalent. The encoder now SSA-versions every binding
    (x!1, x!2), so the false certification is impossible AND correct
    equivalences still prove. Both directions pinned."""
    from scripts.validation.ast_to_smt import ast_to_smt_formula
    from scripts.validation.equivalence import EquivalenceChecker
    checker = EquivalenceChecker(timeout_ms=10000)

    def equivalent(src1, src2):
        f1, t1 = ast_to_smt_formula(src1)
        f2, t2 = ast_to_smt_formula(src2)
        inputs = list(set(t1.get_input_vars()) | set(t2.get_input_vars()))
        return checker.check_with_formulas(
            f1, f2, t1.get_output_var(), t2.get_output_var(), inputs).equivalent

    # the original false certification: result-2 vs result-1 must NEVER
    # read back as equivalent
    assert not equivalent(
        "def f():\n    x = 1\n    x = x + 1\n    return x\n",
        "def f():\n    x = 1\n    return x\n")
    # and the SSA encoding is genuinely correct, not just conservative:
    # x=1; x=x+1 really is the same program as x=2
    assert equivalent(
        "def f():\n    x = 1\n    x = x + 1\n    return x\n",
        "def f():\n    x = 2\n    return x\n")


@pytest.mark.skipif(z3_missing, reason="z3 not available")
def test_augassign_declines_instead_of_being_dropped():
    """`x += 5` used to be silently dropped, so `x=1; x+=5; return x`
    proved equal to `x=1; return x` — a false certification of a
    transformation that changes the result from 6 to 1."""
    from scripts.validation.ast_to_smt import ast_to_smt_formula, _SmtUnsupported
    with pytest.raises(_SmtUnsupported):
        ast_to_smt_formula("x = 1\nx += 5\nreturn x\n")


@pytest.mark.skipif(z3_missing, reason="z3 not available")
def test_unsupported_statements_decline():
    from scripts.validation.ast_to_smt import ast_to_smt_formula, _SmtUnsupported
    for src in (
        "for i in range(3):\n    x = i\n",
        "while x:\n    x = 0\n",
        "try:\n    x = 1\nexcept Exception:\n    x = 2\n",
    ):
        with pytest.raises(_SmtUnsupported):
            ast_to_smt_formula(src)


@pytest.mark.skipif(z3_missing, reason="z3 not available")
def test_bare_expression_statement_imposes_no_constraint():
    """A bare `x` on its own line is not a fact `x != 0`.  It used to be
    And-ed into the formula, contradicting `x = 0` into UNSAT — another
    vacuous-equivalence machine."""
    from scripts.validation.ast_to_smt import ast_to_smt_formula
    formula, _t = ast_to_smt_formula("x = 0\nx\nreturn x\n")
    solver = z3.Solver()
    solver.add(formula)
    assert str(solver.check()) == "sat"


@pytest.mark.skipif(z3_missing, reason="z3 not available")
def test_branch_assignment_encodes_correct_merge_and_dominance():
    """Assigning x in mutually exclusive branches needs a phi merge; a
    further assignment in the shared continuation dominates it. With SSA
    versioning both are real encodings, so the pin is semantic: the merge
    must equal the ternary, and the continuation must equal the constant."""
    from scripts.validation.ast_to_smt import ast_to_smt_formula
    from scripts.validation.equivalence import EquivalenceChecker
    checker = EquivalenceChecker(timeout_ms=10000)

    def equivalent(src1, src2):
        f1, t1 = ast_to_smt_formula(src1)
        f2, t2 = ast_to_smt_formula(src2)
        inputs = list(set(t1.get_input_vars()) | set(t2.get_input_vars()))
        return checker.check_with_formulas(
            f1, f2, t1.get_output_var(), t2.get_output_var(), inputs).equivalent

    assert equivalent(
        "def f(c):\n    if c:\n        x = 1\n    else:\n        x = 2\n    return x\n",
        "def f(c):\n    x = 1 if c else 2\n    return x\n")
    assert equivalent(
        "def f(c):\n    if c:\n        x = 1\n    else:\n        x = 2\n"
        "    x = 3\n    return x\n",
        "def f(c):\n    x = 3\n    return x\n")


@pytest.mark.skipif(z3_missing, reason="z3 not available")
def test_single_assignment_proofs_still_work():
    """The hardened translator must still prove real equivalences (SSA form)
    and refute real differences."""
    from scripts.validation.ast_to_smt import ast_to_smt_formula
    from scripts.validation.equivalence import EquivalenceChecker
    f1, t1 = ast_to_smt_formula("def f(a, b):\n    return a + b\n")
    f2, t2 = ast_to_smt_formula("def f(a, b):\n    return b + a\n")
    f3, t3 = ast_to_smt_formula("def f(a, b):\n    return a - b\n")
    checker = EquivalenceChecker(timeout_ms=10000)
    in12 = list(set(t1.get_input_vars()) | set(t2.get_input_vars()))
    in13 = list(set(t1.get_input_vars()) | set(t3.get_input_vars()))
    assert checker.check_with_formulas(
        f1, f2, t1.get_output_var(), t2.get_output_var(), in12).equivalent is True
    assert checker.check_with_formulas(
        f1, f3, t1.get_output_var(), t3.get_output_var(), in13).equivalent is False


# ---------------------------------------------------------------------------
# scripts/reachability/analyzer.py — dead UNREACHABLE branch
# ---------------------------------------------------------------------------

def _analyzer_with_empty_build():
    from scripts.reachability.analyzer import ReachabilityAnalyzer
    an = ReachabilityAnalyzer.__new__(ReachabilityAnalyzer)
    an._build_source = "x = 1\n"
    an._build_tree = ast.parse("x = 1\n")
    an._runtime_dir = "/nonexistent-reachability"
    an._tests_dir = "/nonexistent-reachability"
    an.build_py_path = "/nonexistent-reachability"
    return an


def test_feature_with_nothing_found_is_unreachable_not_partial():
    """`any_missing` is exactly `not all_found`, so the old elif chain never
    reached UNREACHABLE: a feature whose every declared link was missing
    reported PARTIALLY_REACHABLE — false confidence in dead protections."""
    from scripts.reachability.analyzer import ReachabilityStatus
    an = _analyzer_with_empty_build()
    fr = an.analyze_feature(
        "definitely_missing_feature",
        cli_flag="--no-such-flag-anywhere",
        stage_name=None,
        implementation_module=None,
    )
    assert fr.status == ReachabilityStatus.UNREACHABLE


def test_feature_with_some_links_found_is_partial():
    from scripts.reachability.analyzer import ReachabilityStatus
    an = _analyzer_with_empty_build()
    fr = an.analyze_feature(
        "definitely_missing_feature",
        cli_flag="--no-such-flag-anywhere",
        stage_name=None,
        implementation_module="os",   # always importable: one found link
    )
    assert fr.status == ReachabilityStatus.PARTIALLY_REACHABLE


def test_feature_with_all_declared_links_found_is_reachable():
    from scripts.reachability.analyzer import ReachabilityStatus
    an = _analyzer_with_empty_build()
    fr = an.analyze_feature(
        "definitely_missing_feature",
        cli_flag=None,
        stage_name=None,
        implementation_module="os",
    )
    assert fr.status == ReachabilityStatus.REACHABLE


# ---------------------------------------------------------------------------
# scripts/redteam/angr_runner.py — str/bytes section-name comparison
# ---------------------------------------------------------------------------

def test_angr_section_names_compared_as_str():
    """cle exposes Section.name as str (`:ivar str name` in cle/backends/
    region.py).  Comparing against bytes never matched, so no string was
    ever extracted and the string dimension of the angr attack silently
    scored zero for every binary."""
    import inspect
    import scripts.redteam.angr_runner as ar
    src = inspect.getsource(ar.run_angr_attack)
    assert 'sec.name in (b".rodata"' not in src
    assert '".rodata", ".strtab", ".text"' in src


def test_angr_string_extraction_logic_works_on_str_sections(tmp_path, monkeypatch):
    """Drive ``run_angr_attack`` with a fake cle section whose name is str.

    The regression was invisible to a reimplementation of the scan loop: the
    production comparison itself must see ``\".rodata\"`` as a str and recover
    the printable NUL-terminated strings.
    """
    import types
    import scripts.redteam.angr_runner as ar

    class FakeSection:
        name = ".rodata"

        @staticmethod
        def data():
            return b"\x00hello world\x00aaaa\x00bb\x00"

    class FakeCfg:
        functions = {"f": object()}

    class FakeAnalyses:
        @staticmethod
        def CFGFast():
            return FakeCfg()

    class FakeObject:
        sections = [FakeSection()]

    class FakeLoader:
        main_object = FakeObject()

    class FakeSimulationManager:
        active = [object()]
        deadended = []

        def run(self, n=0):
            assert n == 10

    class FakeFactory:
        @staticmethod
        def entry_state(**kwargs):
            return object()

        @staticmethod
        def simulation_manager(state):
            return FakeSimulationManager()

    class FakeProject:
        entry = 0x1000
        loader = FakeLoader()
        analyses = FakeAnalyses()
        factory = FakeFactory()

        def __init__(self, binary_path, auto_load_libs=False):
            assert binary_path == "fake-binary"
            assert auto_load_libs is False

    fake_angr = types.ModuleType("angr")
    fake_angr.Project = FakeProject
    fake_angr.options = types.SimpleNamespace(
        unicorn=object(), LAZY_SOLVES=object())
    monkeypatch.setitem(sys.modules, "angr", fake_angr)

    result = ar.run_angr_attack("fake-binary", str(tmp_path))

    assert result["status"] == "completed"
    # LA-805: plaintext strings must never appear in reports -- evidence
    # is truncated sha256 digests preserving count/uniqueness/matching.
    import hashlib as _hl
    expected_hashes = [
        _hl.sha256(s.encode()).hexdigest()[:16]
        for s in ["hello world", "aaaa"]
    ]
    assert result["strings_recovered"] == expected_hashes
    assert not any("hello" in str(x) for x in result["strings_recovered"])
    assert result["cfg_recovered"] is True
    assert result["num_functions_found"] == 1
    assert result["symbolic_paths"] == 1


# ---------------------------------------------------------------------------
# scripts/redteam/unified_attack.py — synthetic self-test in combined score
# ---------------------------------------------------------------------------

def test_synthetic_symbolic_result_excluded_from_combined_score():
    """The symbolic runner's constraints are a fixed toy system — it
    measures that Z3 runs, not binary resistance.  It carries
    synthetic_self_test so aggregators exclude it; folding it in added a
    constant 25/100 noise term to every combined security score."""
    from scripts.redteam.unified_attack import _compute_security_score, RedTeamReport
    report = RedTeamReport()
    report.symbolic_result = {
        "status": "completed", "recovery_rate": 0.75,
        "synthetic_self_test": True,
    }
    score, attacks = _compute_security_score(report)
    assert score is None
    assert attacks == 0


def test_real_symbolic_result_still_counted():
    from scripts.redteam.unified_attack import _compute_security_score, RedTeamReport
    report = RedTeamReport()
    report.symbolic_result = {"status": "completed", "recovery_rate": 0.5}
    score, attacks = _compute_security_score(report)
    assert score == pytest.approx(50.0)
    assert attacks == 1


def test_synthetic_symbolic_not_weakest_link():
    from scripts.redteam.unified_attack import _find_weakest_link, RedTeamReport
    report = RedTeamReport()
    report.symbolic_result = {
        "status": "completed", "recovery_rate": 1.0,
        "synthetic_self_test": True,
    }
    assert _find_weakest_link(report) == "no_attacks_ran"


def test_synthetic_symbolic_generates_no_recommendations():
    from scripts.redteam.unified_attack import _generate_recommendations, RedTeamReport
    report = RedTeamReport()
    report.angr_result = {"status": "completed"}
    report.symbolic_result = {
        "status": "completed", "path_count": 3,
        "synthetic_self_test": True,
    }
    recs = _generate_recommendations(report)
    assert not any("opaque predicates" in r for r in recs)


# ---------------------------------------------------------------------------
# Lane unavailability — honest non-measurement, never fabricated evidence
# ---------------------------------------------------------------------------

def test_unavailable_lanes_excluded_from_combined_score():
    """A lane whose tool is missing has produced NO measurement. Folding its
    zero-valued fields into the score would read as 'the attacker fully
    succeeded' — the most dangerous direction of measurement fraud. Only
    status=completed may count."""
    from scripts.redteam.unified_attack import _compute_security_score, RedTeamReport
    report = RedTeamReport()
    report.angr_result = {
        "attack": "angr", "status": "unavailable", "lane": "unavailable",
        "reason": "tool-missing",
    }
    report.llm_result = {
        "attack": "llm", "status": "unavailable", "lane": "unavailable",
        "reason": "tool-missing",
    }
    score, attacks = _compute_security_score(report)
    assert score is None
    assert attacks == 0


def test_unavailable_lane_never_becomes_weakest_link():
    from scripts.redteam.unified_attack import _find_weakest_link, RedTeamReport
    report = RedTeamReport()
    report.angr_result = {
        "attack": "angr", "status": "unavailable", "lane": "unavailable",
        "reason": "tool-missing",
    }
    assert _find_weakest_link(report) == "no_attacks_ran"


def test_unavailable_binary_lanes_still_recommend_tool_install():
    """The coverage-hole recommendation must survive the migration from
    None-returns to unavailability records — it keys off the honest record."""
    from scripts.redteam.unified_attack import _generate_recommendations, RedTeamReport
    report = RedTeamReport()
    for lane in ("angr", "ghidra", "binaryninja"):
        setattr(report, f"{lane}_result" if lane != "binaryninja" else "bninja_result", {
            "attack": lane, "status": "unavailable", "lane": "unavailable",
            "reason": "tool-missing",
        })
    recs = _generate_recommendations(report)
    assert any("INSTALL deobfuscation tools" in r for r in recs)


def test_llm_lane_without_provider_is_unavailable_not_completed(monkeypatch):
    """The static-AST fallback was measurement fraud: it reported
    status=completed with a fixed confidence of 0.1 and real function names
    although no LLM provider ever ran, and the fabricated 93/100 security
    score then entered build evidence as if measured. Pin the honest shape:
    unavailable, reasoned, and free of measurement keys."""
    import tempfile
    import os
    from scripts.redteam.llm_runner import run_llm_attack
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    out_dir = tempfile.mkdtemp()
    src = os.path.join(out_dir, "target.py")
    with open(src, "w") as f:
        f.write("def add(a, b):\n    return a + b\n")
    result = run_llm_attack(src, out_dir)
    assert result["status"] == "unavailable"
    assert result["lane"] == "unavailable"
    assert result["reason"] == "tool-missing"
    assert "intent_recovered" not in result
    assert "confidence_level" not in result
    assert "original_algorithm_guessed" not in result
    # and the fabricated measurement must not persist in the evidence file
    import json
    with open(os.path.join(out_dir, "llm_results.json")) as f:
        on_disk = json.load(f)
    assert on_disk["status"] == "unavailable"
    assert "confidence_level" not in on_disk


def test_report_carries_lanes_unavailable_rollup():
    """The aggregated report must state honestly which lanes could not
    measure — 'unavailable' is reported, not silently dropped or zero-filled."""
    from scripts.redteam.unified_attack import RedTeamReport
    report = RedTeamReport()
    report.lanes_unavailable = {"angr": "tool-missing", "llm": "network-unreachable"}
    d = report.to_dict()
    assert d["lanes_unavailable"] == {"angr": "tool-missing", "llm": "network-unreachable"}


def test_phase_redteam_wires_binary_path_to_orchestrator(monkeypatch, tmp_path):
    """stage_redteam received binary_path as a parameter but never forwarded
    it: unified_attack reads args.binary_path, which build.py only sets later
    for the attack-replay phase. Every binary lane therefore received None as
    its target even when the analysis tools were installed — the lanes could
    never measure anything. Pin the pass-through."""
    import types
    captured = {}

    def fake_run_redteam_attack(args):
        captured["binary_path"] = getattr(args, "binary_path", None)
        captured["payload"] = getattr(args, "payload", None)
        from scripts.redteam.unified_attack import RedTeamReport
        return RedTeamReport(timestamp=1.0)

    monkeypatch.setattr(
        "scripts.redteam.unified_attack.run_redteam_attack", fake_run_redteam_attack)

    from scripts.stages.stage_redteam import stage_redteam
    args = types.SimpleNamespace(red_team_output=str(tmp_path), payload=None)
    src = tmp_path / "payload.py"
    src.write_text("print('x')\n")
    args.payload = str(src)
    args_binary = tmp_path / "artifact.py"
    args_binary.write_text("print('y')\n")
    stage_redteam(args, str(args_binary), str(src))
    assert captured["binary_path"] == str(args_binary)


# ---------------------------------------------------------------------------
# scripts/lint/remove_pure_dead_statements.py — numpy is not pure
# ---------------------------------------------------------------------------

def test_numpy_calls_not_treated_as_pure():
    """`np.save` writes files, `np.random.shuffle` mutates in place, and any
    np.random call consumes RNG state — deleting the statement shifts the
    RNG stream for every later consumer.  The blanket np.* purity rule
    violated the module's own 'unknown calls are kept' doctrine."""
    import ast as _ast
    from scripts.lint.remove_pure_dead_statements import _is_pure_call
    for src in (
        "np.save('f.npy', arr)",
        "np.random.shuffle(x)",
        "np.random.permutation(10)",
        "np.copy(x)",
    ):
        node = _ast.parse(src, mode="eval").body
        assert _is_pure_call(node) is False, src


def test_genuinely_pure_calls_still_detected():
    import ast as _ast
    from scripts.lint.remove_pure_dead_statements import _is_pure_call
    # LA-669: len(x) is NOT provably pure for arbitrary x -- __len__ is a
    # user hook.  Purity requires provably-literal arguments.
    assert _is_pure_call(_ast.parse("len(x)", mode="eval").body) is False
    assert _is_pure_call(_ast.parse("len('abc')", mode="eval").body) is True
    assert _is_pure_call(_ast.parse("os.path.join('a', 'b')", mode="eval").body) is True


# ---------------------------------------------------------------------------
# scripts/exposure/metric.py — contiguous exposure keyed by data_hash
# ---------------------------------------------------------------------------

def test_contiguous_exposure_found_despite_differing_data_tokens():
    """Instrumentors record appearance with the plaintext bytes and
    disappearance with the encrypted bytes, so hash-keyed matching never
    paired them and every window reported zero contiguity.  Windows must
    match per (component, function) like the tracker's own duration."""
    from scripts.exposure.tracker import ExposureTracker
    from scripts.exposure.metric import PlaintextExposureMetric
    tracker = ExposureTracker()
    tracker.record_appearance("microjit", "f", b"microjit_plaintext")
    time.sleep(0.005)
    tracker.record_disappearance("microjit", "f", b"microjit_encrypted")
    metric = PlaintextExposureMetric(tracker)
    contiguous = metric._compute_max_contiguous_exposure()
    assert contiguous > 0
    assert contiguous == pytest.approx(
        tracker.get_exposure_duration("microjit", "f"), rel=0.5)


# ---------------------------------------------------------------------------
# scripts/attack_surface/enumerator.py — canonical CLI definitions invisible
# ---------------------------------------------------------------------------

def test_canonical_parser_add_argument_counts_as_cli_surface(tmp_path):
    """The old guard excluded the canonical `parser.add_argument` form, so
    whether a CLI definition was counted depended on the parser's VARIABLE
    NAME — and the project's own CLI was invisible to the scan."""
    from scripts.attack_surface.enumerator import AttackSurfaceEnumerator
    pkg = tmp_path / "cli_mod.py"
    pkg.write_text(
        "import argparse\n"
        "parser = argparse.ArgumentParser()\n"
        "parser.add_argument('--secret-flag')\n"
    )
    en = AttackSurfaceEnumerator(root_dir=str(tmp_path))
    entries = en._enumerate_cli_attack_surface()
    assert any("--secret-flag" in e.code_snippet for e in entries)


# ---------------------------------------------------------------------------
# scripts/lint/clean_unused_locals.py — multi-target assignment unbinding
# ---------------------------------------------------------------------------

def test_mixed_use_multi_target_assignment_is_not_dropped(tmp_path, monkeypatch):
    """`x = y = 5` with x unused but y used downstream: dropping the whole
    statement unbinds y and turns a working file into a NameError.  The
    pass must skip mixed-use multi-target assignments."""
    import scripts.lint.clean_unused_locals as cul
    target = tmp_path / "sample.py"
    target.write_text("def f():\n    x = y = 5\n    print(y)\n")
    monkeypatch.setattr(
        cul, "collect",
        lambda paths: {str(target): {(2, "x")}})
    # emulate: ruff flags x only; the tool must not touch the file
    import sys as _sys
    old_argv = _sys.argv
    try:
        _sys.argv = ["clean_unused_locals", str(target), "--apply"]
        cul.main()
    finally:
        _sys.argv = old_argv
    assert "x = y = 5" in target.read_text()


def test_fully_unused_multi_target_assignment_may_still_be_cleaned(tmp_path, monkeypatch):
    """When EVERY target is unused the statement is genuinely dead; the
    conservative guard must only protect mixed-use assignments."""
    import scripts.lint.clean_unused_locals as cul
    target = tmp_path / "sample2.py"
    target.write_text("def f():\n    x = y = 5\n    z = 1\n    print(z)\n")
    monkeypatch.setattr(
        cul, "collect",
        lambda paths: {str(target): {(2, "x"), (2, "y")}})
    import sys as _sys
    old_argv = _sys.argv
    try:
        _sys.argv = ["clean_unused_locals", str(target), "--apply"]
        cul.main()
    finally:
        _sys.argv = old_argv
    assert "x = y = 5" not in target.read_text()
    assert "print(z)" in target.read_text()
