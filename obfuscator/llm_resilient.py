"""
LLM-Resilient AST obfuscation passes.

ContextCollapseObfuscator   — saturates LLM context windows with deeply nested
                              control flow, dead variable chains, guard variables,
                              and base64-encoded string literals.

HoneyFunctionInjector       — injects plausible dead functions (real algorithms,
                              zero data-flow) that look essential to superficial
                              inspection but are never reached.
"""

import ast
import base64
import random
import secrets


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_LOOKALIKE_PREFIXES = ["_a", "_b", "_c", "_d", "_e", "_f", "_g"]
_LOOKALIKE_NAMES = [
    "temp", "tmp", "val", "buf", "ctx", "acc", "ptr",
    "offset", "index", "count", "seed", "nonce", "tag",
    "state", "slot", "key", "iv", "mac", "sig", "pad",
]

_COLLAPSED_DEPTH = 20

_GUARD_VAR_POOL = [
    "_nx_gc_enabled",
    "_nx_crypto_init",
    "_nx_vm_ready",
    "_nx_license_valid",
    "_nx_hw_bound",
    "_nx_self_check",
    "_nx_integrity_ok",
    "_nx_tamper_protect",
    "_nx_debug_mode",
    "_nx_fork_safe",
]

from .algo_templates import _REAL_ALGO_SOURCES


# ---------------------------------------------------------------------------
# ContextCollapseObfuscator
# ---------------------------------------------------------------------------

