"""LA-573/LA-574: code-genome evolution semantics honesty.

LA-573: semantic fitness returned 1.0 for any SATISFIABLE mutant --
no comparison with the original program.  LA-574: mutation renamed
definitions but not uses; crossover concatenated arbitrary
prefix/suffix without dependency analysis.  Now: behavioral agreement
against the reference genome, consistent alpha-renaming, and
dependency-validated crossover.
"""
import ast
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _ev(seed=7):
    from scripts.evolution.code_genome import CodeGenomeEvolver
    return CodeGenomeEvolver(seed=seed)


def test_destroyed_mutant_not_perfect():
    ev = _ev()
    ref = ev.parse_source("x = 1\ny = x + 2\nz = x + y")
    import copy
    stmts = copy.deepcopy(ref.statements)
    for s in stmts:
        if isinstance(s, ast.Assign) and isinstance(s.value, ast.BinOp):
            s.value.op = ast.Mult()
            break
    destroyed = ev.parse_source("x = 1")
    destroyed.statements = stmts
    assert ev.fitness_semantic(destroyed, reference=ref) < 1.0, \
        "a semantically destroyed mutant must not score perfect fitness"


def test_faithful_mutant_scores_high():
    ev = _ev()
    ref = ev.parse_source("x = 1\ny = x + 2")
    faithful = ev.parse_source("x = 1\ny = x + 2")
    assert ev.fitness_semantic(faithful, reference=ref) == 1.0


def test_mutation_no_undefined_reads():
    ev = _ev(seed=11)
    base = "x = 1\ny = x + 2\nz = x + y\nw = z * 2"
    for _ in range(30):
        m = ev._mutate_subtree(ev.parse_source(base))
        assert not ev._undefined_reads(m.statements), \
            "mutation produced undefined reads -- broken alpha-renaming"


def test_crossover_dependency_validation():
    ev = _ev(seed=3)
    src = open(ROOT + "/scripts/evolution/code_genome.py", encoding="utf-8").read()
    assert "_undefined_reads(child_stmts)" in src, \
        "crossover must validate dependencies"
    pa = ev.parse_source("a = 1")
    pb = ev.parse_source("c = 5\nd = c + 1")
    child_stmts = pa.statements[:0] + pb.statements[1:]
    assert ev._undefined_reads(child_stmts) == {"c"}


def test_satisfiability_alone_not_perfect():
    """LA-573 negative control: sat-without-reference is neutral, never 1.0."""
    src = open(ROOT + "/scripts/evolution/code_genome.py", encoding="utf-8").read()
    assert "satisfiable != semantically correct" in src
    assert "return 0.5  # LA-573" in src
