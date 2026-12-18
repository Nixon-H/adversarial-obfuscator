"""
Advanced Protection — 15.6: Data-Flow Obfuscation

Obfuscate the relationship between variable definitions and uses to defeat
symbolic execution tools.

Controlled by config/default.json → shadow_compiler → advanced_protection.enabled
"""

from __future__ import annotations
import argparse
import ast
import copy
import hashlib
import json
import os
import random as _random
from typing import Optional


def _load_config() -> dict:
    config_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "config", "default.json"
    )
    try:
        with open(config_path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _advanced_protection_enabled() -> bool:
    """Check if advanced protection is enabled in config.

    Delegates to shadow_config.advanced_protection_enabled(), the canonical
    resolution layer shared by every consumer package (union of the
    the advanced_protection master switch; see
    shadow_config.DOCUMENTED_PRECEDENCE). Kept as a module-level
    wrapper: tests and needle tooling patch this name.
    """
    try:
        from shadow_config import advanced_protection_enabled as _canonical
    except ImportError:  # direct-script invocation without repo root on sys.path
        import sys as _sys
        _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if _root not in _sys.path:
            _sys.path.insert(0, _root)
        from shadow_config import advanced_protection_enabled as _canonical
    return _canonical()


def _blake2b(data: bytes, size: int = 32) -> bytes:
    return hashlib.blake2b(data, digest_size=size).digest()


def _derive_u64(seed: bytes, label: str) -> int:
    h = _blake2b(seed + label.encode(), 8)
    return int.from_bytes(h, "little")


def _modinv(a: int, m: int) -> int:
    return pow(a, -1, m)


U64_MOD = 0xFFFFFFFFFFFFFFFF + 1


def affine_encode(x: int, A: int, b: int) -> int:
    if not isinstance(x, int) or x < 0 or x > 0xFFFFFFFFFFFFFFFF:
        raise ValueError("affine encoding supports unsigned 64-bit integers only")
    return (A * x + b) & 0xFFFFFFFFFFFFFFFF


def affine_decode(x_enc: int, A: int, b: int) -> int:
    return ((x_enc - b) * _modinv(A & 0xFFFFFFFFFFFFFFFF, U64_MOD)) & 0xFFFFFFFFFFFFFFFF


# Runtime helper emitted alongside affine-encoded modules. The transform emits
# ``_affine_enc.encode`` / ``_affine_enc.decode`` calls, so transformed modules
# must define this helper (previously it was referenced but never defined).
_AFFINE_HELPER_SRC = (
    "class _affine_enc:\n"
    "    _MASK = 0xFFFFFFFFFFFFFFFF\n"
    "    _MOD = 0x10000000000000000\n"
    "    @staticmethod\n"
    "    def encode(x, A, b):\n"
    "        if not isinstance(x, int):\n"
    "            raise TypeError('affine encoding supports integer variables only')\n"
    "        if x < 0 or x > 0xFFFFFFFFFFFFFFFF:\n"
    "            raise ValueError('affine encoding supports unsigned 64-bit integers only')\n"
    "        return (A * x + b) & 0xFFFFFFFFFFFFFFFF\n"
    "    @staticmethod\n"
    "    def decode(x_enc, A, b):\n"
    "        return ((x_enc - b) * pow(A & 0xFFFFFFFFFFFFFFFF, -1, 0x10000000000000000)) & 0xFFFFFFFFFFFFFFFF\n"
)


def _ensure_affine_helper(tree: ast.Module) -> ast.Module:
    """Prepend the ``_affine_enc`` helper if the module does not define it."""
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "_affine_enc":
            return tree
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "_affine_enc":
                    return tree
    helper = ast.parse(_AFFINE_HELPER_SRC)
    from obfuscator.core.ast_prologue import insert_module_prologue
    insert_module_prologue(tree, helper.body)
    return tree


# ─── 1. Affine Encoded Variables ─────────────────────────────────────────────

def encode_variables_affine(
    ast_tree: ast.Module,
    variables: list[str],
    seed: bytes,
) -> ast.Module:
    # Affine encoding is linear: only += and -= preserve the invariant
    # enc = A*x + b.  `x *= v`, `x //= v`, `x %= v`, `x **= v` and the
    # bitwise AugAssigns are not linear in x, so encoding them silently
    # produced wrong values (audit round 2).  Leave those variables
    # plaintext instead of miscompiling them.
    unsupported_aug: set[str] = set()
    unsupported_bindings: set[str] = set()

    def _target_names(target):
        return {n.id for n in ast.walk(target) if isinstance(n, ast.Name)}

    for node in ast.walk(ast_tree):
        if (isinstance(node, ast.AugAssign)
                and isinstance(node.target, ast.Name)
                and not isinstance(node.op, (ast.Add, ast.Sub))):
            unsupported_aug.add(node.target.id)
        # This pass only rewrites simple single-target Assign statements.
        # Other binding forms either dropped co-targets (`x = y = 1`) or left
        # every encoded use pointing at an x_enc binding that never existed
        # (`x: int = 1`, parameters, loop/with/except targets, global and
        # nonlocal declarations). Treat them as opaque and leave the variable
        # plaintext rather than miscompiling it.
        if isinstance(node, ast.Assign) and len(node.targets) != 1:
            for target in node.targets:
                unsupported_bindings.update(_target_names(target))
        elif isinstance(node, (ast.AnnAssign, ast.For, ast.AsyncFor,
                               ast.With, ast.AsyncWith, ast.ExceptHandler,
                               ast.Delete, ast.Global, ast.Nonlocal)):
            if isinstance(node, ast.AnnAssign):
                unsupported_bindings.update(_target_names(node.target))
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                unsupported_bindings.update(_target_names(node.target))
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                for item in node.items:
                    if item.optional_vars is not None:
                        unsupported_bindings.update(_target_names(item.optional_vars))
            elif isinstance(node, ast.ExceptHandler) and node.name:
                unsupported_bindings.add(node.name)
            elif isinstance(node, ast.Delete):
                for target in node.targets:
                    unsupported_bindings.update(_target_names(target))
            elif isinstance(node, (ast.Global, ast.Nonlocal)):
                unsupported_bindings.update(node.names)
        elif isinstance(node, ast.arg):
            unsupported_bindings.add(node.arg)
        elif isinstance(node, ast.comprehension):
            unsupported_bindings.update(_target_names(node.target))
        elif isinstance(node, ast.NamedExpr):
            unsupported_bindings.update(_target_names(node.target))
    unsupported = unsupported_aug | unsupported_bindings
    variables = [v for v in variables if v not in unsupported]

    params: dict[str, tuple[int, int]] = {}
    for v in variables:
        A = _derive_u64(seed, f"A_{v}") | 1
        b = _derive_u64(seed, f"b_{v}")
        A = A | 1
        params[v] = (A, b)

    class AffineTransformer(ast.NodeTransformer):
        def __init__(self):
            self._split_target: Optional[str] = None

        def visit_Assign(self, node: ast.Assign) -> ast.Assign:
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in params:
                    # Decode any encoded-variable uses inside RHS first, then
                    # store the encoded value (handles `y = x + 1`, `x = x + 1`).
                    node = self.generic_visit(node)
                    A, b = params[target.id]
                    enc_name = f"{target.id}_enc"
                    rhs = node.value
                    new_rhs = ast.Call(
                        func=ast.Attribute(
                            value=ast.Name(id="_affine_enc", ctx=ast.Load()),
                            attr="encode",
                            ctx=ast.Load(),
                        ),
                        args=[rhs, ast.Constant(value=A), ast.Constant(value=b)],
                        keywords=[],
                    )
                    new_target = ast.Name(id=enc_name, ctx=ast.Store())
                    node.targets = [new_target]
                    node.value = new_rhs
                    return node
            return self.generic_visit(node)

        def visit_AugAssign(self, node: ast.AugAssign):
            # x += v  ==  x_new = x + v; with x stored as enc = A*x + b the
            # encoded form gains encode(v, A, b): enc += encode(v, A, b).
            target = node.target
            if isinstance(target, ast.Name) and target.id in params:
                A, b = params[target.id]
                enc_name = f"{target.id}_enc"
                node.target = ast.Name(id=enc_name, ctx=ast.Store())
                value = self.visit(node.value)
                # enc = A*x + b; x += v  =>  enc += A*v (decode() masks).
                # encode(v) here would add a spurious +b and corrupt x.
                node.value = ast.BinOp(
                    left=value, op=ast.Mult(),
                    right=ast.Constant(value=A))
                return node
            return self.generic_visit(node)

        def visit_Name(self, node: ast.Name) -> ast.Name:
            if isinstance(node.ctx, ast.Load) and node.id in params:
                A, b = params[node.id]
                enc_name = f"{node.id}_enc"
                new_node = ast.Call(
                    func=ast.Attribute(
                        value=ast.Name(id="_affine_enc", ctx=ast.Load()),
                        attr="decode",
                        ctx=ast.Load(),
                    ),
                    args=[
                        ast.Name(id=enc_name, ctx=ast.Load()),
                        ast.Constant(value=A),
                        ast.Constant(value=b),
                    ],
                    keywords=[],
                )
                return new_node
            return node

    tree = AffineTransformer().visit(ast_tree)
    tree = _ensure_affine_helper(tree)
    ast.fix_missing_locations(tree)
    return tree


# ─── 2. Value Splitting ──────────────────────────────────────────────────────

def split_value(
    ast_tree: ast.Module,
    variable: str,
    num_parts: int = 2,
    seed: bytes = None,
) -> ast.Module:
    if seed is None:
        seed = os.urandom(32)

    if num_parts < 2:
        return ast_tree

    bits_per = 64 // num_parts
    if bits_per == 0:
        # Cannot cover 64 bits with this many parts; leave tree unchanged.
        return ast_tree

    # Part i covers bits [64-(i+1)*bits_per, 64-i*bits_per); the last part
    # takes all remaining low bits unshifted (covers any 64 % num_parts
    # remainder). Masks are truncated to the part width so reconstruction
    # (xor mask back, shift, OR) is exact.
    shifts: list[int] = []
    widths: list[int] = []
    for i in range(num_parts):
        if i < num_parts - 1:
            widths.append(bits_per)
            shifts.append(64 - bits_per * (i + 1))
        else:
            shifts.append(0)
            widths.append(64 - bits_per * (num_parts - 1))

    masks = []
    for i in range(num_parts):
        m = _derive_u64(seed, f"part_{i}") & ((1 << widths[i]) - 1)
        masks.append(m)

    part_names = [f"{variable}_part_{i}" for i in range(num_parts)]

    # Only simple single-target assignments can be rewritten without changing
    # Python's binding semantics. Anything else stays wholly plaintext; an
    # encoded read without the corresponding encoded write is a NameError.
    unsafe = False
    for _node in ast.walk(ast_tree):
        if isinstance(_node, ast.Assign) and len(_node.targets) != 1:
            if any(isinstance(t, ast.Name) and t.id == variable for t in _node.targets):
                unsafe = True
        elif isinstance(_node, ast.AnnAssign) and isinstance(_node.target, ast.Name) \
                and _node.target.id == variable:
            unsafe = True
        elif isinstance(_node, (ast.For, ast.AsyncFor)) and any(
                isinstance(n, ast.Name) and n.id == variable for n in ast.walk(_node.target)):
            unsafe = True
        elif isinstance(_node, (ast.With, ast.AsyncWith)):
            for _item in _node.items:
                if _item.optional_vars is not None and any(
                        isinstance(n, ast.Name) and n.id == variable
                        for n in ast.walk(_item.optional_vars)):
                    unsafe = True
        elif isinstance(_node, ast.arg) and _node.arg == variable:
            unsafe = True
        elif isinstance(_node, ast.comprehension) and any(
                isinstance(n, ast.Name) and n.id == variable for n in ast.walk(_node.target)):
            unsafe = True
        elif isinstance(_node, (ast.Global, ast.Nonlocal)) and variable in _node.names:
            unsafe = True
    if unsafe:
        return ast_tree

    # The RHS is evaluated exactly once into a temporary. The old transform
    # deep-copied it into every part extraction, so `x = f()` called f once
    # per split part.
    used_names = {n.id for n in ast.walk(ast_tree) if isinstance(n, ast.Name)}
    tmp_name = "_nx_split_rhs_" + variable
    while tmp_name in used_names:
        tmp_name += "_"

    class SplitTransformer(ast.NodeTransformer):
        def visit_Assign(self, node: ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == variable:
                    # Rewrite prior encoded reads inside the RHS first (`x =
                    # x + 1` reads the previous parts), then evaluate the RHS
                    # once into the temporary.
                    node = self.generic_visit(node)
                    rhs = node.value
                    range_check = ast.If(
                        test=ast.UnaryOp(
                            op=ast.Not(),
                            operand=ast.BoolOp(
                                op=ast.And(),
                                values=[
                                    ast.Compare(
                                        left=ast.Name(id=tmp_name, ctx=ast.Load()),
                                        ops=[ast.GtE()],
                                        comparators=[ast.Constant(value=0)],
                                    ),
                                    ast.Compare(
                                        left=ast.Name(id=tmp_name, ctx=ast.Load()),
                                        ops=[ast.LtE()],
                                        comparators=[ast.Constant(value=0xFFFFFFFFFFFFFFFF)],
                                    ),
                                ],
                            ),
                        ),
                        body=[ast.Raise(
                            exc=ast.Call(
                                func=ast.Name(id="ValueError", ctx=ast.Load()),
                                args=[ast.Constant(
                                    value="split_value supports unsigned 64-bit integers only")],
                                keywords=[],
                            ),
                            cause=None,
                        )],
                        orelse=[],
                    )
                    statements: list[ast.stmt] = [
                        ast.Assign(
                            targets=[ast.Name(id=tmp_name, ctx=ast.Store())],
                            value=rhs,
                        ),
                        range_check,
                    ]
                    for pn, mask in zip(part_names, masks):
                        shift = shifts[part_names.index(pn)]
                        field_mask = (1 << widths[part_names.index(pn)]) - 1
                        rhs_read = ast.Name(id=tmp_name, ctx=ast.Load())
                        if shift:
                            field = ast.BinOp(
                                left=ast.BinOp(
                                    left=rhs_read,
                                    op=ast.RShift(),
                                    right=ast.Constant(value=shift),
                                ),
                                op=ast.BitAnd(),
                                right=ast.Constant(value=field_mask),
                            )
                        else:
                            # Last part: low bits, unshifted.
                            field = ast.BinOp(
                                left=rhs_read,
                                op=ast.BitAnd(),
                                right=ast.Constant(value=field_mask),
                            )
                        extract = ast.BinOp(
                            left=field,
                            op=ast.BitXor(),
                            right=ast.Constant(value=mask),
                        )

                        statements.append(ast.Assign(
                            targets=[ast.Name(id=pn, ctx=ast.Store())],
                            value=extract,
                        ))
                    # Do not leave a whole unsplit copy of the value bound
                    # after the parts have been derived.
                    statements.append(ast.Delete(
                        targets=[ast.Name(id=tmp_name, ctx=ast.Del())]))
                    return statements
            return self.generic_visit(node)

        def visit_Name(self, node: ast.Name) -> ast.Name:
            if isinstance(node.ctx, ast.Load) and node.id == variable:
                reconstructed = _build_reconstruction(part_names, masks)
                return reconstructed
            return node

    tree = SplitTransformer().visit(ast_tree)
    ast.fix_missing_locations(tree)
    return tree


def _split_layout(num_parts: int) -> tuple[list[int], list[int]]:
    """Return (shifts, widths) for a num_parts split (see split_value)."""
    bits_per = 64 // num_parts
    shifts: list[int] = []
    widths: list[int] = []
    for i in range(num_parts):
        if i < num_parts - 1:
            widths.append(bits_per)
            shifts.append(64 - bits_per * (i + 1))
        else:
            shifts.append(0)
            widths.append(64 - bits_per * (num_parts - 1))
    return shifts, widths


def _build_reconstruction(part_names: list[str], masks: list[int]) -> ast.AST:
    num_parts = len(part_names)
    if num_parts < 1:
        return ast.Constant(value=0)
    shifts, widths = _split_layout(num_parts)
    result: Optional[ast.AST] = None

    for i, (pn, mask) in enumerate(zip(part_names, masks)):
        field_mask = (1 << widths[i]) - 1
        part_node: ast.AST = ast.BinOp(
            left=ast.BinOp(
                left=ast.BinOp(
                    left=ast.Name(id=pn, ctx=ast.Load()),
                    op=ast.BitXor(),
                    right=ast.Constant(value=mask),
                ),
                op=ast.BitAnd(),
                right=ast.Constant(value=field_mask),
            ),
            op=ast.LShift(),
            right=ast.Constant(value=shifts[i]),
        ) if shifts[i] else ast.BinOp(
            left=ast.BinOp(
                left=ast.Name(id=pn, ctx=ast.Load()),
                op=ast.BitXor(),
                right=ast.Constant(value=mask),
            ),
            op=ast.BitAnd(),
            right=ast.Constant(value=field_mask),
        )

        if result is None:
            result = part_node
        else:
            result = ast.BinOp(
                left=result,
                op=ast.BitOr(),
                right=part_node,
            )

    return ast.BinOp(
        left=result,
        op=ast.BitAnd(),
        right=ast.Constant(value=0xFFFFFFFFFFFFFFFF),
    )


# ─── 3. MBA State Encoding ──────────────────────────────────────────────────

def _mba_chain_wrap(expr: ast.AST, depth: int = 2, rng=None) -> ast.AST:
    """Wrap an expression in nested MBA identities to block AI simplification.

    ``rng`` is caller-supplied so a seeded obfuscation pipeline remains
    reproducible; without it this preserves the legacy process-global random
    behaviour for direct callers.
    """
    import random as _rnd
    if rng is None:
        rng = _rnd
    current = expr
    for _ in range(depth):
        choice = rng.randint(0, 5)
        K = rng.randint(1000, 9999999)
        if choice == 0:
            current = ast.BinOp(
                left=ast.BinOp(left=current, op=ast.Add(), right=ast.Constant(value=K)),
                op=ast.Sub(), right=ast.Constant(value=K),
            )
        elif choice == 1:
            current = ast.BinOp(
                left=ast.BinOp(left=current, op=ast.BitXor(), right=ast.Constant(value=K)),
                op=ast.BitXor(), right=ast.Constant(value=K),
            )
        elif choice == 2:
            current = ast.UnaryOp(op=ast.Invert(), operand=ast.UnaryOp(op=ast.Invert(), operand=current))
        elif choice == 3:
            nK = rng.randint(1, 9999999)
            notK = ast.UnaryOp(op=ast.Invert(), operand=ast.Constant(value=nK))
            current = ast.BinOp(
                left=ast.BinOp(left=current, op=ast.BitAnd(), right=ast.Constant(value=nK)),
                op=ast.BitOr(),
                right=ast.BinOp(left=current, op=ast.BitAnd(), right=notK),
            )
        elif choice == 4:
            nK = rng.randint(100, 9999999)
            notK = ast.UnaryOp(op=ast.Invert(), operand=ast.Constant(value=nK))
            current = ast.BinOp(
                left=ast.BinOp(left=current, op=ast.BitOr(), right=ast.Constant(value=nK)),
                op=ast.BitAnd(),
                right=ast.BinOp(left=current, op=ast.BitOr(), right=notK),
            )
        elif choice == 5:
            K = rng.randint(2, min(9999, 99999))
            current = ast.BinOp(
                left=ast.BinOp(left=current, op=ast.Mult(), right=ast.Constant(value=K)),
                op=ast.FloorDiv(), right=ast.Constant(value=K),
            )
    return current


def mba_encode_value(value: int, seed: bytes, context: str) -> ast.Expr:
    """Constant ``value`` as an opaque MBA-identity expression.

    Exact by construction: every rewrite rule in ``_mba_chain_wrap`` is a
    value-preserving identity over Python ints (add/subtract, xor/xor,
    double-invert, bit-partition and the exact-multiple floor division all
    hold for arbitrary precision, arbitrary sign), so the returned
    expression evaluates to ``value`` for ANY int input -- unlike the
    pre-2026-11-29 version, which built an arbitrary nonlinear function of
    the input (it returned ~3.8e20 for 42) and masked to u64, corrupting
    negatives and large values.  Deterministic per ``(seed, context)`` so
    reproducible builds stay reproducible and distinct contexts encode the
    same constant differently.
    """
    rng = _random.Random(bytes(seed) + context.encode("utf-8", "surrogatepass"))
    return _mba_chain_wrap(ast.Constant(value=value), depth=rng.randint(1, 2), rng=rng)


# ─── 4. Affine State Encoder (for VM state) ──────────────────────────────────

class AffineStateEncoder:
    def __init__(self, seed: bytes, num_registers: int = 16):
        if not _advanced_protection_enabled():
            raise RuntimeError(
                "Advanced Protection (dataflow obfuscation) is disabled in config")
        self.num_registers = num_registers
        # Odd: A must be invertible mod 2**64 or decode() is broken.
        self.A = [(self._derive_u64(seed, f"A_{i}") | 1)
                  for i in range(num_registers)]
        self.b = [self._derive_u64(seed, f"b_{i}") for i in range(num_registers)]
        self._inv_A: list[int] = []

    def _derive_u64(self, seed: bytes, label: str) -> int:
        h = _blake2b(seed + label.encode(), 8)
        return int.from_bytes(h, "little")

    def encode_state(self, state: list[int]) -> list[int]:
        enc = []
        for i, val in enumerate(state):
            A = self.A[i] | 1
            b = self.b[i]
            enc.append(affine_encode(val, A, b))
        return enc

    def decode_state(self, encoded: list[int]) -> list[int]:
        dec = []
        for i, val in enumerate(encoded):
            A = self.A[i] | 1
            b = self.b[i]
            dec.append(affine_decode(val, A, b))
        return dec

    def encode_op(self, operation: str, operands: list[int]) -> int:
        decoded = []
        for i, val in enumerate(operands):
            A = self.A[i] | 1
            b = self.b[i]
            decoded.append(affine_decode(val, A, b))

        result: int = 0
        if operation == "add":
            result = decoded[0] + decoded[1]
        elif operation == "sub":
            result = decoded[0] - decoded[1]
        elif operation == "mul":
            result = decoded[0] * decoded[1]
        elif operation == "xor":
            result = decoded[0] ^ decoded[1]
        elif operation == "and":
            result = decoded[0] & decoded[1]
        elif operation == "or":
            result = decoded[0] | decoded[1]
        elif operation == "shl":
            result = decoded[0] << decoded[1]
        elif operation == "shr":
            result = decoded[0] >> decoded[1]
        elif operation == "eq":
            result = 1 if decoded[0] == decoded[1] else 0
        elif operation == "not":
            result = ~decoded[0]

        result &= 0xFFFFFFFFFFFFFFFF
        A_out = self.A[0] | 1
        b_out = self.b[0]
        return affine_encode(result, A_out, b_out)


# ─── 5. Data-Flow Obfuscation Pipeline ──────────────────────────────────────

def obfuscate_dataflow(
    ast_tree: ast.Module,
    config: dict,
) -> ast.Module:
    if not _advanced_protection_enabled():
        # Same contract as irgen/mutation.py: the master switch in
        # config/default.json is real for every phase-2 transform.  The phase
        # runner (scripts/stages/stage07_advanced_protection.py) catches the raise and logs
        # it as SKIP, so a disabled build degrades cleanly instead of silently
        # shipping the transform the operator turned off.
        raise RuntimeError(
            "Advanced Protection (dataflow obfuscation) is disabled in config")
    sensitive_vars: list[str] = config.get("sensitive_vars", [])
    if not sensitive_vars:
        sensitive_vars = _auto_detect_sensitive_vars(ast_tree)

    encode_method: str = config.get("encode_method", "affine")
    seed: bytes = config.get("seed", os.urandom(32))

    if encode_method == "affine":
        tree = encode_variables_affine(ast_tree, sensitive_vars, seed)
    elif encode_method == "mba":
        tree = _mba_pipeline(ast_tree, sensitive_vars, seed)
    elif encode_method == "split":
        num_parts = config.get("split_parts", 2)
        tree = ast_tree
        for var in sensitive_vars:
            tree = split_value(tree, var, num_parts, seed)
    else:
        tree = ast_tree

    tree = _verify_structural_integrity(ast_tree, tree)
    return tree


def _auto_detect_sensitive_vars(ast_tree: ast.Module) -> list[str]:
    candidates: set[str] = set()
    sensitive_keywords = {"key", "secret", "token", "password", "hash", "encrypt", "decrypt", "private"}

    # Function parameters are NOT candidates: encoding a parameter requires
    # rewriting every call site, which this pass never does. Encoding a param
    # without its call sites produced NameError on the first read.
    for node in ast.walk(ast_tree):
        if isinstance(node, ast.Assign):
            # Affine/MBA encoding is integer arithmetic: auto-selecting a
            # variable whose value is a string/bytes/other non-int rewrites
            # it into broken arithmetic at every read site (audit F5). Only
            # assignments of integer constants are provably safe candidates;
            # everything else requires explicit user opt-in.
            if not (isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, int)
                    and not isinstance(node.value.value, bool)
                    # Line audit LA-125: the affine/MBA runtime rejects
                    # integers outside the unsigned 64-bit range — selecting
                    # them here compiles fine but breaks the obfuscated
                    # module at first execution. Range is part of the type
                    # contract, so it is part of the selection contract.
                    and 0 <= node.value.value <= 0xFFFFFFFFFFFFFFFF):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name):
                    for kw in sensitive_keywords:
                        if kw in target.id.lower():
                            candidates.add(target.id)

    return list(candidates)


