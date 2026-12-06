"""
validation/ast_to_smt.py

Purpose:
Translates Python AST nodes into Z3 BitVec formulas. Supports assignments,
returns, conditionals (If/IfExp), binary/unary/compare operations, and
function definitions. Used as the front-end for SMT-based equivalence
checking of source-level transformations.

Security Relevance:
This translator defines the formal semantics of the Python subset that
the obfuscation pipeline can safely transform. Any mismatch between this
model and actual Python semantics can cause the proof system to certify
incorrect transformations as safe.

Dependencies:
- ast (Python standard library)
- z3 (BitVec solver)
"""
from __future__ import annotations
import ast
from scripts.z3_optional import z3


class _SmtUnsupported(Exception):
    """The expression has no faithful bit-vector SMT encoding.

    Raising this (instead of mapping to a constant) lets the proof DECLINE:
    an unprovable transformation must never come back as "equivalent".
    """

BITWIDTH = 64


def _as_bool(expr):
    """Coerce a Z3 expression to Bool so z3.And accepts it.

    The AST translator models values as BitVecs, but the assert lists that
    feed z3.And can receive a BitVec (an `a and b` select, a widened
    comparison, a call stub).  z3.And accepts Bool only, and passing a
    BitVec raised
      "Sort mismatch at argument #1 for function
       (declare-fun and (Bool Bool) Bool) supplied sort is (_ BitVec 64)",
    which --validate fail reported as a build failure.  A BitVec is truthy
    iff non-zero.
    """
    if z3.is_bool(expr):
        return expr
    if z3.is_bv(expr):
        return expr != z3.BitVecVal(0, expr.size())
    return z3.BoolVal(bool(expr))


def _bv(name):
    """Create a BitVec variable with the given name."""
    return z3.BitVec(name, BITWIDTH)


def _bvslt(a, b):
    """Signed less-than for BitVec."""
    return a < b


def _bvsle(a, b):
    """Signed less-or-equal for BitVec."""
    return a <= b


def _bvsgt(a, b):
    """Signed greater-than for BitVec."""
    return a > b


def _bvsge(a, b):
    """Signed greater-or-equal for BitVec."""
    return a >= b


def _bvudiv(a, b):
    """Unsigned division for BitVec."""
    return z3.BVUDiv(a, b)


def _bvsdiv(a, b):
    """Signed division for BitVec."""
    return z3.BVSDiv(a, b)


def _bvsmod(a, b):
    """Signed modulo for BitVec."""
    return z3.SRem(a, b)


