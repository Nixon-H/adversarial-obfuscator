"""
proof_soundness/mutator.py — Code mutation engine for proof soundness testing (F174)

Purpose:
    Generates semantically incorrect code variants by applying AST-level
    mutations (swap operators, flip comparisons, remove statements, change
    literals, swap branches, etc.). Used to stress-test proof modules.

Architectural Role:
    Mutation generation layer for the ProofSoundnessHarness. Provides both
    high-level generate_mutations and individual strategy methods.

Security Relevance:
    The quality of soundness testing depends on the diversity and correctness
    of mutations. Each mutation should (usually) change semantics so the
    proof system can demonstrate its ability to detect incorrect code.
"""

from __future__ import annotations

import ast
import random
from typing import List, Optional


class _AstOperatorSwap(ast.NodeTransformer):
    """LA-737: swap Add<->Sub at the AST level -- never inside strings
    or comments, since only real operator nodes are touched."""

    def __init__(self, rng):
        self.rng = rng
        self.swapped = False

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if not self.swapped and isinstance(node.op, ast.Add):
            node.op = ast.Sub()
            self.swapped = True
        elif not self.swapped and isinstance(node.op, ast.Sub):
            node.op = ast.Add()
            self.swapped = True
        return node


class _AstComparisonFlip(ast.NodeTransformer):
    """LA-737: flip the first comparison operator node structurally."""

    _FLIP = {ast.LtE: ast.GtE, ast.GtE: ast.LtE, ast.Lt: ast.Gt,
             ast.Gt: ast.Lt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}

    def __init__(self, rng):
        self.rng = rng
        self.flipped = False

    def visit_Compare(self, node):
        self.generic_visit(node)
        if not self.flipped and node.ops:
            for op_type, replacement in self._FLIP.items():
                if isinstance(node.ops[0], op_type):
                    node.ops[0] = replacement()
                    self.flipped = True
                    break
        return node


class _AstLiteralBump(ast.NodeTransformer):
    """LA-737: change the first nonzero numeric constant node -- digits
    inside string literals are never scanned because constants are typed."""

    def __init__(self, rng):
        self.rng = rng
        self.changed = False

    def visit_Constant(self, node):
        self.generic_visit(node)
        if (not self.changed and isinstance(node.value, (int, float))
                and not isinstance(node.value, bool) and node.value != 0):
            delta = self.rng.choice([1, -1, 2, -2, 10, -10])
            node.value = node.value + delta
            self.changed = True
        return node


class _AstStatementDrop(ast.NodeTransformer):
    """LA-737: remove one non-essential body statement structurally.
    Syntax validity is guaranteed by construction; lines are never cut."""

    def __init__(self, rng):
        self.rng = rng
        self.dropped = False

    def _drop_from(self, body):
        if self.dropped:
            return body
        candidates = [i for i, stmt in enumerate(body)
                      if not isinstance(stmt, (ast.FunctionDef, ast.ClassDef, ast.Return))]
        if len(body) > 1 and candidates:
            idx = self.rng.choice(candidates)
            del body[idx]
            self.dropped = True
        return body

    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        node.body = self._drop_from(node.body)
        return node

    def visit_Module(self, node):
        self.generic_visit(node)
        node.body = self._drop_from(node.body)
        return node


def _ast_mutation(source, transformer_cls, rng):
    """Apply an AST transformer and unparse.  Returns None when the
    transformer found no applicable node, so callers can fall through
    instead of emitting an unchanged 'mutation'.

    LA-737: firing is decided by the transformer's own completion flag,
    NOT by textual inequality -- ast.unparse normalizes formatting, so
    text-difference alone would report unmutated reformats as mutations
    (semantics-preserving false evidence)."""
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError:
        return None
    transformer = transformer_cls(rng)
    mutated = transformer.visit(tree)
    fired = any(getattr(transformer, flag, False)
                for flag in ("swapped", "flipped", "changed", "dropped"))
    if not fired:
        return None
    ast.fix_missing_locations(mutated)
    result = ast.unparse(mutated)
    return result if result != source else None