def _mba_pipeline(tree: ast.Module, variables: list[str], seed: bytes) -> ast.Module:
    class MBAValueTransformer(ast.NodeTransformer):
        def __init__(self):
            self._var_index = 0
            self._rng = _random.Random(bytes(seed))

        def visit_Assign(self, node: ast.Assign) -> ast.Assign:
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in variables:
                    rhs = node.value
                    const = _extract_constant(rhs)
                    if const is None:
                        # Non-constant RHS: MBA-encoding it as a constant
                        # would miscompile (MBA(0)+0). Leave unchanged.
                        return self.generic_visit(node)
                    # NOTE: mba_encode_value() does not evaluate to the
                    # original constant, so substituting it would still
                    # miscompile. Wrap the original RHS in MBA identities
                    # (semantics-preserving) instead.
                    node.value = _mba_chain_wrap(copy.deepcopy(rhs), depth=2, rng=self._rng)
                    self._var_index += 1
                    return node
            return node

    tree = MBAValueTransformer().visit(tree)
    ast.fix_missing_locations(tree)
    return tree


def _extract_constant(node: ast.AST) -> Optional[int]:
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    return None


def _verify_structural_integrity(original: ast.Module, tree: ast.Module) -> ast.Module:
    """Structural corruption gate for the transform pipeline.

    This is NOT semantic equivalence verification -- proving two arbitrary
    Python programs equivalent is undecidable, and the predecessor of this
    function claimed the semantics-verification name while being a pure
    pass-through (``return tree``), which is worse than no check at all.
    What IS decidable and worth enforcing:

    * the transformed tree must compile (catches malformed AST structure);
    * every top-level function/class the input defined must still be there
      (the transforms may ADD encoder helpers, they may never DROP user code);
    * every module-level import in the input must survive.

    A violation means the transform corrupted the payload: fail the build.
    """
    try:
        compile(tree, "<dataflow-output>", "exec")
    except Exception as exc:
        raise RuntimeError(
            f"dataflow transform produced uncompilable output: {exc}") from exc

    def _toplevel_defs(mod):
        return {n.name for n in mod.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}

    def _imports(mod):
        names = set()
        for n in mod.body:
            if isinstance(n, ast.Import):
                names.update(a.name for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                names.add(n.module or "")
        return names

    missing_defs = _toplevel_defs(original) - _toplevel_defs(tree)
    missing_imports = _imports(original) - _imports(tree)
    if missing_defs or missing_imports:
        raise RuntimeError(
            "dataflow transform dropped user code: "
            f"missing defs={sorted(missing_defs)} missing imports={sorted(missing_imports)}")
    return tree


# Backwards-compatible alias name retained for any external caller of the old
# pass-through; new code should use _verify_structural_integrity directly.
def _verify_semantics_preserved(tree: ast.Module) -> ast.Module:
    """DEPRECATED pass-through kept for API compatibility.

    The name overpromised: semantic preservation is undecidable in general
    and this function never checked anything.  The honest gate is
    _verify_structural_integrity(), wired inside obfuscate_dataflow().
    """
    return tree


# ─── CLI ─────────────────────────────────────────────────────────────────────
#
# The subcommand handlers consume the namespace parsed by main() directly.
# They used to re-parse ``sys.argv[2:]`` with a second, duplicated set of
# parsers: every flag was declared twice, the namespace main() produced was
# never read, and the two copies drifted -- ``split --help`` rendered the
# flag list WITHOUT the help text (main()'s bare declarations win the
# ``--help`` race, the documented copies in the handlers never ran).

def _cli_encode(pargs):
    with open(pargs.source) as f:
        source = f.read()

    tree = ast.parse(source)
    variables = [v.strip() for v in pargs.vars.split(",")]
    seed = pargs.seed or os.urandom(32)

    result_tree = encode_variables_affine(tree, variables, seed)

    with open(pargs.output, "w", encoding="utf-8") as f:
        f.write(ast.unparse(result_tree))

    print(f"Encoded variables: {variables}")
    print(f"Output: {pargs.output}")


def _cli_split(pargs):
    with open(pargs.source) as f:
        source = f.read()

    tree = ast.parse(source)
    seed = pargs.seed or os.urandom(32)

    result_tree = split_value(tree, pargs.var, pargs.parts, seed)

    with open(pargs.output, "w", encoding="utf-8") as f:
        f.write(ast.unparse(result_tree))

    print(f"Split '{pargs.var}' into {pargs.parts} parts")
    print(f"Output: {pargs.output}")


def _cli_pipeline(pargs):
    with open(pargs.source) as f:
        source = f.read()

    tree = ast.parse(source)
    seed = pargs.seed or os.urandom(32)

    sensitive_vars = [v.strip() for v in pargs.vars.split(",")] if pargs.vars else []

    config = {
        "sensitive_vars": sensitive_vars,
        "encode_method": pargs.method,
        "split_parts": pargs.parts,
        "seed": seed,
    }

    result_tree = obfuscate_dataflow(tree, config)

    with open(pargs.output, "w", encoding="utf-8") as f:
        f.write(ast.unparse(result_tree))

    print(f"Pipeline complete: method={pargs.method} vars={sensitive_vars or 'auto'}")
    print(f"Output: {pargs.output}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Nixon Advanced Protection — Data-Flow Obfuscation"
    )
    subparsers = parser.add_subparsers(dest="command")

    enc_parser = subparsers.add_parser(
        "encode", help="Affine-encode variables",
        description="Encode variables with affine transform")
    enc_parser.add_argument("source", help="Source Python file")
    enc_parser.add_argument("-o", "--output", required=True, help="Output file")
    enc_parser.add_argument("--vars", required=True, help="Comma-separated variable names")
    enc_parser.add_argument("--seed", type=lambda s: bytes.fromhex(s), default=None,
                            help="hex-encoded seed bytes (default: random)")

    split_parser = subparsers.add_parser(
        "split", help="Split variable across storage",
        description="Split variable across storage")
    split_parser.add_argument("source", help="Source Python file")
    split_parser.add_argument("-o", "--output", required=True, help="Output file")
    split_parser.add_argument("--var", required=True, help="Variable name to split")
    split_parser.add_argument("--parts", type=int, default=2,
                              help="Number of parts (default: 2)")
    split_parser.add_argument("--seed", type=lambda s: bytes.fromhex(s), default=None,
                              help="hex-encoded seed bytes (default: random)")

    pipe_parser = subparsers.add_parser(
        "pipeline", help="Full data-flow obfuscation pipeline",
        description="Run full data-flow obfuscation pipeline")
    pipe_parser.add_argument("source", help="Source Python file")
    pipe_parser.add_argument("-o", "--output", required=True, help="Output file")
    pipe_parser.add_argument("--vars",
                             help="Comma-separated sensitive variables (auto-detect if omitted)")
    pipe_parser.add_argument("--method", choices=["affine", "mba", "split"], default="affine")
    pipe_parser.add_argument("--parts", type=int, default=2,
                             help="Number of parts for --method split (default: 2)")
    pipe_parser.add_argument("--seed", type=lambda s: bytes.fromhex(s), default=None,
                             help="hex-encoded seed bytes (default: random)")

    args = parser.parse_args(argv)

    if args.command == "encode":
        _cli_encode(args)
    elif args.command == "split":
        _cli_split(args)
    elif args.command == "pipeline":
        _cli_pipeline(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
