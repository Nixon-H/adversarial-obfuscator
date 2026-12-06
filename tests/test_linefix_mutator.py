"""LA-736/LA-738: soundness mutations must be known-incorrect.

LA-736: dead-code insertions and commutative-operand swaps are
semantics-PRESERVING -- certifying them as incorrect inverts the
soundness harness.  LA-738: the string fallback appended its closing
paren at the end of the entire source -- malformed text.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_commutative_ops_not_swapped():
    src = open(ROOT + "/scripts/proof_soundness/mutator.py", encoding="utf-8").read()
    assert "noncommutative = (ast.Sub" in src, \
        "swapping a+b to b+a preserves semantics -- that was LA-736"


def test_dead_code_strategy_removed():
    src = open(ROOT + "/scripts/proof_soundness/mutator.py", encoding="utf-8").read()
    # active strategy entries are 'self._mutate_x,' lines -- comments
    # explaining the removal do not count
    import re
    active = re.findall(r"^(\s+)(self\._mutate_\w+),\s*$", src, re.MULTILINE)
    names = [n for _, n in active]
    assert "self._mutate_insert_dead_code" not in names, \
        "semantics-preserving dead code cannot certify incorrectness"


def test_malformed_negation_fallback_gone():
    src = open(ROOT + "/scripts/proof_soundness/mutator.py", encoding="utf-8").read()
    assert 'source.replace("if ", "if not (", 1) + ")"' not in src, \
        "end-of-source parenthesization was malformed -- that was LA-738"


def test_generated_mutations_oracle_falsifiable():
    """Every generated mutation must be behaviorally incorrect."""
    from scripts.proof_soundness.mutator import ProofMutationEngine
    from scripts.proof_soundness.oracle import TransformationOracle
    m = ProofMutationEngine(seed=1)
    o = TransformationOracle(random_inputs=15)
    src = "def f(x):\n    return x - 3\n"
    muts = m.generate_mutations(src, count=4)
    assert muts, "mutations must still generate"
    bad = [mu for mu in muts if not o.is_truly_different(src, mu)]
    assert not bad, f"semantics-preserving mutations certified: {bad[:1]}"