class ASTToSMT:
    """
    Translates a Python AST into a Z3 Bool formula encoding the program's
    semantics. Tracks assigned variables and the single output variable.

    What it validates:
    - Assignment stores the RHS BitVec expression to the LHS variable.
    - Return sets the output variable.
    - If/IfExp creates an ITE (if-then-else) in Z3.
    - Binary, unary, and comparison ops are translated to BitVec operations.

    Security impact:
    If this translator is too permissive (e.g., ignores a side effect), the
    proof system may certify transformations that actually change behavior.

    Failure mode:
    Unsupported AST nodes return BitVecVal(0), silently truncating the
    program's semantics. This can cause false equivalence claims.
    """
    def __init__(self):
        self.z3_vars: dict[str, z3.BitVecRef] = {}
        self._versions: dict[str, int] = {}
        self._output_var: z3.BitVecRef | None = None
        # Assignments per name along the current control-flow path.  The
        # encoding constrains ONE z3 variable per name, so a second
        # assignment on the same path adds a second equality on the same
        # variable -- `x = 1; x = x + 1` yields `x == 1 /\ x == x + 1`,
        # which is UNSAT, and an UNSAT formula makes the equivalence
        # solver answer "equivalent" for ANY pair of programs.  That
        # vacuously false-certified transformations (verified: two
        # programs returning different constants came back equivalent).
        # Non-SSA code cannot be modelled by this encoding: decline.

    def _ensure_var(self, name: str) -> z3.BitVecRef:
        """LA-1002: SSA read resolution -- the CURRENT version of the name.

        Version 0 is the unconstrained input; assignments mint fresh
        versions, so a write can never retroactively constrain the input
        the way the single-variable encoding did.
        """
        version = self._versions.get(name, 0)
        vname = "%s!%d" % (name, version)
        if vname not in self.z3_vars:
            self.z3_vars[vname] = _bv(vname)
        return self.z3_vars[vname]

    def _versioned(self, name: str, version: int) -> z3.BitVecRef:
        vname = "%s!%d" % (name, version)
        if vname not in self.z3_vars:
            self.z3_vars[vname] = _bv(vname)
        return self.z3_vars[vname]

    def _fresh_write_var(self, name: str) -> z3.BitVecRef:
        """Mint the next SSA version of ``name`` for an assignment."""
        version = self._versions.get(name, 0) + 1
        self._versions[name] = version
        vname = "%s!%d" % (name, version)
        self.z3_vars[vname] = _bv(vname)
        return self.z3_vars[vname]

    def translate(self, node: ast.AST) -> z3.BoolRef:
        if isinstance(node, ast.Module):
            stmts = node.body
        elif isinstance(node, ast.FunctionDef):
            return self._translate_function(node)
        else:
            stmts = [node]

        asserts = []
        for stmt in stmts:
            result = self._translate_stmt(stmt)
            if result is not None:
                asserts.append(result)
        return z3.And(*[_as_bool(_x) for _x in asserts]) if asserts else z3.BoolVal(True)

    def _translate_stmt(self, stmt: ast.AST):
        if isinstance(stmt, ast.Assign):
            return self._translate_assign(stmt)
        elif isinstance(stmt, ast.AnnAssign):
            # `x: int = 5` is an assignment; a bare `x: int` binds nothing.
            if stmt.value is not None:
                return self._translate_assign(stmt)
            return None
        elif isinstance(stmt, ast.Return):
            return self._translate_return(stmt)
        elif isinstance(stmt, ast.If):
            return self._translate_if(stmt)
        elif isinstance(stmt, ast.Expr):
            # An expression statement imposes NO constraint: `x` on its own
            # line does not mean `x != 0`.  It used to be And-ed into the
            # formula as `value != 0`, which contradicted preceding
            # assignments (`x = 0` then `x` gave `x == 0 /\ x != 0` -- UNSAT,
            # hence vacuous "equivalent" proofs).  The expression is still
            # translated so unmodelable constructs decline, but its value
            # is not a fact about the program.
            #
            # LA-1004: a CALL in discarded position exists only for its
            # side effects, which this pure-integer model cannot
            # represent -- abstracting it to nothing certified deletion
            # of side effects as equivalence (`g(); return 1` vs
            # `return 1`).  Decline.
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Call):
                    raise _SmtUnsupported(
                        "discarded-call side effects unmodelable")
            if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                # Docstrings are semantically inert here, not unmodelable
                # data: skipping them must not force a decline.
                return None
            self._translate_expr(stmt.value)
            return None
        elif isinstance(stmt, ast.Pass):
            return None
        elif isinstance(stmt, ast.FunctionDef):
            return self._translate_function(stmt)
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            # Module objects have no bit-vector encoding, but any USE of the
            # imported object (attribute access, calls into it) hits the
            # expression-level decline, so the binding itself may be dropped.
            return None
        # Every other statement type (For, While, AugAssign, Try, With,
        # Delete, Raise, Assert, ClassDef, Global, ...) changes program
        # semantics in ways this encoding cannot model.  Silently dropping
        # them truncated the program: `x = 1; x += 5; return x` was proven
        # equal to `x = 1; return x` because the AugAssign vanished.  The
        # proof must DECLINE.
        raise _SmtUnsupported(
            "unsupported statement: %s" % type(stmt).__name__)

    def _translate_function(self, node: ast.FunctionDef) -> z3.BoolRef:
        body_asserts = []
        self._output_var = None
        for stmt in node.body:
            result = self._translate_stmt(stmt)
            if result is not None:
                body_asserts.append(result)
        return z3.And(*[_as_bool(_x) for _x in body_asserts]) if body_asserts else z3.BoolVal(True)

    def _translate_assign(self, node: ast.Assign) -> z3.BoolRef | None:
        val = self._translate_expr(node.value)
        raw_targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        targets = []
        for t in raw_targets:
            if isinstance(t, ast.Name):
                # LA-1002: genuine SSA -- the write mints a FRESH version,
                # so `x = 1` constrains x!1 while reads of the input x!0
                # stay unconstrained.  Reassignment is no longer special:
                # `x = 1; x = x + 1` encodes x!1 == 1 /\ x!2 == x!1 + 1,
                # exactly the program's semantics.
                var = self._fresh_write_var(t.id)
                targets.append(var == val)
            else:
                # Tuple unpacking, subscript and attribute stores all bind or
                # mutate state this encoding cannot represent; dropping them
                # silently truncated the program's semantics.
                raise _SmtUnsupported(
                    "unsupported assignment target: %s" % type(t).__name__)
        return z3.And(*[_as_bool(_x) for _x in targets]) if targets else None

    def _translate_return(self, node: ast.Return):
        if node.value is not None:
            val = self._translate_expr(node.value)
            self._output_var = val
        return None

    def _translate_if(self, node: ast.If) -> z3.BoolRef | None:
        cond = self._translate_expr(node.test)
        cond_bool = (cond != 0)

        prev_output = self._output_var

        # LA-1002: SSA phi merge.  Versions are path-scoped: each branch
        # starts from the pre-if versions; afterwards every name written in
        # EITHER branch resolves to a fresh phi version constrained by the
        # branch condition -- exactly the control-flow semantics.
        base_versions = dict(self._versions)

        self._output_var = None
        then_asserts = []
        for stmt in node.body:
            r = self._translate_stmt(stmt)
            if r is not None:
                then_asserts.append(r)
        then_output = self._output_var
        then_versions = dict(self._versions)

        self._versions = dict(base_versions)
        self._output_var = None
        else_asserts = []
        for stmt in node.orelse:
            r = self._translate_stmt(stmt)
            if r is not None:
                else_asserts.append(r)
        else_output = self._output_var
        else_versions = dict(self._versions)

        # phi: names written in either branch merge through the condition
        phi_asserts = []
        for name in set(then_versions) | set(else_versions):
            tv = then_versions.get(name, 0)
            ev = else_versions.get(name, 0)
            bv = base_versions.get(name, 0)
            if tv == bv and ev == bv:
                continue  # untouched in both branches
            then_var = self._versioned(name, tv)
            else_var = self._versioned(name, ev)
            phi = self._fresh_write_var(name)
            phi_asserts.append(phi == z3.If(cond_bool, then_var, else_var))

        if then_output is not None and else_output is not None:
            self._output_var = z3.If(cond_bool, then_output, else_output)
        elif then_output is not None:
            if prev_output is None:
                raise _SmtUnsupported(
                    "if without else has no prior output value")
            self._output_var = z3.If(cond_bool, then_output, prev_output)
        elif else_output is not None:
            if prev_output is None:
                raise _SmtUnsupported(
                    "if without then-output has no prior output value")
            self._output_var = z3.If(cond_bool, prev_output, else_output)
        else:
            self._output_var = prev_output

        then_expr = z3.And(*[_as_bool(_x) for _x in then_asserts]) if then_asserts else z3.BoolVal(True)
        else_expr = z3.And(*[_as_bool(_x) for _x in else_asserts]) if else_asserts else z3.BoolVal(True)
        branch_expr = z3.If(cond_bool, then_expr, else_expr)
        if phi_asserts:
            # phi equalities hold on BOTH paths: phi == If(cond, then_v,
            # else_v) is an unconditional fact about the merged state.
            return z3.And(_as_bool(branch_expr),
                          *[_as_bool(p) for p in phi_asserts])
        return branch_expr

    def _translate_expr(self, node: ast.AST) -> z3.BitVecRef:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                return z3.BitVecVal(1 if node.value else 0, BITWIDTH)
            if isinstance(node.value, int):
                # LA-1003: Python ints are arbitrary precision; silently
                # masking to 64 bits equates values differing by 2**64
                # (x + 2**64 encoded as x + 0 -- a fabricated proof).
                # The 64-bit model is sound only for values it can
                # represent; anything wider is honestly unsupported.
                v = node.value
                if not (-(1 << (BITWIDTH - 1)) <= v < (1 << BITWIDTH)):
                    raise _SmtUnsupported(
                        "constant %d outside 64-bit model range -- "
                        "arbitrary-precision semantics unverifiable" % v)
                return z3.BitVecVal(v % (1 << BITWIDTH), BITWIDTH)
            # None, str, bytes, float and complex have no faithful
            # bit-vector encoding.  Mapping them to 0 proved false
            # equivalences (e.g. "abc" == "xyz").
            raise _SmtUnsupported("constant %r" % (node.value,))
        elif isinstance(node, ast.Name):
            return self._ensure_var(node.id)
        elif isinstance(node, ast.UnaryOp):
            return self._translate_unaryop(node)
        elif isinstance(node, ast.BinOp):
            return self._translate_binop(node)
        elif isinstance(node, ast.Compare):
            return self._translate_compare(node)
        elif isinstance(node, ast.IfExp):
            return self._translate_ifexp(node)
        elif isinstance(node, ast.BoolOp):
            # `a and b` / `a or b` have no BoolOp handler, so the node fell
            # through to the decline below -- but only when it reached the
            # translator directly.  When a BoolOp appeared inside an assert
            # list, its operands (BitVecs) reached z3.And and raised
            #   "Sort mismatch ... (declare-fun and (Bool Bool) Bool)
            #    supplied sort is (_ BitVec 64)"
            # which --validate fail reported as a FAILURE with an empty
            # counterexample and aborted the build.  Model it as a bit-vector
            # select: Python's `and` yields one of its operands, so the
            # result is a BitVec, keeping the sort consistent.
            return self._translate_boolop(node)
        elif isinstance(node, ast.Call):
            return self._translate_call(node)
        # An unsupported expression mapped to a constant silently proved
        # false equivalences (audit round 2): the proof must DECLINE.
        raise _SmtUnsupported(ast.dump(node)[:120])

    def _translate_unaryop(self, node: ast.UnaryOp) -> z3.BitVecRef:
        operand = self._translate_expr(node.operand)
        if isinstance(node.op, ast.UAdd):
            return operand
        elif isinstance(node.op, ast.USub):
            return -operand
        elif isinstance(node.op, ast.Invert):
            return ~operand
        elif isinstance(node.op, ast.Not):
            return z3.If((operand != 0), z3.BitVecVal(0, BITWIDTH), z3.BitVecVal(1, BITWIDTH))
        return operand

    def _translate_binop(self, node: ast.BinOp) -> z3.BitVecRef:
        lhs = self._translate_expr(node.left)
        rhs = self._translate_expr(node.right)
        if isinstance(node.op, ast.Add):
            return lhs + rhs
        elif isinstance(node.op, ast.Sub):
            return lhs - rhs
        elif isinstance(node.op, ast.Mult):
            return lhs * rhs
        elif isinstance(node.op, ast.Div):
            # Python / is float division: bit-vectors cannot model it.
            raise _SmtUnsupported("true division /")
        elif isinstance(node.op, ast.FloorDiv):
            # Python // floors toward -inf; both UDiv and SDiv truncate
            # toward zero, so results differ for negative operands.
            raise _SmtUnsupported("floor division //")
        elif isinstance(node.op, ast.Mod):
            # Python % is floored modulo; SRem/SMod differ for negatives.
            raise _SmtUnsupported("floored modulo %")
        elif isinstance(node.op, ast.BitXor):
            return lhs ^ rhs
        elif isinstance(node.op, ast.BitAnd):
            return lhs & rhs
        elif isinstance(node.op, ast.BitOr):
            return lhs | rhs
        elif isinstance(node.op, ast.LShift):
            return lhs << rhs
        elif isinstance(node.op, ast.RShift):
            # Python >> is arithmetic on signed ints; LShR is logical and
            # differs for any negative value.
            return lhs >> rhs
        elif isinstance(node.op, ast.Pow):
            raise _SmtUnsupported("power operator **")
        raise _SmtUnsupported(type(node.op).__name__)

    def _translate_compare(self, node: ast.Compare) -> z3.BitVecRef:
        left = self._translate_expr(node.left)
        conds = []
        for op, comparator in zip(node.ops, node.comparators):
            right = self._translate_expr(comparator)
            if isinstance(op, ast.Eq):
                cond = (left == right)
            elif isinstance(op, ast.NotEq):
                cond = (left != right)
            elif isinstance(op, ast.Lt):
                cond = _bvslt(left, right)
            elif isinstance(op, ast.LtE):
                cond = _bvsle(left, right)
            elif isinstance(op, ast.Gt):
                cond = _bvsgt(left, right)
            elif isinstance(op, ast.GtE):
                cond = _bvsge(left, right)
            else:
                # In/NotIn/Is/IsNot and anything else have no faithful
                # bit-vector encoding; `==` was a false equivalence.
                raise _SmtUnsupported(type(op).__name__)
            conds.append(cond)
            # Python chains comparisons: `a < b < c` is `(a < b) and (b < c)`.
            # The next comparison must start from the RAW comparator value,
            # not from the 0/1 result of the previous one.  Feeding the
            # booleanised result forward compared `1` or `0` against c, so
            # e.g. `0 < 5 < 3` modelled as `(0<5)=1 then 1<3` = true while
            # Python evaluates it false -- a wrong-semantics encoding that
            # both false-certified rewrites and false-refuted correct ones.
            left = right
        if len(conds) == 1:
            final = conds[0]
        else:
            final = z3.And(*conds)
        return z3.If(final, z3.BitVecVal(1, BITWIDTH), z3.BitVecVal(0, BITWIDTH))

    def _translate_ifexp(self, node: ast.IfExp) -> z3.BitVecRef:
        cond = self._translate_expr(node.test)
        cond_bool = (cond != 0)
        true_val = self._translate_expr(node.body)
        false_val = self._translate_expr(node.orelse)
        return z3.If(cond_bool, true_val, false_val)

    def _translate_boolop(self, node: ast.BoolOp) -> z3.BitVecRef:
        """Model `a and b` / `a or b` as a bit-vector select.

        Python's `and`/`or` return one of their OPERANDS, not a bool, so the
        faithful BitVec encoding is a select on the first operand's
        truthiness.  This keeps the sort a BitVec, which is what the
        surrounding assert lists and `z3.And` sites expect after coercion.
        """
        is_and = isinstance(node.op, ast.And)
        result = self._translate_expr(node.values[0])
        for value_node in node.values[1:]:
            rhs = self._translate_expr(value_node)
            cond = result != z3.BitVecVal(0, BITWIDTH)
            result = z3.If(cond, rhs, result) if is_and else z3.If(cond, result, rhs)
        return result

    def _translate_call(self, node: ast.Call) -> z3.BitVecRef:
        """Uninterpreted-function treatment with congruence keying.

        LA-1004: fresh-per-site variables were unconstrained in BOTH
        directions -- identical calls could be distinguished by the
        solver, and discarded calls vanished entirely.  Calls now key
        on (callee, argument-structure): identical calls within a
        program share one variable, which is the standard uninterpreted
        -function soundness condition.  Side effects remain unmodelable
        (discarded-position calls decline above).
        """
        key = ast.dump(node)
        vname = "_call_%x" % (hash(key) & 0xFFFFFFFF)
        if vname not in self.z3_vars:
            self.z3_vars[vname] = z3.BitVec(vname, BITWIDTH)
        return self.z3_vars[vname]

    def get_output_var(self) -> z3.BitVecRef | None:
        return self._output_var

    def get_input_vars(self) -> list[z3.BitVecRef]:
        return list(self.z3_vars.values())

    def get_input_var_names(self) -> list[str]:
        return list(self.z3_vars.keys())


def ast_to_smt_formula(source_code: str) -> tuple[z3.BoolRef, ASTToSMT]:
    tree = ast.parse(source_code)
    translator = ASTToSMT()
    formula = translator.translate(tree)
    return formula, translator
