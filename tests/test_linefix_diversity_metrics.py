"""LA-448/449/453/454/457 regression pins."""
import ast
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402


# ---- LA-448 ----

def test_child_seed_deterministic_across_processes():
    code = ("import hashlib\n"
            "code_a = 'x = 1'\n"
            "print(int.from_bytes(hashlib.sha256(code_a.encode()).digest()[:4], 'big'))\n")
    outs = set()
    for _ in range(3):
        r = subprocess.run([sys.executable, "-c", code],
                           capture_output=True, text=True)
        outs.add(r.stdout.strip())
    assert len(outs) == 1


def test_no_builtin_hash_for_seeds():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "diversity",
                            "guided_generator.py")).read()
    assert "hash(code_a)" not in src
    assert "hash(open(" not in src


# ---- LA-449 ----

def test_fitness_fallback_differentiates(tmp_path):
    from scripts.diversity.guided_generator import (
        GuidedDiversityGenerator)
    base = tmp_path / "base.py"
    base.write_text("x = 1\nprint(x)\n")
    identical = tmp_path / "same.py"
    identical.write_text("x = 1\nprint(x)\n")
    divergent = tmp_path / "diff.py"
    divergent.write_text(
        "x = 1\nfor i in range(10):\n    if i % 2:\n        print(i + x)\n")
    invalid = tmp_path / "bad.py"
    invalid.write_text("def broken(:\n")
    gen = GuidedDiversityGenerator(population_size=2, generations=1)
    scores = gen._evaluate_population(
        [str(identical), str(divergent), str(invalid)], str(base), None)
    assert scores[2] == 0.0  # invalid
    assert scores[1] > scores[0] > 0.0  # divergent beats identical beats invalid


# ---- LA-453 ----

def test_matrix_marks_invalid_pairs(tmp_path):
    from scripts.diversity.metrics import compute_diversity_matrix
    good = tmp_path / "g.py"
    good.write_text("x = 1\n")
    bad = tmp_path / "b.py"
    bad.write_text("def broken(:\n")
    matrix = compute_diversity_matrix([str(good), str(bad)])
    assert (0, 1) in matrix, "invalid pair silently dropped"
    assert matrix[(0, 1)]["valid"] is False


def test_compare_all_reports_invalid_count(tmp_path):
    from scripts.diversity.metrics import DiversityMetrics
    good = tmp_path / "g.py"
    good.write_text("x = 1\n")
    good2 = tmp_path / "g2.py"
    good2.write_text("x = 2\n")
    bad = tmp_path / "b.py"
    bad.write_text("def broken(:\n")
    out = DiversityMetrics().compare_all(
        [str(good), str(good2), str(bad)])
    assert out["num_invalid_pairs"] == 2
    assert out["num_valid_pairs"] == 1
    assert out["mean_diversity"] is not None


# ---- LA-454 ----

def test_missing_file_is_not_max_dissimilarity(tmp_path):
    from scripts.diversity.metrics import compute_bytecode_similarity
    good = tmp_path / "g.py"
    good.write_text("x = 1\n")
    with pytest.raises(ValueError, match="cannot be measured"):
        compute_bytecode_similarity(str(good), str(tmp_path / "missing.py"))


def test_uncompilable_is_not_a_score(tmp_path):
    from scripts.diversity.metrics import compute_bytecode_similarity
    good = tmp_path / "g.py"
    good.write_text("x = 1\n")
    bad = tmp_path / "b.py"
    bad.write_text("def broken(:\n")
    with pytest.raises(ValueError):
        compute_bytecode_similarity(str(good), str(bad))


def test_valid_inputs_still_score(tmp_path):
    from scripts.diversity.metrics import compute_bytecode_similarity
    a = tmp_path / "a.py"
    a.write_text("x = 1\nprint(x)\n")
    assert compute_bytecode_similarity(str(a), str(a)) == 1.0


# ---- LA-457 ----

def test_loop_nesting_tracked():
    from scripts.diversity.uarch_diversity import (
        MicroarchitecturalDiversityGenerator)
    u = MicroarchitecturalDiversityGenerator.__new__(
        MicroarchitecturalDiversityGenerator)
    deep = "for a in x:\n    for b in y:\n        for c in z:\n            pass\n"
    stats = u._compute_ast_stats(ast.parse(deep))
    assert stats["max_nesting"] == 3
    flat = u._compute_ast_stats(ast.parse("x = 1\n"))
    assert flat["max_nesting"] == 0