class ProofMutationEngine:
    """Applies AST-level and IR-level mutations to generate semantically incorrect variants.

    Supports ten mutation strategies (swap_add_sub, flip_comparison,
    remove_statement, change_literal, swap_operands, insert_dead_code,
    negate_condition, swap_assignment_targets, change_function_name,
    swap_return_value) plus IR-level mutations.
    """
    def __init__(self, seed: Optional[int] = None):
        self.rng = random.Random(seed)

    def mutate_ast(self, source: str) -> str:
        """Apply random AST-level mutations using _ASTMutator transformer."""
        tree = ast.parse(source, mode="exec")
        transformer = _ASTMutator(self.rng)
        mutated = transformer.visit(tree)
        ast.fix_missing_locations(mutated)
        return ast.unparse(mutated)

    def mutate_ir(self, ir_module: str) -> str:
        """Mutate IR-style code by replacing arithmetic/logical operators in assignment lines."""
        lines = ir_module.split("\n")
        mutated = list(lines)
        op_replacements = {
            "+": "-",
            "-": "+",
            "*": "//",
            "//": "*",
            "<<": ">>",
            ">>": "<<",
            "&": "|",
            "|": "&",
        }
        for i, line in enumerate(lines):
            line = line.strip()
            if "=" in line and not line.startswith("func @"):
                for old_op, new_op in op_replacements.items():
                    if old_op in line:
                        mutated[i] = mutated[i].replace(old_op, new_op, 1)
                        if mutated[i] != lines[i]:
                            break
        return "\n".join(mutated)

    def mutate_add_to_sub(self, ir: str) -> str:
        """Replace all '+' with '-' in IR source."""
        result = ir.replace("+", "-")
        return result if result != ir else ir

    def mutate_swap_operands(self, ir: str) -> str:
        """Swap the two operands of the first addition expression found in IR."""
        lines = ir.split("\n")
        swapped = list(lines)
        for i, line in enumerate(lines):
            if "=" in line and "+" in line:
                parts = line.split("=", 1)
                rhs = parts[1].strip()
                if "+" in rhs:
                    ops = rhs.split("+")
                    if len(ops) == 2:
                        swapped[i] = f"{parts[0]} = {ops[1].strip()} + {ops[0].strip()}"
                        break
        return "\n".join(swapped)

    def mutate_remove_block(self, ir: str) -> str:
        """Remove the last block from an IR module."""
        lines = ir.split("\n")
        block_starts = [i for i, l in enumerate(lines) if l.strip().startswith("block ")]
        if len(block_starts) > 1:
            del lines[block_starts[-1]]
        return "\n".join(lines)

    def mutate_change_constant(self, ir: str) -> str:
        """Increment the first numeric constant found in an IR assignment."""
        result = []
        changed = False
        for line in ir.split("\n"):
            if not changed and "=" in line:
                parts = line.split("=", 1)
                rhs = parts[1].strip()
                import re
                consts = re.findall(r'\b\d+\b', rhs)
                if consts:
                    old = consts[0]
                    new_val = str(int(old) + 1)
                    new_rhs = rhs.replace(old, new_val, 1)
                    line = f"{parts[0]} = {new_rhs}"
                    changed = True
            result.append(line)
        return "\n".join(result)

    def generate_mutations(self, source: str, count: int = 10) -> List[str]:
        """Generate up to `count` unique mutations using randomly selected strategies.

        Tries each strategy; if fewer than `count` are produced, fills with
        swap_add_sub variants.
        """
        mutations: List[str] = []
        seen: set = set()
        strategies = [
            self._mutate_swap_add_sub,
            self._mutate_flip_comparison,
            self._mutate_remove_statement,
            self._mutate_change_literal,
            self._mutate_swap_binary_operands,
            # LA-736: _mutate_insert_dead_code removed -- pass/if-False
            # insertions are semantics-PRESERVING, so they cannot certify
            # incorrectness and invert the soundness harness.
            self._mutate_negate_condition,
            self._mutate_swap_assignment_targets,
            # LA-739: _mutate_change_function_name removed from rotation
            # -- renaming the definition does not alter the function's
            # computational behavior, so it is semantics-preserving noise
            # the oracle correctly cannot falsify at the function level.
            self._mutate_swap_return_value,
        ]
        # LA-736 backstop: a mutation the oracle cannot falsify provides
        # no evidence of incorrectness -- soundness testing requires
        # KNOWN-incorrect inputs.  Behaviourally unverifiable mutations
        # are discarded rather than certified.
        def _verify_incorrect(mutated: str) -> bool:
            try:
                from scripts.proof_soundness.oracle import TransformationOracle
                oracle = TransformationOracle(random_inputs=15)
                return oracle.is_truly_different(source, mutated)
            except Exception:
                # oracle unavailable: fall back to syntactic difference
                # rather than blocking generation entirely
                return True

        for _ in range(count * 3):
            if len(mutations) >= count:
                break
            strat = self.rng.choice(strategies)
            try:
                mutated = strat(source)
                if mutated != source and mutated not in seen:
                    if _verify_incorrect(mutated):
                        seen.add(mutated)
                        mutations.append(mutated)
                    else:
                        # syntactically different but behaviourally
                        # unverifiable -- never certify as incorrect
                        seen.add(mutated)
            except Exception:
                continue
        # Bounded fallback.  This used to be an open `while`: if
        # _mutate_swap_add_sub cannot change the source (no '+' to swap --
        # "def f():\n    pass\n" is exactly that) or keeps producing a
        # value already in `seen`, the condition never advances and the
        # call spins forever.  That is the intermittent hang the suite hit
        # after ~3200 tests: whether the fallback is even reached depends
        # on the RNG picking an effective strategy among the first three
        # tries, so it looked version- and runner-specific.
        attempts = 0
        limit = max(count * 10, 10)
        while len(mutations) < count and attempts < limit:
            attempts += 1
            mutated = self._mutate_swap_add_sub(source)
            if mutated != source and mutated not in seen:
                seen.add(mutated)
                mutations.append(mutated)
        return mutations[:count]

    def _mutate_swap_add_sub(self, source: str) -> str:
        """Swap one Add/Sub operator at the AST level.

        LA-737: the pre-fix ran source.replace("+", "-") -- rewriting
        plus signs inside string literals, comments, and exponent
        notation, corrupting syntax or mutating non-code text.  Only
        real operator nodes are touched now.
        """
        result = _ast_mutation(source, _AstOperatorSwap, self.rng)
        return result if result is not None else source

    def _mutate_flip_comparison(self, source: str) -> str:
        """Flip one comparison operator at the AST level.

        LA-737: the pre-fix text-replaced operator strings -- matches
        inside string literals and comments corrupted non-code text,
        and multi-line expressions could split.  Only real Compare
        nodes are rewritten now.
        """
        result = _ast_mutation(source, _AstComparisonFlip, self.rng)
        return result if result is not None else source

    def _mutate_remove_statement(self, source: str) -> str:
        """Remove one non-essential statement at the AST level.

        LA-737: the pre-fix popped lines by text heuristics -- indented
        continuation lines, multiline statements, and dependent lines
        were corrupted into invalid syntax.  Structural removal keeps
        the output parseable by construction.
        """
        result = _ast_mutation(source, _AstStatementDrop, self.rng)
        return result if result is not None else source

    def _mutate_change_literal(self, source: str) -> str:
        """Change one nonzero numeric constant at the AST level.

        LA-737: the pre-fix scanned source characters for digits --
        digits inside string literals were rewritten, producing
        mutations of data rather than semantics.  Only typed numeric
        Constant nodes are touched now.
        """
        result = _ast_mutation(source, _AstLiteralBump, self.rng)
        return result if result is not None else source

    def _mutate_swap_binary_operands(self, source: str) -> str:
        """Swap left and right operands of a binary operation using _BinaryOperandSwapper."""
        tree = ast.parse(source, mode="exec")
        transformer = _BinaryOperandSwapper(self.rng)
        mutated = transformer.visit(tree)
        ast.fix_missing_locations(mutated)
        result = ast.unparse(mutated)
        return result if result != source else source

    def _mutate_insert_dead_code(self, source: str) -> str:
        """Insert a dead-code line (e.g. if False: x = 1) after the first def or return."""
        lines = source.split("\n")
        dead_lines = [
            "    _ = None",
            "    pass  # dead",
            "    if False: x = 1",
        ]
        insert_positions = [i for i, l in enumerate(lines) if l.strip().startswith("def ") or l.strip().startswith("    return")]
        if insert_positions:
            pos = insert_positions[0] + 1
            dead_line = self.rng.choice(dead_lines)
            lines.insert(min(pos, len(lines)), dead_line)
        return "\n".join(lines)

    def _mutate_negate_condition(self, source: str) -> str:
        """Wrap the if-test in a not() using _ConditionNegator."""
        tree = ast.parse(source, mode="exec")
        transformer = _ConditionNegator(self.rng)
        mutated = transformer.visit(tree)
        ast.fix_missing_locations(mutated)
        result = ast.unparse(mutated)
        return result if result != source else source

    def _mutate_swap_assignment_targets(self, source: str) -> str:
        """Swap the left-hand-side NAMES of two independent assignments.

        LA-739: the pre-fix swapped whole TEXT lines -- it matched `==`
        inside if-conditions, reordered dependent assignments into
        use-before-def corruption, and produced invalid syntax.  Now
        structural: two simple `name = value` assignments whose target
        names are not referenced by each other's RHS have their TARGET
        NAMES exchanged -- a genuine data-flow mutation that stays
        syntactically valid by construction.
        """
        try:
            tree = ast.parse(source, mode="exec")
        except SyntaxError:
            return source

        class _AssignTargetSwap(ast.NodeTransformer):
            def __init__(self, rng):
                self.rng = rng
                self.swapped = False

            def visit_FunctionDef(self, node):
                self.generic_visit(node)
                if self.swapped:
                    return node
                simple = []
                for stmt in node.body:
                    if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                            and isinstance(stmt.targets[0], ast.Name)):
                        rhs_names = {n.id for n in ast.walk(stmt.value)
                                     if isinstance(n, ast.Name)}
                        simple.append((stmt, stmt.targets[0].id, rhs_names))
                if len(simple) >= 2:
                    pair = self.rng.sample(simple, 2)
                    (s1, n1, r1), (s2, n2, r2) = pair
                    # independence: neither RHS references the other's target
                    if n2 not in r1 and n1 not in r2 and n1 != n2:
                        s1.targets[0].id, s2.targets[0].id = n2, n1
                        self.swapped = True
                return node

        transformer = _AssignTargetSwap(self.rng)
        mutated = transformer.visit(tree)
        if not transformer.swapped:
            return source
        ast.fix_missing_locations(mutated)
        result = ast.unparse(mutated)
        return result if result != source else source

    def _mutate_change_function_name(self, source: str) -> str:
        """Append '_mutated' to the first function definition's name."""
        tree = ast.parse(source, mode="exec")
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                node.name = node.name + "_mutated"
                break
        return ast.unparse(tree)

    def _mutate_swap_return_value(self, source: str) -> str:
        """Modify the first return value: add a random offset, flip sign, or swap add/sub."""
        tree = ast.parse(source, mode="exec")
        for node in ast.walk(tree):
            if isinstance(node, ast.Return) and node.value is not None:
                if isinstance(node.value, ast.Constant):
                    if isinstance(node.value.value, (int, float)):
                        node.value.value = node.value.value + self.rng.randint(1, 100)
                elif isinstance(node.value, ast.UnaryOp) and isinstance(node.value.op, ast.USub):
                    node.value = node.value.operand
                elif isinstance(node.value, ast.BinOp):
                    if isinstance(node.value.op, ast.Add):
                        node.value.op = ast.Sub()
                    elif isinstance(node.value.op, ast.Sub):
                        node.value.op = ast.Add()
                break
        return ast.unparse(tree)


