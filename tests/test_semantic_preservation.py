import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import z3


class TestSemanticPreservationProver:
    """
    TestSemanticPreservationProver
    
    Positive test cases for semanticpreservationprover.
    """
    @pytest.fixture(autouse=True)
    def _setup(self):
        from scripts.proofs.semantic_preservation import SemanticPreservationProver
        self.prover = SemanticPreservationProver(timeout_ms=10000)

    def test_variable_renaming_equivalence(self):
        before = "def f(x):\n    y = x + 1\n    return y\n"
        after = "def f(a):\n    b = a + 1\n    return b\n"
        result = self.prover.prove_variable_renaming(before, after)
        assert result.equivalent is True

    def test_expression_substitution_equivalence(self):
        before = "def f(x):\n    return x * 2\n"
        after = "def f(x):\n    return x + x\n"
        result = self.prover.prove_expression_substitution(before, after)
        assert result.equivalent is True

    def test_nonequivalent_transformation(self):
        before = "def f(x):\n    return x + 1\n"
        after = "def f(x):\n    return x * 2\n"
        result = self.prover.prove_equivalence(before, after, "test_noneq")
        assert result.equivalent is False

    def test_commutative_addition(self):
        before = "def f(x, y):\n    a = x + y\n    return a\n"
        after = "def f(x, y):\n    a = y + x\n    return a\n"
        result = self.prover.prove_equivalence(before, after, "add_commute")
        assert result.equivalent is True

    def test_commutative_reordering(self):
        source = "a = x\na = y\n"
        result = self.prover.prove_commutative_reordering(source, "x", "y")
        assert result.equivalent is True

    def test_identical_sources(self):
        source = "def f(x):\n    return x\n"
        result = self.prover.prove_equivalence(source, source, "identical")
        assert result.equivalent is True

    def test_proof_collection(self):
        self.prover.prove_equivalence("x = 1", "x = 1", "test")
        stats = self.prover.get_stats()
        assert stats["total"] >= 1
        assert stats["equivalent"] >= 1

    def test_to_certificate_dict(self):
        before = "def f(x):\n    return x + 1\n"
        after = "def f(x):\n    return x + 1\n"
        result = self.prover.prove_equivalence(before, after, "cert_test")
        cert = result.to_certificate_dict()
        assert cert["equivalent"] is True
        assert cert["transformation"] == "cert_test"

    def test_smt_formula_construction(self):
        import ast
        from scripts.validation.ast_to_smt import ASTToSMT
        # LA-1299: satisfiability of the formula is nearly vacuous -- a
        # trivially-True formula (exactly what a return-only function
        # produces BY DESIGN, since return values constrain nothing and are
        # compared across translations by the prover) is always sat.  The
        # correctness property is CONSTRAINING POWER: assignments must bind
        # their SSA versions, so conjoining a contradiction must flip the
        # formula to UNSAT.
        tree = ast.parse("x = 5\n", mode="exec")
        translator = ASTToSMT()
        formula = translator.translate(tree)
        assert formula is not None
        solver = z3.Solver()
        solver.add(formula)
        assert solver.check() == z3.sat
        # constraining power: the model must assign SOME variable the value 5
        model = solver.model()
        # as_long() covers both Int and BitVec numerals -- the SSA variables
        # are BitVec-sorted, so is_int_value() would vacuously filter all.
        def _long(v):
            try:
                return v.as_long()
            except Exception:
                return None
        assigned = [d for d in model.decls() if _long(model[d]) == 5]
        assert assigned, \
            "the translation of x = 5 does not constrain any variable to 5 -- vacuous"
        # contradiction witness: negating the constraint must be UNSAT
        var = assigned[0]()
        solver.push()
        solver.add(var != 5)
        assert solver.check() == z3.unsat, \
            "the assignment formula fails to constrain its SSA version"
        solver.pop()

    def test_prover_rejects_semantic_change(self):
        before = "def f(x):\n    if x > 0:\n        return x\n    return 0\n"
        after = "def f(x):\n    if x > 0:\n        return 0\n    return x\n"
        result = self.prover.prove_equivalence(before, after, "logic_change")
        assert result.equivalent is False


class TestBareSnippetSoundness:
    """SAT-as-equivalence hole (fixed): bare assignments must NEVER be
    proven equivalent by mere joint-SAT. x=a+b vs x=a-b agree at b=0
    but differ elsewhere — verdict must be False."""

    @pytest.fixture(autouse=True)
    def _setup(self):
        from scripts.proofs.semantic_preservation import (
            SemanticPreservationProver,
        )
        self.prover = SemanticPreservationProver(timeout_ms=10000)

    def test_bare_different_ops_not_equivalent(self):
        r = self.prover.prove_equivalence("x = a + b", "x = a - b")
        assert r.equivalent is False

    def test_bare_identical_is_equivalent(self):
        r = self.prover.prove_equivalence("x = a + b", "x = a + b")
        assert r.equivalent is True

    def test_function_commuted_addition_equivalent(self):
        r = self.prover.prove_equivalence(
            "def f(a, b): return a + b", "def f(a, b): return b + a")
        assert r.equivalent is True

    def test_function_different_ops_not_equivalent(self):
        r = self.prover.prove_equivalence(
            "def f(a, b): return a + b", "def f(a, b): return a - b")
        assert r.equivalent is False
