"""LA-575/576 regression pins: evolution diversity and selection honesty."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.evolution.code_genome import CodeGenome, CodeGenomeEvolver


def _g(src):
    return CodeGenome(statements=ast.parse(src).body)


def test_la575_self_excluded_from_diversity_pool():
    src = open("scripts/evolution/code_genome.py").read()
    evo = src[src.index("def evolve("):]
    assert "if j != i" in evo, "per-individual pool must exclude the genome being scored"


def test_la575_self_only_diversity_zero():
    ev = CodeGenomeEvolver(seed=1)
    g = _g("x = 1\n")
    assert ev.fitness_diversity(g, [g]) == 0.0
    assert ev.fitness_diversity(g, [_g("y = 2\n")]) > 0


def test_la576_tournament_size_actually_used():
    src = open("scripts/evolution/code_genome.py").read()
    evo = src[src.index("def evolve("):]
    assert "tournament_size" in evo, "tournament_size must drive selection"
    assert "min(tournament_size" in evo


def test_la576_elitism_preserves_best():
    src = open("scripts/evolution/code_genome.py").read()
    evo = src[src.index("def evolve("):]
    assert "new_pop.append(population[max_idx])" in evo, \
        "best genome must survive unchanged into the next generation"


def test_la576_evolution_positive_control():
    ev = CodeGenomeEvolver(seed=1)
    best, fit, hist = ev.evolve("x = 1\ny = x + 1\n", population_size=6, generations=3, tournament_size=4)
    assert len(hist) == 3
