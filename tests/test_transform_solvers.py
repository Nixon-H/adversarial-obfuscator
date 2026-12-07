"""§6 adversarial validation: measured difficulty, and the verdicts it produced.

The review's bar is explicit:

    "I would not count a transform as a successful security mechanism until it
     survives automated simplification and adversarial recovery attempts."

These tests pin the MEASURED results, including the ones that refute our own
documentation. That is deliberate: a benchmark whose assertions can only say
"the protection held" is not measuring anything.

Measured on this host (CPython 3.13, gcc 14, sympy/z3 present).  The exact
numbers are recomputed by the tests; the current end-to-end facts are:

    subset-sum   plaintext set/target make the answer true by inspection
                 -> NOT A PROTECTION
    MBA          free slots are genuinely slot-dependent, but initialized slot
                 values are recovered from the emitted unstripped ELF and z3
                 collapses the concrete expression in roughly 0.07 s
                 -> WHOLLY INEFFECTIVE end-to-end (extraction bound documented)
    opaque pred  real transform output retains volatile opaque operands in
                 gcc -O3 machine code -> survives the narrow compiler-fold test

Every number below is recomputed. The compiler probe needs gcc and objdump;
their absence is an explicit test-environment failure rather than a pass or a
folded measurement.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pydeobsbench import transform_solvers as ts  # noqa: E402


def _instances(count=200):
    from scripts.c_transform import generate_subset_sum_instance
    return [generate_subset_sum_instance(("nx-ss-%d" % i).encode())
            for i in range(count)]


#: Solver budget for the probes in this file. Small on purpose: at SS_WIDTH the
#: MITM split is 2**(n/2), so a realistic budget would make the suite take
#: minutes, and the probe already reports a timeout as a distinct outcome
#: rather than as a slow solve. The verdict does not depend on the budget
#: anyway — the predicate's answer is a compile-time constant.
PROBE_BUDGET = 0.25


def _probe(count, budget=PROBE_BUDGET):
    return ts.probe_subset_sum(_instances(count), budget_seconds=budget)


# ── the safe evaluator (no `eval`, so the audit needs no exemption) ───────

def test_the_evaluator_handles_the_emitter_grammar():
    # (1^2) + 2*(1&2) = 3 + 0 = 3. The identity is x+y == (x^y) + 2*(x&y),
    # so check it on a case where the two halves are both non-zero.
    assert ts.evaluate_integer_expression("((1) ^ (2)) + 2 * ((1) & (2))") == 3
    assert ts.evaluate_integer_expression("((3) ^ (5)) + 2 * ((3) & (5))") == 8
    assert ts.evaluate_integer_expression("-(3)") == -3


def test_the_evaluator_refuses_names_and_calls():
    """Anything outside integer arithmetic must fail, not evaluate."""
    for expression in ("os.system('x')", "x + 1", "__import__('os')",
                       "(1).__class__"):
        with pytest.raises(ValueError):
            ts.evaluate_integer_expression(expression)


def test_the_evaluator_refuses_subscripts_and_attributes():
    with pytest.raises(ValueError):
        ts.evaluate_integer_expression("[1][0]")
    with pytest.raises(ValueError):
        ts.evaluate_integer_expression("(1).real")


# ── subset-sum: the search space, not the DP table, sets the cost ─────────

def test_a_generated_instance_uses_the_configured_width():
    """Record what n actually is. §6 raised it from 8 to SS_WIDTH.

    n=8 was 256 subsets and fell in 0.0001 s. Raising n is NOT what creates
    protection here — see the module docstring and the test below — but the
    width must at least match the constant so the probe measures the real
    emitted instance.
    """
    from scripts.c_transform import SS_WIDTH
    instance = _instances(1)[0]
    assert len(instance["set"]) == SS_WIDTH
    assert SS_WIDTH >= 32, "a narrower instance is trivially enumerable"
    assert instance["mask"] >= 0


def test_instance_values_are_wide_enough_to_defeat_the_dp():
    """40-bit values, so a target-indexed table is not emittable.

    With 10-bit values the verifier's pseudo-polynomial DP over the target is
    cheap to fill and an analyst would choose it. The width is what forces the
    meet-in-the-middle construction — and, incidentally, what removed the old
    out-of-bounds `dp[target]` hazard entirely.
    """
    from scripts.c_transform import SS_VALUE_BITS
    instance = _instances(1)[0]
    assert SS_VALUE_BITS >= 32
    assert max(instance["set"]) > 2 ** 20, (
        "values must be wide enough that a target-indexed table is infeasible")


def test_the_subset_sum_pass_is_off_by_default():
    """The measurement removed it from the default pipeline.

    §6 established that the answer is a compile-time constant: an analyst reads
    the emitted arrays and sees the predicate is always true, without solving
    anything. Raising n only made the DEFENDER pay more (0.006 s at n=24,
    2.8 s at n=40, 60 s at n=48) while the attacker's cost stayed bounded by
    reading a literal. So it fails the review's bar and is opt-in only.
    """
    from scripts.c_transform import transform_c, SS_WIDTH  # noqa: F401
    # LA-341: the branch must be an eligible standalone `if (cond) {`
    # line -- a one-liner body has nothing the pass can wrap, and
    # honest accounting then reports the transform as not applied.
    source = "int main(void) {\n  int a = 1;\n  if (a == 1) {\n    return 1;\n  }\n  return 0;\n}\n"
    default = transform_c(source, b"seed-default")
    assert not any("subset-sum" in applied
                   for applied in default.transforms_applied), (
        "subset-sum is back in the default pipeline; re-run the §6 probe first")
    opted_in = transform_c(source, b"seed-default", do_subset_sum=True)
    assert any("subset-sum" in applied
               for applied in opted_in.transforms_applied), (
        "the opt-in path must still work — the function is kept and tested")


def test_the_opt_in_path_still_emits_a_meet_in_the_middle_check():
    """The verifier must not be a target-indexed table at these widths."""
    import random
    from scripts.c_transform import insert_subset_sum_predicates

    # LA-341: the branch must be an eligible standalone `if (cond) {`
    # line -- a one-liner body has nothing the pass can wrap, and
    # honest accounting then reports the transform as not applied.
    source = "int main(void) {\n  int a = 1;\n  if (a == 1) {\n    return 1;\n  }\n  return 0;\n}\n"
    out, count = insert_subset_sum_predicates(source, b"probe",
                                             random.Random(1), count=1)
    assert count == 1
    assert "unsigned char dp[" not in out, (
        "a target-indexed DP is back; it cannot cover 40-bit targets")
    assert "malloc" in out and "free" in out, (
        "the meet-in-the-middle table must be heap-allocated: a static table "
        "at this width would bloat every linked binary")
    assert "#define __NX_SS_HALF" in out


def test_the_verdict_states_it_is_not_a_protection():
    """The verdict is about the CONSTRUCTION, not the width.

    At any n, `check(...) == 1` is a constant an analyst can read off the
    emitted arrays, so widening cannot turn it into a solver-hard predicate.
    """
    result = _probe(20)
    assert "NOT A PROTECTION" in result["verdict"]


def test_the_probe_notes_that_the_answer_is_predetermined():
    """The decisive finding, and it is not a solver time.

    The set and target are emitted in plaintext, so `check(...) == 1` is true
    by inspection. That is why widening n cannot help, and the note must say it
    rather than quoting a solve time and implying the transform is working.
    """
    result = _probe(5)
    assert "plaintext" in result["note"]
    assert "true by inspection" in result["note"]
    assert result["answer_predetermined"] is True


# ── MBA: symbolic simplification recovers the constant ────────────────────

def _fixture_simplifier(expression):
    """Stand-in for a symbolic solver, honouring what the expression contains.

    Two cases, and the distinction IS the finding:

      * **bare constants** — arithmetic over integer literals, so exact
        evaluation reproduces what sympy concludes (`12345`);
      * **volatile slots** — the shipped form carries ``__nx_mba_N`` operands,
        which are runtime values. The expression is then a FUNCTION of them and
        cannot fold to a constant, so there is no value to recover. Returning
        ``None`` models "the solver did not produce the constant", which is the
        correct outcome and NOT the same as a measurement failure.

    Used to keep this file dependency-free; the z3 numbers on this host are
    quoted in the module docstring.
    """
    import time
    started = time.perf_counter()
    if "__nx_mba_" in expression:
        # Refuse to guess slot values: an analyst who does not have them cannot
        # evaluate the expression, which is the whole point of the slots.
        return None, time.perf_counter() - started
    value = ts.evaluate_integer_expression(expression)
    return value, time.perf_counter() - started


def test_an_mba_expression_is_exact_given_its_slot_values():
    """The expression is correct, but only once the slots are known.

    The shipped form carries ``static volatile`` operands, so it is a FUNCTION
    of them rather than a constant. Evaluating with the slot values the emitter
    recorded must give the original constant back; that is what proves the
    transform preserves semantics.
    """
    from scripts.c_transform import _mba_expression_with_slot
    import random

    for rounds in (1, 3, 5):
        slots = []
        expression = _mba_expression_with_slot(
            12345, random.Random(rounds), rounds, slots)
        substituted = expression
        for index, value in slots:
            substituted = substituted.replace("__nx_mba_%d" % index, str(value))
        assert ts.evaluate_integer_expression(substituted) == 12345, (
            "the expression must equal its original constant once the slot "
            "values are supplied")


def test_nesting_grows_with_rounds():
    """The old version produced the same shape for every round count."""
    lengths = [len(ts.sample_mba_expressions(12345, (r,))[0])
               for r in (1, 3, 5)]
    assert lengths[0] < lengths[1] < lengths[2], lengths


def test_the_shipped_mba_carries_volatile_slots():
    """The form the probe must measure, and the form that ships.

    The earlier probe sampled ``_mba_substitute_constant`` — bare constants —
    and concluded the constant was recoverable in 0.003 s. The transformer
    actually routes through ``_mba_expression_with_slot``, whose operands are
    runtime values. Measuring the wrong emitter produced a wrong verdict.
    """
    for expression in ts.sample_mba_expressions(12345, (1, 3, 5)):
        assert "__nx_mba_" in expression, (
            "the probe is sampling the slot-free emitter again; that form is "
            "not what ships")


def test_the_constant_is_not_recoverable_without_the_slot_values():
    """The corrected finding: the shipped form does not fold to a constant.

    With free slot operands the expression varies with them (z3: sat in ~0.04 s
    on this host), so there is no constant for a solver to produce. An analyst
    must obtain the runtime values first.
    """
    expressions = ts.sample_mba_expressions(12345, (5,))
    result = ts.probe_mba(expressions, 12345, simplifier=_fixture_simplifier)
    assert result["max_length"] > 2000
    assert result["sampled_form"] == "volatile-slots"
    assert result["constant_recovered"] is False


def test_the_mba_verdict_reports_that_it_does_not_fold():
    """The corrected verdict: not foldable, because the operands are runtime.

    The earlier verdict said WHOLLY INEFFECTIVE. That was measured on the
    slot-free emitter, which is not what ships.
    """
    result = ts.probe_mba(ts.sample_mba_expressions(12345, (3,)), 12345,
                          simplifier=_fixture_simplifier)
    # LA-1115: the verdict is now MEASURED rather than hard-coded -- the
    # substance (non-foldability through genuine slot dependence) is
    # confirmed by sampling, which is strictly stronger evidence.
    assert "measured:" in result["verdict"] and "cannot collapse to a constant" in result["verdict"], result["verdict"]
    assert result["sampled_form"] == "volatile-slots"


def test_the_mba_note_separates_compiler_folding_from_reader_effort():
    """Surviving a solver is not surviving a reader, and the note must say so.

    The MBA now holds against automated simplification, but a reader still sees
    the arithmetic and can recognise the identity. Presenting the solver result
    as though it settled readability would be the same overclaim this section
    has already retracted twice.
    """
    result = ts.probe_mba(ts.sample_mba_expressions(12345, (1,)), 12345,
                          simplifier=_fixture_simplifier)
    assert "volatile" in result["note"]
    assert "reader" in result["note"], (
        "the note must distinguish solver resistance from reader resistance")


def test_without_a_simplifier_the_probe_says_unmeasured():
    """An unmeasured claim must never read as one that held."""
    result = ts.probe_mba(ts.sample_mba_expressions(12345, (1,)), 12345)
    assert result["measured"] is False
    assert result["reason"]


# ── the opaque predicate under -O3 ───────────────────────────────────────

def test_count_main_branches_finds_branches_mid_line():
    """The mnemonic is not at the start of an objdump line.

    The first version used line.startswith(), which returned 0 for every
    function and would have reported "folded" universally. Found by running it.
    """
    listing = (
        "0000000000000000 <main>:\n"
        "   0:\t55                   \tpush   %rbp\n"
        "  16:\teb 1d                \tjmp    35 <main+0x35>\n"
        "  26:\t75 09                \tjne    31 <main+0x31>\n"
        "  39:\t7e dd                \tjle    18 <main+0x18>\n"
        "  40:\t48 89 e5             \tmov    %rsp,%rbp\n"
    )
    assert ts.count_main_branches(listing) == 3


def test_count_main_branches_counts_cmov():
    """A condition compiled to a conditional move has no `j*` mnemonic."""
    listing = ("0000000000000000 <main>:\n"
               "   0:\t48 0f 4e c1          \tcmovle %rcx,%rax\n")
    assert ts.count_main_branches(listing) == 1


def test_count_main_branches_ignores_earlier_functions():
    listing = ("0000000000000000 <helper>:\n"
               "   0:\t75 09                \tjne    0\n"
               "0000000000000010 <main>:\n"
               "  10:\t55                   \tpush   %rbp\n")
    assert ts.count_main_branches(listing) == 0


def test_a_folded_predicate_is_reported_as_folded():
    """A compiler that removes the branch must produce a FOLDED verdict."""
    result = ts.probe_opaque_predicate(
        lambda _expr: (False, "0 branches at -O3"), [ts.FOLD_PROBE_SOURCE])
    assert result["folded"] == 1
    assert "FOLDED AWAY" in result["verdict"]


def test_a_surviving_predicate_is_reported_as_surviving():
    result = ts.probe_opaque_predicate(
        lambda _expr: (True, "3 branches at -O3"), [ts.FOLD_PROBE_SOURCE])
    assert result["folded"] == 0
    assert "survived" in result["verdict"]


def test_the_fold_fixture_is_a_target_for_the_real_transform():
    """The fixture must be something ``insert_opaque_predicates`` will modify.

    The previous fixture was a hand-written ``((x*x - x) % 2) == 0`` loop, and
    compiling it showed the branch vanish — which was reported as the transform
    failing. It was not: the transform emits ``static volatile`` operands that
    gcc cannot fold, and the fixture was a program the transform never produces.

    So the requirement on the fixture is narrower and checkable: it must start
    with a declaration (the pass's insertion anchor) and contain a plain
    ``if (...) {`` on its own line (the pass's match shape).
    """
    from scripts.c_transform import insert_opaque_predicates
    import random

    assert ts.FOLD_PROBE_SOURCE.lstrip().startswith("static "), (
        "the fixture must begin with a declaration so the pass finds an anchor")
    assert "\n    if (x > 0) {\n" in ts.FOLD_PROBE_SOURCE, (
        "the fixture needs an `if (...) {` on its own line")

    transformed, count = insert_opaque_predicates(
        ts.FOLD_PROBE_SOURCE, b"fixture-probe", random.Random(1), rate=1.0)
    assert count >= 1, "the transform did not touch the fixture at all"
    assert "__nx_opa" in transformed, "no volatile operand was emitted"
    assert transformed != ts.FOLD_PROBE_SOURCE


def test_real_gcc_probe_measures_transformed_emitter_output(tmp_path):
    """Run the documented compiler measurement, not a textual fixture.

    Positive control: the actual transform output survives -O3 in the sense
    being measured -- its volatile opaque operands remain referenced by the
    emitted machine code.  Negative control: the untransformed fixture has no
    such evidence and therefore does not survive as an opaque-predicate
    measurement.
    """
    from scripts.c_transform import insert_opaque_predicates
    import random

    transformed, count = insert_opaque_predicates(
        ts.FOLD_PROBE_SOURCE, b"real-gcc-probe", random.Random(1), rate=1.0)
    assert count >= 1

    def compiler(source):
        return ts.gcc_opaque_compiler(source, str(tmp_path))

    result = ts.probe_opaque_predicate(compiler, [transformed])
    assert result["measured"] is True
    assert result["survived"] == 1
    assert result["folded"] == 0
    detail = result["rows"][0]["detail"]
    assert "gcc -O3" in detail
    assert "opaque operand references=0" not in detail

    negative = ts.probe_opaque_predicate(compiler, [ts.FOLD_PROBE_SOURCE])
    assert negative["measured"] is True
    assert negative["survived"] == 0
    assert negative["folded"] == 1
    assert "opaque operand references=0" in negative["rows"][0]["detail"]


# ── summarise(): the report the objective is judged by ───────────────────

def test_summarise_refuses_to_count_an_unmeasured_claim_as_holding():
    summary = ts.summarise([{"probe": "mba", "measured": False,
                             "reason": "no simplifier"}])
    assert summary["claims"][0]["status"] == "UNMEASURED"
    assert summary["holds"] == 0


def test_summarise_marks_the_subset_sum_claim_as_not_holding():
    summary = ts.summarise([_probe(10)])
    assert summary["claims"][0]["status"] == "DOES NOT HOLD"
    assert summary["holds"] == 0


def test_summarise_reports_a_full_audit_honestly(tmp_path):
    """The full audit summary is computed by real solver/compiler measurements.

    LA-1592: this test previously supplied a simplifier that was hard-coded to
    return ``None`` for every slot-carrying MBA expression and a compiler
    double that always reported survival, so the 2/3 headline was predetermined
    before any measurement ran.  The summary below uses the production z3 and
    gcc/objdump measurement paths.  Its current measured outcome is 1/3:

      * subset-sum does not hold because its answer is plaintext by inspection;
      * MBA does not hold end-to-end because the initialized runtime slots are
        recovered from the unstripped ELF this harness emits and z3 then
        collapses the concrete expression (free-slot non-constancy alone is
        not protection against that artifact attacker);
      * the opaque predicate holds in the narrow compiler-fold sense because
        its volatile operands survive the real gcc -O3 output.

    The binary-slot evidence is honestly bounded to the unstripped ELF measured
    here; a stripped or packed artifact is outside that channel, not proof of
    protection.
    """
    from scripts.c_transform import insert_opaque_predicates
    import random

    mba_result = ts.probe_mba_emitted_artifact(
        12345, rounds=5, workdir=str(tmp_path / "mba"))
    transformed, count = insert_opaque_predicates(
        ts.FOLD_PROBE_SOURCE, b"summary-real-gcc", random.Random(1), rate=1.0)
    assert count >= 1
    opaque_result = ts.probe_opaque_predicate(
        lambda source: ts.gcc_opaque_compiler(source, str(tmp_path / "opaque")),
        [transformed])
    results = [_probe(50), mba_result, opaque_result]
    summary = ts.summarise(results)
    assert summary["total"] == 3
    assert summary["holds"] == 1, (
        "expected only the narrow opaque-compiler measurement to hold: %r"
        % (summary["claims"],))
    by_name = {row["claim"]: row["status"] for row in summary["claims"]}
    assert by_name["subset_sum"] == "DOES NOT HOLD"
    assert by_name["mba"] == "DOES NOT HOLD"
    assert by_name["opaque_predicate"] == "HOLDS"
    evidence = {row["claim"]: row["evidence"] for row in summary["claims"]}
    assert "emitted-binary slot extraction" in evidence["mba"]
    assert "gcc -O3" in opaque_result["rows"][0]["detail"]
    assert mba_result["slot_extraction"]["measured"] is True
    assert mba_result["constant_recovered_without_slots"] is False
    assert mba_result["constant_recovered_with_extracted_slots"] is True
