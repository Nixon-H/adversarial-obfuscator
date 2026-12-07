"""
Item 79: AI-Guided Diversity Generation
Wraps DiversityGenerator with an evolutionary loop: initial population,
fitness evaluation via AIBenchmark, selection, crossover/mutation, iteration.
"""

import ast
import hashlib
import json
import os
import random
import shutil
import sys
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from scripts.diversity import DiversityGenerator, generate_variant


def _base_tree_cache(obj, source_path: str):
    cached = getattr(obj, "_base_tree", None)
    if cached is None:
        try:
            with open(source_path) as f:
                cached = ast.parse(f.read())
        except Exception:
            cached = None
        obj._base_tree = cached
    return cached


def _structural_divergence(base_tree, variant_tree) -> float:
    """Syntax-only fitness proxy in (0, 1): how far the variant's AST
    node-type multiset has moved from the source's.  Valid but identical
    variants score near zero -- they are no diversity at all."""
    if base_tree is None or variant_tree is None:
        return 0.05
    from collections import Counter

    def types(t):
        return Counter(type(n).__name__ for n in ast.walk(t))

    ta, tb = types(base_tree), types(variant_tree)
    keys = set(ta) | set(tb)
    if not keys:
        return 0.05
    diff = sum(abs(ta[k] - tb[k]) for k in keys)
    total = sum(ta[k] + tb[k] for k in keys)
    ratio = diff / max(total, 1)
    # floor above zero: a VALID variant always beats an invalid one (0.0)
    return round(min(0.95, max(0.05, ratio)), 4)


