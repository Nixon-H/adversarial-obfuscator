"""
Item 70: Attention Poisoning Graphs
Wraps function bodies in dispatcher structures that fan out to N parallel
dummy branches (with canceling noise) and fan back in, saturating LLM
attention windows.
"""

import ast
import copy
import random


class AttentionPoisonInjector(ast.NodeTransformer):
    def __init__(self, fan_out: int = 0, skip_functions=()):
        self.fan_out = fan_out
        # Compiler-runtime support definitions are not payload logic.  The
        # pipeline names exactly those generated functions here so attention
        # fan-out is spent on customer code instead of multiplying the public
        # semantic-lowering shim or VM interpreter scaffolding into megabytes
        # of inert noise.  Payload functions are never members of this set.
        self.skip_functions = frozenset(skip_functions or ())
        self.input_ast_nodes = 0
        self.output_ast_nodes = 0

    def _count_nodes(self, node: ast.AST) -> int:
        return sum(1 for _ in ast.walk(node))

    def _make_opaque_predicate(self) -> ast.expr:
        a = random.randint(2, 250)
        b = random.randint(2, 250)
        return ast.Compare(
            left=ast.BinOp(
                left=ast.Constant(value=a * b + a),
                op=ast.Mod(),
                right=ast.Constant(value=2),
            ),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=((a * b + a) % 2))],
        )

    def _clone_stmt(self, stmt: ast.stmt) -> ast.stmt:
        # Deep-copy the subtree instead of unparse->parse. The unparse route
        # used to emit noisy warnings when upstream passes had injected nodes
        # without locations, and the fallback was the same work done again.
        # Locations are repaired after cloning; the pipeline already calls
        # fix_missing_locations on the whole tree.
        cloned = copy.deepcopy(stmt)
        return ast.fix_missing_locations(cloned)

    @staticmethod
    def _scope_identifiers(node: ast.AST) -> set:
        """All identifiers bound or read anywhere in the scope tree."""
        names = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name):
                names.add(sub.id)
            elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(sub.name)
            elif isinstance(sub, ast.arg):
                names.add(sub.arg)
            elif isinstance(sub, ast.ImportFrom):
                for alias in sub.names:
                    names.add(alias.asname or alias.name)
            elif isinstance(sub, ast.Import):
                for alias in sub.names:
                    names.add(alias.asname or alias.name.split(".")[0])
        return names

    def _fresh_name(self, base: str, taken: set) -> str:
        """Collision-free variant of base — line audit LA-132 hygiene.

        Fixed injection names could collide with payload identifiers; a
        payload reassignment of the opaque predicate would even flip the
        decoy branches LIVE and execute cloned side effects. Injection
        names are now fresh per scope.
        """
        if base not in taken:
            taken.add(base)
            return base
        for attempt in range(1000):
            candidate = "%s_%x" % (base, random.randint(0x1000, 0xFFFFF))
            if candidate not in taken:
                taken.add(candidate)
                return candidate
        raise RuntimeError("unable to allocate collision-free injection name")

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        if node.name in self.skip_functions:
            return node
        self.input_ast_nodes += self._count_nodes(node)
        self.generic_visit(node)

        if not node.body:
            return node

        if len(node.body) <= 1:
            return node

        # A body containing `nonlocal` / `global` must not be wrapped in branch
        # blocks: the declarations move inside an `if`, and any assignment to
        # the same name now lexically precedes its declaration --
        #   "SyntaxError: name 'count' is assigned to before nonlocal declaration"
        # which is what isolating --attention-poison produced for any closure.
        if any(isinstance(ch, (ast.Nonlocal, ast.Global)) for ch in ast.walk(node)):
            return node

        # A non-tail Return (or more than one top-level Return) means later
        # code is unreachable or early-exit semantics matter; hoisting only
        # the last Return would silently change behavior. Skip such bodies.
        last = len(node.body) - 1
        for i, s in enumerate(node.body):
            if isinstance(s, ast.Return) and i != last:
                return node

        real_stmts: list[ast.stmt] = []
        return_stmt = None
        for s in node.body:
            if isinstance(s, ast.Return):
                return_stmt = ast.parse(ast.unparse(s)).body[0]
            else:
                real_stmts.append(s)

        if not real_stmts:
            return node

        pred = self._make_opaque_predicate()

        taken = self._scope_identifiers(node)
        body: list[ast.stmt] = []
        for i in range(self.fan_out):
            for j, stmt in enumerate(real_stmts):
                noise = random.randint(1, 0xFF)
                body.append(
                    ast.Assign(
                        targets=[ast.Name(id=self._fresh_name(f"_nx_d{i}_{j}", taken), ctx=ast.Store())],
                        value=ast.Constant(value=noise),
                    )
                )
                body.append(self._clone_stmt(stmt))
                body.append(
                    ast.Assign(
                        targets=[ast.Name(id=self._fresh_name(f"_nx_c{i}_{j}", taken), ctx=ast.Store())],
                        value=ast.Constant(value=noise ** 0),
                    )
                )

        dispatched: list[ast.stmt] = []
        opaque_var = self._fresh_name("_nx_opaque", taken)
        dispatched.append(
            ast.Assign(
                targets=[ast.Name(id=opaque_var, ctx=ast.Store())],
                value=pred,
            )
        )

        for i in range(self.fan_out):
            cond = ast.Compare(
                left=ast.Name(id=opaque_var, ctx=ast.Load()),
                ops=[ast.Eq()],
                comparators=[ast.Constant(value=False)],
            )
            branch_start = i * len(real_stmts) * 3
            branch_end = branch_start + len(real_stmts) * 3
            branch_stmts = body[branch_start:branch_end]
            dispatched.append(ast.If(test=cond, body=branch_stmts, orelse=[]))

        real_block: list[ast.stmt] = [self._clone_stmt(s) for s in real_stmts]
        if return_stmt:
            real_block.append(return_stmt)

        dispatched.append(
            ast.If(
                test=ast.UnaryOp(op=ast.Not(), operand=ast.Name(id=opaque_var, ctx=ast.Load())),
                body=[ast.Pass()],
                orelse=real_block,
            )
        )

        node.body = dispatched
        ast.fix_missing_locations(node)
        self.output_ast_nodes += self._count_nodes(node)
        return node

    def explosion_ratio(self) -> float:
        if self.input_ast_nodes == 0:
            return 0.0
        return self.output_ast_nodes / self.input_ast_nodes
