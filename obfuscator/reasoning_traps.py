"""
Reasoning-Loop Traps — force automated analyzers into circular dependency chains.

ReasoningLoopInjector generates functions A→B→C→A with opaque predicates
that always break the cycle at runtime. Static analysis sees infinite loops;
actual execution completes normally.
"""

import ast
import secrets
import random as _random


def _module_prologue_index(tree: ast.Module) -> int:
    """Return the index after a module docstring and ``__future__`` imports.

    Kept local so this pass does not import ``obfuscator.core``'s heavyweight
    package facade when it is used outside the classic pipeline.
    """
    at = 0
    if (tree.body
            and isinstance(tree.body[0], ast.Expr)
            and isinstance(tree.body[0].value, ast.Constant)
            and isinstance(tree.body[0].value.value, str)):
        at = 1
    while (at < len(tree.body)
           and isinstance(tree.body[at], ast.ImportFrom)
           and tree.body[at].module == "__future__"):
        at += 1
    return at


class ReasoningLoopInjector:
    """Injects circular call graphs that are only resolvable at runtime."""

    def __init__(self, seed: int | None = None):
        self._rng = _random.Random(seed) if seed is not None else secrets.SystemRandom()

    def inject_loop(self, tree: ast.AST, depth: int = 5) -> ast.AST:
        """Wrap each function with a circular call chain of given depth.

        Trap definitions are module infrastructure and must be bound before
        the first module-level statement that can invoke an instrumented
        victim function.  The old insertion rule searched for the last
        Import/ImportFrom anywhere in the module body.  That rule is only
        valid for a contiguous import header: provenance poisoning legally
        appends self-contained fake API/protocol sections whose imports occur
        after payload execution statements.  Putting traps after those late
        imports therefore produced def-after-use artifacts and a NameError at
        import time.  Use the module-prologue insertion point instead, then
        advance only through the contiguous leading import block: the
        defs land where ordinary import-header infrastructure belongs, but
        always before the first non-import executable statement.  The circular
        victim references inside trap bodies are still resolved only when the
        trap chain runs, by which time the victim definition has executed, so
        moving the defs earlier does not weaken or flatten the reasoning loop.
        """
        if not isinstance(tree, ast.Module):
            return tree

        funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if not funcs:
            return tree

        insert_idx = _module_prologue_index(tree)
        while (insert_idx < len(tree.body)
               and isinstance(tree.body[insert_idx], (ast.Import, ast.ImportFrom))):
            insert_idx += 1
        taken = set()
        for sub in ast.walk(tree):
            if isinstance(sub, ast.Name):
                taken.add(sub.id)
            elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                taken.add(sub.name)
        for func in funcs:
            if depth < 2:
                continue
            chain = self._build_chain(func.name, depth, taken)
            trap_funcs = self._build_trap_functions(chain, func)
            self._inject_trap_into_func(func, chain)
            for tf in trap_funcs:
                tree.body.insert(insert_idx, tf)
                insert_idx += 1

        ast.fix_missing_locations(tree)
        return tree

    def _build_chain(self, entry_name: str, depth: int,
                     taken: set | None = None) -> list[str]:
        names = [entry_name]
        # Line audit LA-139: trap names are inserted at module scope, so a
        # collision with a payload name — or another generated trap —
        # silently overwrites a function and rewires the call graph.
        # Names are allocated collision-free against the scope's
        # identifiers and against each other.
        if taken is None:
            taken = set()
        for _ in range(depth - 1):
            # Seeded RNG (self._rng), not secrets.token_hex: reproducible
            # per-seed builds instead of unseeded global randomness.
            candidate = f"_nx_trap_{self._rng.getrandbits(32):08x}"
            attempts = 0
            while candidate in taken and attempts < 100:
                candidate = f"_nx_trap_{self._rng.getrandbits(32):08x}"
                attempts += 1
            if candidate in taken:
                raise RuntimeError("unable to allocate collision-free trap name")
            taken.add(candidate)
            names.append(candidate)
        names.append(entry_name)
        return names

    def _build_trap_functions(
        self, chain: list[str],
        entry_func: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> list[ast.FunctionDef]:
        funcs: list[ast.FunctionDef] = []
        for i in range(1, len(chain) - 1):
            caller = chain[i]
            callee = chain[i + 1]
            is_last = (i + 1 == len(chain) - 1)
            if not caller.startswith("_nx_trap_"):
                continue
            predicate = self._make_opaque_predicate(is_last)
            if is_last:
                # The final edge re-enters the victim function.  Victims do
                # not share the traps' one-argument signature (the measured
                # native build reached fake/decoy helpers requiring two), so
                # blindly passing one constant emitted invalid IR/LLVM even
                # though the opaque predicate never takes the edge at runtime.
                # The IR calling convention is positional and fixed-arity;
                # synthesize one inert positional value for every parameter
                # the victim's IR signature will carry.
                victim_args = list(getattr(entry_func.args, "posonlyargs", None) or [])
                victim_args += list(entry_func.args.args)
                if entry_func.args.vararg is not None:
                    victim_args.append(entry_func.args.vararg)
                victim_args += list(entry_func.args.kwonlyargs)
                if entry_func.args.kwarg is not None:
                    victim_args.append(entry_func.args.kwarg)
                call_args = [ast.Constant(value=i + n)
                             for n, _ in enumerate(victim_args)]
            else:
                call_args = [ast.Constant(value=i)]
            trap_call = ast.Expr(
                value=ast.Call(
                    func=ast.Name(id=callee, ctx=ast.Load()),
                    args=call_args,
                    keywords=[],
                )
            )
            funcs.append(
                ast.FunctionDef(
                    name=caller,
                    args=ast.arguments(
                        posonlyargs=[],
                        args=[ast.arg(arg="x")],
                        kwonlyargs=[],
                        kw_defaults=[],
                        defaults=[],
                    ),
                    body=[
                        ast.If(
                            test=predicate,
                            body=[trap_call],
                            orelse=[],
                        ),
                        ast.Return(value=ast.Constant(value=None)),
                    ],
                    decorator_list=[],
                    returns=None,
                )
            )
        return funcs

    def _inject_trap_into_func(
        self,
        func: ast.FunctionDef | ast.AsyncFunctionDef,
        chain: list[str],
    ) -> None:
        if len(chain) < 2:
            return
        callee = chain[1]
        predicate = self._make_opaque_predicate(False)
        trap_call = ast.Expr(
            value=ast.Call(
                func=ast.Name(id=callee, ctx=ast.Load()),
                args=[ast.Constant(value=0)],
                keywords=[],
            )
        )
        wrapper = ast.If(
            test=predicate,
            body=[trap_call],
            orelse=[],
        )
        # Line audit LA-138: Python recognizes a docstring only as the
        # FIRST statement of the body. Inserting the trap at index 0
        # demoted the payload's documentation to a no-op expression and
        # set __doc__ to None. The trap goes after the docstring when one
        # is present — instrumentation must not eat introspection metadata.
        idx = 0
        if (func.body
                and isinstance(func.body[0], ast.Expr)
                and isinstance(func.body[0].value, ast.Constant)
                and isinstance(func.body[0].value.value, str)):
            idx = 1
        func.body.insert(idx, wrapper)

    def _make_opaque_predicate(self, break_cycle: bool) -> ast.Compare:
        a = self._rng.randint(5, 50)
        b = self._rng.randint(5, 50)

        if break_cycle:
            return ast.Compare(
                left=ast.BinOp(
                    left=ast.Constant(value=a * b),
                    op=ast.Add(),
                    right=ast.Constant(value=1),
                ),
                ops=[ast.Lt()],
                comparators=[ast.Constant(value=a * b)],
            )
        else:
            return ast.Compare(
                left=ast.BinOp(
                    left=ast.BinOp(
                        left=ast.Constant(value=a),
                        op=ast.Mult(),
                        right=ast.Constant(value=b),
                    ),
                    op=ast.Add(),
                    right=ast.Constant(value=a),
                ),
                ops=[ast.Eq()],
                comparators=[
                    ast.BinOp(
                        left=ast.Constant(value=a),
                        op=ast.Mult(),
                        right=ast.BinOp(
                            left=ast.Constant(value=b),
                            op=ast.Add(),
                            right=ast.Constant(value=1),
                        ),
                    )
                ],
            )