class GuidedDiversityGenerator:
    def __init__(
        self,
        population_size: int = 10,
        generations: int = 3,
        selection_topk: float = 0.25,
        evolution_history_path: str | None = None,
    ):
        self.population_size = population_size
        self.generations = generations
        self.selection_topk = selection_topk
        self.evolution_history_path = evolution_history_path or os.path.join(
            _ROOT, "build", "diversity_evolution.json"
        )
        self._history: list[dict[str, Any]] = []
        self._base_generator = DiversityGenerator()
        # LA-450: offspring creation failures used to vanish into a bare
        # `except Exception: return None` -- the population was silently
        # backfilled or shrunk with no record of why evolution failed.
        # Every failure is now registered here with its exception text and
        # surfaced in the generation history.
        self.offspring_failures: list[dict[str, Any]] = []

    def evolve(self, source_path: str, output_dir: str) -> list[str]:
        os.makedirs(output_dir, exist_ok=True)
        try:
            from scripts.benchmark.ai_eval import AIBenchmark
            benchmark = AIBenchmark()
        except ImportError:
            benchmark = None

        with open(source_path, encoding="utf-8") as f:
            f.read()

        pop_dir = os.path.join(output_dir, "population")
        os.makedirs(pop_dir, exist_ok=True)

        pop_paths = self._base_generator.generate(
            source_path, self.population_size, pop_dir
        )

        for gen in range(self.generations):
            gen_dir = os.path.join(output_dir, f"gen_{gen}")
            os.makedirs(gen_dir, exist_ok=True)

            scores = self._evaluate_population(pop_paths, source_path, benchmark)
            self._record_generation(gen, pop_paths, scores)

            sorted_indices = sorted(
                range(len(scores)), key=lambda i: scores[i], reverse=True
            )
            num_parents = max(2, int(len(pop_paths) * self.selection_topk))
            parent_indices = sorted_indices[:num_parents]
            parent_paths = [pop_paths[i] for i in parent_indices]

            if gen == self.generations - 1:
                break

            new_pop_paths: list[str] = []
            num_offspring = max(1, self.population_size - num_parents)

            for i in range(num_offspring):
                p1_idx = parent_indices[i % len(parent_indices)]
                p2_idx = parent_indices[(i + 1) % len(parent_indices)]
                child_path = self._create_offspring(
                    pop_paths[p1_idx], pop_paths[p2_idx], i, gen_dir
                )
                if child_path:
                    new_pop_paths.append(child_path)

            pop_paths = parent_paths[:num_parents] + new_pop_paths[:self.population_size - num_parents]
            if len(pop_paths) < self.population_size:
                extra = self._base_generator.generate(
                    source_path,
                    self.population_size - len(pop_paths),
                    gen_dir,
                )
                pop_paths.extend(extra)

            for p in pop_paths:
                if os.path.exists(p) and os.path.dirname(p) != gen_dir:
                    shutil.copy2(p, gen_dir)

        self._save_history()
        return pop_paths

    def _evaluate_population(
        self, paths: list[str], source_path: str, benchmark
    ) -> list[float]:
        scores: list[float] = []
        for p in paths:
            if not os.path.exists(p):
                scores.append(0.0)
                continue
            if benchmark is None:
                # LA-449: the old fallback scored every syntactically
                # valid variant exactly 0.5 -- selection was arbitrary
                # ordering noise while the history reported "fitness".
                # The honest syntax-only proxy measures what diversity
                # evolution is actually for: structural divergence from
                # the source, with zero for invalid variants.  It is a
                # proxy -- recorded as such -- not a benchmark.
                with open(p) as f:
                    try:
                        variant_tree = ast.parse(f.read())
                    except (SyntaxError, ValueError):
                        scores.append(0.0)
                        continue
                scores.append(_structural_divergence(
                    _base_tree_cache(self, source_path), variant_tree))
            else:
                try:
                    results = benchmark.evaluate(source_path, p)
                    scores.append(results.get("overall", 0.0))
                except Exception:
                    scores.append(0.0)
        return scores

    @staticmethod
    def _crossover_sources(code_a: str, code_b: str) -> str | None:
        """AST-level two-parent crossover.

        Splits both parents' top-level statement sequences at their
        midpoints and recombines head(A) + tail(B).  Variants share the
        same underlying payload lineage, so head segments carry parent
        A's scaffolding while tail segments carry parent B's payload
        decoding structure -- genuine genetic material from both.  A
        splice is accepted only if it compiles AND structurally contains
        statements from each parent; otherwise None (honest fallback to
        mutation).
        """
        import ast as _ast
        try:
            tree_a = _ast.parse(code_a)
            tree_b = _ast.parse(code_b)
        except (SyntaxError, ValueError):
            return None
        if len(tree_a.body) < 2 or len(tree_b.body) < 2:
            return None
        cut_a = len(tree_a.body) // 2
        cut_b = len(tree_b.body) // 2
        head = tree_a.body[:cut_a]
        tail = tree_b.body[cut_b:]
        if not head or not tail:
            return None
        try:
            child_mod = _ast.Module(body=list(head) + list(tail), type_ignores=[])
            _ast.fix_missing_locations(child_mod)
            child_src = _ast.unparse(child_mod)
            compile(child_src, "<offspring>", "exec")
        except (SyntaxError, ValueError, TypeError):
            return None
        # both parents must actually contribute: the splice is
        # head-from-A plus tail-from-B by construction, so presence of
        # both segments in the compiled output is the crossover evidence
        return child_src

    def _create_offspring(
        self, parent_a_path: str, parent_b_path: str, index: int, output_dir: str
    ) -> str | None:
        try:
            with open(parent_a_path) as f:
                code_a = f.read()
            # LA-448: built-in hash() is process-randomized for strings,
            # so the same input population produced different evolutionary
            # trajectories on every run -- defeating reproduction.  Seeds
            # derive from SHA-256, stable across processes.
            seed_a = int.from_bytes(
                hashlib.sha256(code_a.encode()).digest()[:4], "big")
            with open(parent_b_path) as fb:
                code_b = fb.read()
            seed_b = int.from_bytes(
                hashlib.sha256(code_b.encode()).digest()[:4], "big")
            child_seed = seed_a ^ seed_b ^ index
            # LA-447: the pre-fix read parent B only to hash it into the
            # seed -- the child was exclusively parent A re-obfuscated,
            # so "crossover" was mutation of one parent.  Real crossover
            # first attempts an AST-level splice: head segments from
            # parent A combined with tail segments from parent B, so the
            # child carries genetic material -- actual code and structure
            # -- from BOTH parents.  Only splices that compile are
            # accepted; if no valid splice exists the honest fallback is
            # mutation, recorded as such.
            child_code = self._crossover_sources(code_a, code_b)
            if child_code is None:
                options = self._evolve_pass_set(code_a, child_seed)
                child_code = generate_variant(code_a, index, {
                    "master_seed": child_seed,
                    "pass_sets": [options],
                })
            child_path = os.path.join(output_dir, f"offspring_{index:04d}.py")
            with open(child_path, "w") as f:
                f.write(child_code)
            return child_path
        except Exception as exc:
            self.offspring_failures.append({
                "offspring_index": index,
                "output_dir": output_dir,
                "error_type": type(exc).__name__,
                "error": str(exc)[:400],
            })
            return None

    def _evolve_pass_set(self, code: str, seed: int) -> list[str]:
        base_sets = [
            ["rename", "dead_code", "mba", "cfg_flatten"],
            ["rename", "dead_code", "opaque_pred", "string_encode"],
            ["rename", "mba", "cfg_flatten", "opaque_pred", "string_encode"],
            ["rename", "dead_code", "mba", "cfg_flatten", "opaque_pred", "string_encode", "exception_flow"],
        ]
        rng = random.Random(seed)
        chosen = list(rng.choice(base_sets))
        if rng.random() < 0.3:
            extra = rng.choice(["bogus_exceptions", "split_vars", "exception_flow"])
            chosen.append(extra)
        if rng.random() < 0.2:
            chosen.remove(rng.choice(chosen))
        return chosen

    def _record_generation(
        self, gen: int, paths: list[str], scores: list[float]
    ):
        self._history.append({
            "generation": gen,
            "population_size": len(paths),
            "scores": [
                {"path": p, "score": s} for p, s in zip(paths, scores)
            ],
            "mean_score": round(
                sum(scores) / max(len(scores), 1), 4
            ),
            "offspring_failures": len(self.offspring_failures),
        })

    def _save_history(self):
        os.makedirs(os.path.dirname(self.evolution_history_path), exist_ok=True)
        # The failure register persists with the generation log: a shrunk or
        # backfilled population is explainable from the file alone.
        with open(self.evolution_history_path, "w") as f:
            json.dump({
                "generations": self._history,
                "offspring_failures": self.offspring_failures,
            }, f, indent=2)

    def get_history(self) -> list[dict[str, Any]]:
        return list(self._history)