class ContextCollapseObfuscator(ast.NodeTransformer):
    """Saturates LLM context windows with deeply nested irrelevant structures."""

    def __init__(self, depth: int = _COLLAPSED_DEPTH, dead_vars: int = 50,
                 seed: int | None = None):
        self.depth = depth
        self.dead_vars = dead_vars
        self._rng = secrets.SystemRandom() if seed is None else random.Random(seed)
        self._guard_vars: list[str] = []
        self._guard_counter = 0
        self._function_depth = 0

    def obfuscate(self, tree: ast.AST) -> ast.AST:
        self._collect_string_skips(tree)
        self._guard_vars = self._rng.sample(_GUARD_VAR_POOL, min(4, len(_GUARD_VAR_POOL)))
        self.visit(tree)
        ast.fix_missing_locations(tree)
        return tree

    # -- string encoding ---------------------------------------------------

    def _encode_string(self, s: str) -> ast.Call:
        encoded = base64.b64encode(s.encode("utf-8")).decode("ascii")
        decode_call = ast.Call(
            func=ast.Attribute(
                value=ast.Call(
                    func=ast.Name(id="__import__", ctx=ast.Load()),
                    args=[ast.Constant(value="base64")],
                    keywords=[],
                ),
                attr="b64decode",
                ctx=ast.Load(),
            ),
            args=[ast.Constant(value=encoded)],
            keywords=[],
        )
        return ast.Call(
            func=ast.Attribute(value=decode_call, attr="decode", ctx=ast.Load()),
            args=[ast.Constant(value="utf-8")],
            keywords=[],
        )



    # -- guard variables ---------------------------------------------------

    def _inject_guard_vars(self, body: list[ast.stmt]) -> list[ast.stmt]:
        stmts: list[ast.stmt] = []
        for gv in self._guard_vars:
            stmts.append(
                ast.Assign(
                    targets=[ast.Name(id=gv, ctx=ast.Store())],
                    value=ast.Constant(value=True),
                )
            )
        return stmts + body

    def _inject_guard_checks(self, body: list[ast.stmt]) -> list[ast.stmt]:
        stmts: list[ast.stmt] = []
        for gv in self._guard_vars:
            stmts.append(
                ast.If(
                    test=ast.UnaryOp(
                        op=ast.Not(),
                        operand=ast.Name(id=gv, ctx=ast.Load()),
                    ),
                    body=[ast.Pass()],
                    orelse=[],
                )
            )
        return stmts + body

    # -- dead variable chains ----------------------------------------------

    def _dead_var_chain(self) -> list[ast.stmt]:
        stmts: list[ast.stmt] = []
        prev = None
        for i in range(self.dead_vars):
            vname = f"_nx_dc_{i}_{self._rng.randint(1000, 9999)}"
            if prev is None:
                val = ast.Constant(value=self._rng.randint(0, 2**32))
            else:
                val = ast.BinOp(
                    left=ast.Name(id=prev, ctx=ast.Load()),
                    op=self._rng.choice(
                        [
                            ast.Add(),
                            ast.Sub(),
                            ast.BitXor(),
                            ast.BitAnd(),
                            ast.BitOr(),
                        ]
                    ),
                    right=ast.Constant(value=self._rng.randint(1, 255)),
                )
            stmts.append(
                ast.Assign(
                    targets=[ast.Name(id=vname, ctx=ast.Store())],
                    value=val,
                )
            )
            prev = vname
        return stmts

    # -- deep nesting ------------------------------------------------------

    def _build_nested_if(self, inner: ast.stmt) -> ast.stmt:
        node: ast.stmt = inner
        for level in range(self.depth):
            a = self._rng.randint(2, 250)
            b = self._rng.randint(2, 250)
            c = a + self._rng.randint(1, 100)
            node = ast.If(
                test=ast.Compare(
                    left=ast.BinOp(
                        left=ast.Constant(value=a),
                        op=ast.Mult(),
                        right=ast.BinOp(
                            left=ast.Constant(value=b),
                            op=ast.Add(),
                            right=ast.Constant(value=c),
                        ),
                    ),
                    ops=[ast.Eq()],
                    comparators=[
                        ast.BinOp(
                            left=ast.BinOp(
                                left=ast.Constant(value=a),
                                op=ast.Mult(),
                                right=ast.Constant(value=b),
                            ),
                            op=ast.Add(),
                            right=ast.BinOp(
                                left=ast.Constant(value=a),
                                op=ast.Mult(),
                                right=ast.Constant(value=c),
                            ),
                        )
                    ],
                ),
                body=[node],
                orelse=[ast.Pass()],
            )
        return node

    @staticmethod
    def _is_passthrough_support_wrapper(node: ast.FunctionDef) -> bool:
        """True for the pure reference-shim forwarding shape.

        The deferred lowering kernel is public compiler-runtime plumbing:
        ``return _bi.name(*a, **k)`` with no payload data flow.  Collapsing
        more than a hundred such one-line wrappers produced ~1.4 MB of dead
        nesting for a 107-byte fixture while adding no customer-IP cover.
        Payload functions with real bodies still receive the full transform;
        this is a cost/value correctness boundary, not a protection opt-out.
        """
        body = list(node.body)
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            body = body[1:]
        if len(body) != 1 or not isinstance(body[0], ast.Return):
            return False
        call = body[0].value
        return (isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "_bi")

    # -- visit overrides ---------------------------------------------------

    def _collect_string_skips(self, tree: ast.AST) -> None:
        self._joined_depth = 0
        self._skip_ids = set()
        """Constants that must stay cleartext: f-string parts, docstrings,
        and the contents of __all__ (star-import contract)."""
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                for part in ast.walk(node):
                    if isinstance(part, ast.Constant):
                        self._skip_ids.add(id(part))
            if isinstance(node, (ast.Module, ast.FunctionDef,
                                 ast.AsyncFunctionDef, ast.ClassDef)):
                body = node.body
                if (body and isinstance(body[0], ast.Expr)
                        and isinstance(body[0].value, ast.Constant)
                        and isinstance(body[0].value.value, str)):
                    self._skip_ids.add(id(body[0].value))
            # A `case "literal":` pattern must stay a literal: replacing it
            # with a decoder call makes the emitted match statement invalid.
            if hasattr(ast, "pattern") and isinstance(node, ast.pattern):
                for part in ast.walk(node):
                    if isinstance(part, ast.Constant):
                        self._skip_ids.add(id(part))
            if isinstance(node, (ast.Assign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Name) and t.id == "__all__":
                        for elt in ast.walk(node.value):
                            if isinstance(elt, ast.Constant):
                                self._skip_ids.add(id(elt))

    def visit_JoinedStr(self, node: ast.JoinedStr) -> ast.JoinedStr:
        self._joined_depth += 1
        try:
            return self.generic_visit(node)
        finally:
            self._joined_depth -= 1

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        if self._is_passthrough_support_wrapper(node):
            return node
        depth = self._function_depth
        if depth > 0 and (node.name.startswith(("_h_", "_vmd_", "_vmf_")) or node.name in {
                "_unbound", "_kwfn", "_kwmerge"}):
            # VM-B emits dozens of tiny interpreter handler closures inside
            # every virtualized dispatcher.  They are public compiler-runtime
            # machinery, not customer IP.  Collapsing each one multiplied a
            # small fixture into tens of megabytes of dead nesting while the
            # payload itself was already covered at its own function boundary.
            return node
        self._function_depth = depth + 1
        self.generic_visit(node)
        body = node.body
        # A docstring must remain the first statement or it stops being a
        # docstring (__doc__ became None when the guard wrapped it).
        doc = None
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            doc = body[0]
            body = body[1:]

        guard_checks = self._inject_guard_checks(body)
        body_with_vars = self._dead_var_chain() + guard_checks
        nested = self._build_nested_if(
            ast.Try(
                body=body_with_vars,
                handlers=[
                    ast.ExceptHandler(
                        type=ast.Name(id="Exception", ctx=ast.Load()),
                        name="_nx_skip",
                        # Re-raise: swallowing here turned `raise` into
                        # `return None` and silently changed semantics.
                        body=[ast.Raise()],
                    )
                ],
                orelse=[],
                finalbody=[],
            )
        )
        node.body = ([doc] if doc is not None else []) + self._inject_guard_vars([nested])
        self._function_depth = depth
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if (
            isinstance(node.value, str)
            and len(node.value) >= 4
            and len(node.value) <= 2000
            and self._joined_depth == 0
            and id(node) not in self._skip_ids
        ):
            return self._encode_string(node.value)
        return node


# ---------------------------------------------------------------------------
# HoneyFunctionInjector
# ---------------------------------------------------------------------------

class HoneyFunctionInjector(ast.NodeTransformer):
    """Injects plausible dead functions with zero data-flow to real code."""

    def __init__(self, count: int = 5, naming_prefix: str | None = None,
                 seed: int | None = None):
        self.count = count
        self._naming_prefix = naming_prefix or "_nx_honey"
        self._rng = secrets.SystemRandom() if seed is None else random.Random(seed)

    def inject(self, tree: ast.AST) -> ast.AST:
        source_algo_names = list(_REAL_ALGO_SOURCES.keys())
        chosen = self._rng.sample(source_algo_names, min(self.count, len(source_algo_names)))
        for _ in range(self.count - len(chosen)):
            chosen.append(self._rng.choice(source_algo_names))

        new_funcs: list[ast.FunctionDef] = []
        for algo_key in chosen:
            source_template = _REAL_ALGO_SOURCES[algo_key]
            # Single quotes inside the f-string expression: reusing the
            # outer quote character is Python 3.12+ only (PEP 701) and
            # this module must import on 3.10.
            func_name = f"{self._naming_prefix}_{algo_key}_{(f'{self._rng.getrandbits(32):08x}')}"
            source = source_template.replace("{name}", func_name)
            try:
                parsed = ast.parse(source)
                for stmt in parsed.body:
                    if isinstance(stmt, ast.FunctionDef):
                        new_funcs.append(stmt)
            except SyntaxError:
                continue

        if isinstance(tree, ast.Module):
            import_idx = 0
            # Line audit LA-169: when the module has no imports the insertion
            # index was 0 — ahead of a leading docstring, stripping it from
            # __doc__. The module docstring (and the `from __future__` block,
            # which must precede all other statements) is part of the prefix
            # honey insertion must follow.
            if (tree.body
                    and isinstance(tree.body[0], ast.Expr)
                    and isinstance(tree.body[0].value, ast.Constant)
                    and isinstance(tree.body[0].value.value, str)):
                import_idx = 1
            for i, stmt in enumerate(tree.body):
                if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                    import_idx = i + 1
            for func_node in new_funcs:
                tree.body.insert(import_idx, func_node)

        ast.fix_missing_locations(tree)
        return tree

    def visit(self, node: ast.AST) -> ast.AST:
        return self.generic_visit(node)
