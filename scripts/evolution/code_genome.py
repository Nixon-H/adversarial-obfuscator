from __future__ import annotations

import ast
import hashlib
from scripts.z3_optional import z3
from dataclasses import dataclass
from typing import List, Tuple

from scripts.validation.ast_to_smt import ASTToSMT
from scripts.evolution.ir_genome import IrGenome, IrInstruction, IR_INSTRUCTIONS


@dataclass
class CodeGenome:
    statements: List[ast.AST]
    fitness: float = 0.0

    def to_source(self) -> str:
        return ast.unparse(ast.Module(body=self.statements, type_ignores=[]))

    def to_bytes(self) -> bytes:
        return self.to_source().encode("utf-8")

    def __len__(self) -> int:
        return len(self.statements)


class CodeGenomeEvolver:
    def __init__(self, seed: int = 42):
        self.rng_state = seed

    def _rng(self) -> int:
        self.rng_state = (
            self.rng_state * 6364136223846793005 + 1442695040888963407
        ) & 0xFFFFFFFFFFFFFFFF
        return self.rng_state

    @staticmethod
    def _positional_byte_distance(a: str, b: str) -> int:
        """Linear-time positional distance between two source strings.

        LA-578: the pre-fix computed exact Levenshtein distance with a
        full (m+1)x(n+1) dynamic-programming matrix for EVERY
        population pair in EVERY generation -- quadratic time AND
        quadratic memory per comparison.  At the default 50 genomes x
        100 generations that is ~250k quadratic matrix computations over
        full source strings, making evolution impractical for any
        nontrivial input.  Worse, exact edit distance cannot be the
        answer: strongly subquadratic exact Levenshtein algorithms are
        known not to exist (SETH-hardness), so no amount of tuning the
        DP fixes the complexity class.

        Diversity fitness does not require exact edit distance -- it
        requires a bounded difference measure that is monotone in how
        much two genomes differ.  This positional byte distance is the
        same family the module's IR twin (fitness_ir_diversity) already
        uses: positional mismatches in the overlapping region plus the
        length difference.  It is bounded by max(len(a), len(b)) exactly
        like Levenshtein, is 0 iff the strings are identical, is
        monotone under additional mutations, and costs O(min(m,n)) time
        (at C speed via big-integer XOR byte counting) with linear --
        not quadratic -- transient memory.

        It is NOT an alignment-aware edit distance: an insertion or
        deletion shows up as positional mismatches downstream rather
        than a single aligned edit.  For diversity selection that
        overestimation is uniform across the population and preserves
        the ranking the fitness term needs.
        """
        ba = a.encode("utf-8")
        bb = b.encode("utf-8")
        common = min(len(ba), len(bb))
        mismatches = 0
        if common:
            xa = int.from_bytes(ba[:common], "little") ^ int.from_bytes(
                bb[:common], "little")
            # zero bytes in the XOR are positions where the inputs agree;
            # every other byte position is a mismatch.
            mismatches = common - xa.to_bytes(common, "little").count(0)
        return mismatches + abs(len(ba) - len(bb))

    def _collect_assign_vars(self, stmt: ast.AST) -> List[str]:
        vars_found: List[str] = []
        for node in ast.walk(stmt):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                vars_found.append(node.id)
        return vars_found

    def _collect_load_vars(self, stmt: ast.AST) -> List[str]:
        vars_found: List[str] = []
        for node in ast.walk(stmt):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                vars_found.append(node.id)
        return vars_found

    def fitness_diversity(
        self, genome: CodeGenome, others: List[CodeGenome],
    ) -> float:
        # Neutral 0.5 (documented, not a placeholder): with no population
        # to compare against, diversity is undefined — 0.5 neither rewards
        # nor punishes the genome, so selection pressure comes from the
        # semantic/performance terms instead.
        if not others:
            return 0.5
        src = genome.to_source()
        other_srcs = [o.to_source() for o in others]
        # LA-578: linear-time positional distance instead of the
        # quadratic-time-and-memory Levenshtein DP -- see
        # _positional_byte_distance for why exact edit distance cannot
        # be the answer at population scale.  Normalization is in bytes
        # to match the distance unit.
        distances = [self._positional_byte_distance(src, os_) for os_ in other_srcs]
        max_dist = max(len(src.encode("utf-8")),
                       max(len(os_.encode("utf-8")) for os_ in other_srcs))
        if max_dist == 0:
            return 0.5
        return sum(distances) / (len(distances) * max_dist)

    @staticmethod
    def _rename_consistently(statements: List[ast.stmt], old: str, new: str) -> List[ast.stmt]:
        """Alpha-rename a variable across the whole genome.

        LA-574: the pre-fix mutation renamed assignment TARGETS but never
        uses -- every downstream read of the old name became undefined
        or rebound to stale state, silently destroying semantics.  A
        rename is only semantics-preserving when definitions and uses
        move together.
        """
        class Renamer(ast.NodeTransformer):
            def visit_Name(self, node):
                if node.id == old:
                    return ast.copy_location(ast.Name(id=new, ctx=node.ctx), node)
                return node
        return [Renamer().visit(ast.fix_missing_locations(ast.Module(body=[s], type_ignores=[])).body[0]) for s in statements]

    @staticmethod
    def _undefined_reads(statements: List[ast.stmt]) -> set:
        """Names read before any definition in the statement sequence."""
        defined = set(dir(__builtins__)) | {"print", "range", "len", "int", "str", "float", "list", "dict", "set", "tuple"}
        undefined = set()
        for stmt in statements:
            for node in ast.walk(stmt):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    if node.id not in defined:
                        undefined.add(node.id)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    defined.add(node.name)
                elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                    defined.add(node.id)
        return undefined

    def fitness_semantic(self, genome: CodeGenome, reference: "CodeGenome | None" = None) -> float:
        """Semantic fitness: behavioral comparison against the reference.

        LA-573: the pre-fix returned 1.0 when the mutant's formula was
        merely SATISFIABLE -- no comparison with the original program,
        so semantically destroyed but satisfiable mutants scored perfect
        semantic fitness and selection pressure favored destruction.
        Now: when a reference genome is available, fitness measures
        behavioral agreement on probe executions; satisfiability alone
        is honestly neutral (it never was semantic evidence).
        """
        if reference is not None:
            return self._behavioral_agreement(genome, reference)
        # no reference: satisfiability is not semantic evidence -- the
        # honest score is neutral, never flattering.
        try:
            tree = ast.Module(body=genome.statements, type_ignores=[])
            translator = ASTToSMT()
            formula = translator.translate(tree)
            solver = z3.Solver()
            solver.set("timeout", 5000)
            solver.add(formula)
            result = solver.check()
            if result == z3.sat:
                return 0.5  # LA-573: satisfiable != semantically correct
            elif result == z3.unsat:
                return 0.1
            return 0.5
        except Exception:
            return 0.0

    @staticmethod
    def _exec_namespace(genome: CodeGenome) -> dict:
        """Execute a genome in a restricted namespace; return observable state."""
        tree = ast.Module(body=genome.statements, type_ignores=[])
        ast.fix_missing_locations(tree)
        code = compile(tree, "<genome>", "exec")
        safe = {k: getattr(__builtins__, k, None) for k in
                ("abs", "min", "max", "sum", "len", "range", "int", "float",
                 "str", "bool", "list", "dict", "set", "tuple", "sorted",
                 "enumerate", "zip", "map", "filter", "print")}
        ns = {"__builtins__": {k: v for k, v in safe.items() if v is not None}}
        try:
            exec(code, ns, ns)
        except Exception:
            pass
        return {k: v for k, v in ns.items()
                if k != "__builtins__" and not callable(v) and not k.startswith("__")}

    def _behavioral_agreement(self, genome: CodeGenome, reference: CodeGenome) -> float:
        """Fraction of observable outputs agreeing with the reference."""
        try:
            ref_ns = self._exec_namespace(reference)
            mut_ns = self._exec_namespace(genome)
        except Exception:
            return 0.0
        if not ref_ns:
            return 0.5  # nothing observable -- honestly neutral
        keys = set(ref_ns) | set(mut_ns)
        if not keys:
            return 0.5
        agree = sum(1 for k in keys if ref_ns.get(k) == mut_ns.get(k) and k in mut_ns)
        return agree / len(keys)

    def fitness_performance(self, genome: CodeGenome) -> float:
        node_count = sum(
            1 for _ in ast.walk(ast.Module(body=genome.statements, type_ignores=[]))
        )
        max_nodes = 200
        ratio = min(1.0, node_count / max_nodes)
        return 1.0 - ratio * 0.5

    def compute_fitness(
        self, genome: CodeGenome, others: List[CodeGenome],
        weight_div: float = 0.4, weight_sem: float = 0.4, weight_perf: float = 0.2,
        reference: "CodeGenome | None" = None,
    ) -> float:
        div = self.fitness_diversity(genome, others)
        sem = self.fitness_semantic(genome, reference=reference)
        perf = self.fitness_performance(genome)
        return weight_div * div + weight_sem * sem + weight_perf * perf

    def _extract_subtrees(self, stmt: ast.AST) -> List[ast.AST]:
        subtrees: List[ast.AST] = []
        for node in ast.walk(stmt):
            if isinstance(node, ast.Expr):
                subtrees.append(node)
        return subtrees

    def _crossover_subtree(
        self, parent_a: CodeGenome, parent_b: CodeGenome,
    ) -> CodeGenome:
        if len(parent_a.statements) < 2 or len(parent_b.statements) < 2:
            return CodeGenome(statements=parent_a.statements[:])
        point_a = int(self._rng() % len(parent_a.statements))
        point_b = int(self._rng() % len(parent_b.statements))
        child_stmts = (
            parent_a.statements[:point_a]
            + parent_b.statements[point_b:]
        )
        # LA-574: arbitrary prefix/suffix concatenation routinely breaks
        # variable dependencies -- the suffix may read names defined only
        # in the discarded prefix region.  A child with undefined reads
        # is not a valid program variant: fall back to the fitter parent
        # rather than fabricating broken offspring.
        if self._undefined_reads(child_stmts):
            return CodeGenome(statements=parent_a.statements[:])
        return CodeGenome(statements=child_stmts)

    def _mutate_subtree(self, genome: CodeGenome) -> CodeGenome:
        if not genome.statements:
            return genome
        idx = int(self._rng() % len(genome.statements))
        stmt = genome.statements[idx]
        mutated = list(genome.statements)
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            if isinstance(target, ast.Name):
                # LA-574: rename uses WITH the definition -- def-only
                # renaming broke every downstream read.
                new_id = f"v_{self._rng() & 0xFFFF}"
                mutated = self._rename_consistently(mutated, target.id, new_id)
                stmt = mutated[idx]
                if isinstance(stmt, ast.Assign):
                    new_assign = ast.Assign(
                        targets=stmt.targets,
                        value=self._mutate_expr(stmt.value),
                    )
                    ast.fix_missing_locations(new_assign)
                    mutated[idx] = new_assign
        elif isinstance(stmt, ast.Expr):
            new_val = self._mutate_expr(stmt.value)
            new_expr = ast.Expr(
                value=new_val,
                lineno=stmt.lineno if hasattr(stmt, 'lineno') else 0,
                col_offset=stmt.col_offset if hasattr(stmt, 'col_offset') else 0,
            )
            ast.fix_missing_locations(new_expr)
            mutated[idx] = new_expr
        return CodeGenome(statements=mutated)

    def _mutate_expr(self, expr: ast.AST) -> ast.AST:
        if isinstance(expr, ast.BinOp):
            if self._rng() % 2 == 0:
                return ast.BinOp(
                    left=self._mutate_expr(expr.left),
                    op=self._random_op(),
                    right=self._mutate_expr(expr.right),
                )
        return expr

    def _random_op(self) -> ast.operator:
        ops: List[ast.operator] = [ast.Add(), ast.Sub(), ast.BitXor(), ast.Mult()]
        return ops[int(self._rng() % len(ops))]

    def parse_source(self, source: str) -> CodeGenome:
        tree = ast.parse(source, mode="exec")
        return CodeGenome(statements=tree.body)

    def evolve(
        self,
        base_source: str,
        generations: int = 100,
        population_size: int = 50,
        mutation_rate: float = 0.1,
        tournament_size: int = 3,
    ) -> Tuple[CodeGenome, float, List[Tuple[int, float]]]:
        base_genome = self.parse_source(base_source)
        base_seed = hashlib.sha256(base_source.encode()).digest()
        self.rng_state = int.from_bytes(base_seed[:8], "little")

        population: List[CodeGenome] = [base_genome]
        for i in range(1, population_size):
            seed = self.rng_state + i
            rng = seed
            stmts = list(base_genome.statements)
            for j in range(len(stmts)):
                if (rng % 100) < mutation_rate * 100:
                    if isinstance(stmts[j], ast.Assign) and len(stmts[j].targets) == 1:
                        target = stmts[j].targets[0]
                        if isinstance(target, ast.Name):
                            # LA-574: consistent alpha-renaming in the
                            # seed population too -- target-only renames
                            # broke every downstream use.
                            stmts = self._rename_consistently(
                                stmts, target.id, f"v_{j}_{rng & 0xFFFF}")
                    rng = (rng * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
            population.append(CodeGenome(statements=stmts))

        history: List[Tuple[int, float]] = []
        best_genome = base_genome
        best_fitness = 0.0

        def tournament(select_from, fitness):
            # LA-576: the tournament_size parameter was accepted but never
            # used -- selection always compared exactly two candidates,
            # so the API lied about selection pressure.  A real
            # k-way tournament now samples tournament_size distinct
            # candidates and takes the best.
            if len(select_from) == 1:
                return select_from[0]
            k = max(2, min(tournament_size, len(select_from)))
            idxs = []
            while len(idxs) < k:
                c = int(self._rng() % len(select_from))
                if c not in idxs:
                    idxs.append(c)
            best = max(idxs, key=lambda i: fitness[i])
            return select_from[best]

        for gen in range(generations):
            # LA-575: the comparison pool previously included the genome
            # being scored -- the zero-distance self-comparison diluted
            # every diversity measurement (a lone genome scored maximal
            # diversity against itself).  Each individual is now scored
            # against the population EXCLUDING itself.
            scores = [
                self.compute_fitness(
                    ind,
                    [p for j, p in enumerate(population) if j != i],
                    reference=base_genome,
                )
                for i, ind in enumerate(population)
            ]
            max_idx = max(range(len(scores)), key=lambda i: scores[i])
            if scores[max_idx] > best_fitness:
                best_fitness = scores[max_idx]
                best_genome = population[max_idx]

            new_pop: List[CodeGenome] = []
            # LA-576: elitism -- the best-scoring genome survives into the
            # next generation unchanged.  Without it the best individual
            # could silently disappear while its historical fitness was
            # still reported as the run's result.
            new_pop.append(population[max_idx])
            while len(new_pop) < population_size:
                parent_a = tournament(population, scores)
                parent_b = tournament(population, scores)
                child = self._crossover_subtree(parent_a, parent_b)
                if (self._rng() % 100) < mutation_rate * 100:
                    child = self._mutate_subtree(child)
                new_pop.append(child)

            population = new_pop
            history.append((gen, best_fitness))

        return best_genome, best_fitness, history


class IrCodeGenomeEvolver:
    """IR-level twin of CodeGenomeEvolver (NOT dead code).

    CodeGenomeEvolver evolves Python-AST genomes (via evolve()); this
    class evolves IrGenome instruction streams (via evolve_ir_genome(),
    wired in scripts/stages/stage16_code_genome.py). The two share the
    RNG/mutate/select skeleton but operate on different representations
    — keep them separate; merging would entangle AST and IR fitness.
    """

    def __init__(self, seed: int = 42):
        self.rng_state = seed

    def _rng(self) -> int:
        self.rng_state = (
            self.rng_state * 6364136223846793005 + 1442695040888963407
        ) & 0xFFFFFFFFFFFFFFFF
        return self.rng_state

    def _random_ir_instruction(self) -> IrInstruction:
        opcodes = list(IR_INSTRUCTIONS.values())
        return IrInstruction(
            opcode=opcodes[int(self._rng() % len(opcodes))],
            rd=int(self._rng() % 16),
            rs1=int(self._rng() % 16),
            rs2=int(self._rng() % 16),
            imm=int(self._rng() & 0xFFFF),
        )

    def fitness_ir_diversity(self, genome: IrGenome, others: List[IrGenome]) -> float:
        # Same neutral-0.5 rationale as fitness_diversity (no population
        # or empty encodings => undefined diversity, neither rewarded
        # nor punished).
        if not others:
            return 0.5
        encoded = genome.encode()
        max_dist = len(encoded)
        distances = []
        for o in others:
            oe = o.encode()
            d = sum(1 for a, b in zip(encoded, oe) if a != b) + abs(len(encoded) - len(oe))
            distances.append(d)
            max_dist = max(max_dist, len(oe))
        if max_dist == 0:
            return 0.5
        return sum(distances) / (len(distances) * max_dist) if distances else 0.5

    def fitness_ir_complexity(self, genome: IrGenome) -> float:
        if not genome.instructions:
            return 0.0
        unique_ops = len(set(i.opcode for i in genome.instructions))
        num_instrs = len(genome.instructions)
        op_complexity = unique_ops / max(IR_INSTRUCTIONS.values())
        size_score = min(1.0, num_instrs / 100.0)
        return (op_complexity * 0.6 + size_score * 0.4)

    def fitness_obfuscation_resistance(self, genome: IrGenome, original: IrGenome) -> float:
        """Encoded-divergence score for an evolved IR genome.

        LA-577: the pre-fix presented byte-level difference as
        "obfuscation resistance", so evolutionary pressure favored
        maximally CORRUPTED instruction streams -- random opcodes and
        registers that no longer compute anything scored highest.  Two
        honest corrections:

        1. Validity gate: a genome whose encoding does not round-trip
           through decode() -- i.e. it is structurally corrupted rather
           than transformed -- scores 0.  Corruption is not obfuscation.
        2. Truthful scope: without IR execution there is NO equivalence
           evidence here; this metric measures encoded divergence of
           still-valid instruction streams, not semantic-preserving
           resistance.  Consumers must not read it as a resistance
           measurement.
        """
        if not genome.instructions or not original.instructions:
            return 0.0
        enc_gen = genome.encode()
        # validity gate: the encoding must decode back to the same
        # instruction stream; corruption is not obfuscation
        try:
            decoded = IrGenome.decode(enc_gen)
        except Exception:
            return 0.0
        if len(decoded.instructions) != len(genome.instructions):
            return 0.0
        if any(d.opcode != g.opcode for d, g in zip(decoded.instructions, genome.instructions)):
            return 0.0
        enc_orig = original.encode()
        byte_diff = sum(1 for a, b in zip(enc_orig, enc_gen) if a != b) + abs(len(enc_orig) - len(enc_gen))
        if byte_diff == 0:
            # unchanged genome: zero divergence regardless of internal
            # byte-pair patterns -- no transformation happened at all
            return 0.0
        max_diff = max(len(enc_orig), len(enc_gen)) * 3
        if max_diff == 0:
            return 0.0
        diff_ratio = byte_diff / max_diff
        seq_div = len(set(enc_gen[i:i+2] for i in range(0, len(enc_gen)-1))) / max(1, len(enc_gen) // 2)
        return min(1.0, diff_ratio * 0.5 + seq_div * 0.5)

    def compute_ir_fitness(
        self, genome: IrGenome, others: List[IrGenome], original: IrGenome,
        weight_div: float = 0.3, weight_complexity: float = 0.3, weight_obfus: float = 0.4,
    ) -> float:
        div = self.fitness_ir_diversity(genome, others)
        complexity = self.fitness_ir_complexity(genome)
        obfus = self.fitness_obfuscation_resistance(genome, original)
        return weight_div * div + weight_complexity * complexity + weight_obfus * obfus

    def evolve_ir(
        self,
        base_ir: IrGenome,
        generations: int = 100,
        population_size: int = 50,
        mutation_rate: float = 0.2,
    ) -> Tuple[IrGenome, float, List[Tuple[int, float]]]:
        population: List[IrGenome] = [base_ir]
        for i in range(1, population_size):
            instrs = list(base_ir.instructions)
            for j in range(len(instrs)):
                if (self._rng() % 100) < mutation_rate * 100:
                    instrs[j] = self._random_ir_instruction()
            population.append(IrGenome(instructions=instrs))

        history: List[Tuple[int, float]] = []
        best_genome = base_ir
        best_fitness = 0.0

        for gen in range(generations):
            scores = [self.compute_ir_fitness(ind, population, base_ir) for ind in population]
            max_idx = max(range(len(scores)), key=lambda i: scores[i])
            if scores[max_idx] > best_fitness:
                best_fitness = scores[max_idx]
                best_genome = population[max_idx]

            new_pop: List[IrGenome] = []
            for _ in range(population_size):
                idx_a = int(self._rng() % population_size)
                idx_b = int(self._rng() % population_size)
                parent_a = population[idx_a] if scores[idx_a] > scores[idx_b] else population[idx_b]

                idx_c = int(self._rng() % population_size)
                idx_d = int(self._rng() % population_size)
                parent_b = population[idx_c] if scores[idx_c] > scores[idx_d] else population[idx_d]

                child = parent_a.crossover(parent_b, self._rng())
                if (self._rng() % 100) < mutation_rate * 100:
                    child, _ = child.mutate(self._rng())
                new_pop.append(child)

            population = new_pop
            history.append((gen, best_fitness))

        return best_genome, best_fitness, history


def evolve_ir_genome(
    base_instructions: List[IrInstruction],
    generations: int = 100,
    population_size: int = 50,
    mutation_rate: float = 0.2,
) -> Tuple[IrGenome, float, List[Tuple[int, float]]]:
    evolver = IrCodeGenomeEvolver()
    base_ir = IrGenome(instructions=base_instructions)
    return evolver.evolve_ir(
        base_ir,
        generations=generations,
        population_size=population_size,
        mutation_rate=mutation_rate,
    )


def evolve(
    base_source: str,
    generations: int = 100,
    population_size: int = 50,
    mutation_rate: float = 0.1,
    tournament_size: int = 3,
) -> Tuple[CodeGenome, float, List[Tuple[int, float]]]:
    evolver = CodeGenomeEvolver()
    return evolver.evolve(
        base_source,
        generations=generations,
        population_size=population_size,
        mutation_rate=mutation_rate,
        tournament_size=tournament_size,
    )