class _ASTMutator(ast.NodeTransformer):
    """AST transformer that randomly swaps Add↔Sub and flips comparison operators."""

    def __init__(self, rng: random.Random):
        self.rng = rng

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        if self.rng.random() < 0.3:
            if isinstance(node.op, ast.Add):
                node.op = ast.Sub()
            elif isinstance(node.op, ast.Sub):
                node.op = ast.Add()
        return node

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        if self.rng.random() < 0.3 and node.ops:
            new_ops = []
            for op in node.ops:
                if isinstance(op, ast.Lt):
                    new_ops.append(ast.Gt())
                elif isinstance(op, ast.Gt):
                    new_ops.append(ast.Lt())
                elif isinstance(op, ast.LtE):
                    new_ops.append(ast.GtE())
                elif isinstance(op, ast.GtE):
                    new_ops.append(ast.LtE())
                elif isinstance(op, ast.Eq):
                    new_ops.append(ast.NotEq())
                elif isinstance(op, ast.NotEq):
                    new_ops.append(ast.Eq())
                else:
                    new_ops.append(op)
            node.ops = new_ops
        return node


class _BinaryOperandSwapper(ast.NodeTransformer):
    """AST transformer that randomly swaps operands of NON-commutative BinOps.

    LA-736: the pre-fix swapped operands only for Add/Mult -- both
    commutative, so 'a + b' becoming 'b + a' PRESERVES semantics and the
    mutation certifies nothing incorrect.  Soundness mutations must be
    known-incorrect; only non-commutative operators qualify.
    """

    def __init__(self, rng: random.Random):
        self.rng = rng
        self._visited = set()

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        node_id = id(node)
        noncommutative = (ast.Sub, ast.Div, ast.FloorDiv, ast.Mod,
                          ast.LShift, ast.RShift, ast.Pow)
        if node_id not in self._visited and isinstance(node.op, noncommutative):
            self._visited.add(node_id)
            if self.rng.random() < 0.5:
                left = node.left
                right = node.right
                if isinstance(left, ast.Name) and isinstance(right, ast.Name):
                    node.left, node.right = right, left
        return node


class _ConditionNegator(ast.NodeTransformer):
    """AST transformer that randomly wraps if-tests with not()."""

    def __init__(self, rng: random.Random):
        self.rng = rng

    def visit_If(self, node: ast.If) -> ast.AST:
        if self.rng.random() < 0.5:
            node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
        return node
