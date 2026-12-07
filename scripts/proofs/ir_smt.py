"""Shared, fail-closed SMT encoding for the straight-line IR proof helpers.

The older mutation/JIT provers each carried a copy of a token parser that
evaluated every operator left-to-right, independently alpha-renamed free
inputs, and compared intermediate temporaries while ignoring ``ret``.  Those
three properties made non-equivalent programs verify as equivalent.  This
module implements one small parser with explicit precedence and compares the
programs' observable outputs over shared free-input names.

Supported IR subset:
  * SSA-style assignments ``%dst = <bit-vector expression>``
  * one optional ``ret <expression>``; when omitted, the final assignment is
    treated as the observable result for compatibility with the repository's
    legacy IR snippets
  * variables are 64-bit bit-vectors; undefined variables are free inputs
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional

from scripts.z3_optional import z3

BITWIDTH = 64


class IRParseError(ValueError):
    """The input is outside the supported straight-line IR subset."""


@dataclass
class IRProgram:
    formula: z3.BoolRef
    output: z3.BitVecRef
    inputs: dict[str, z3.BitVecRef]
    definitions: set[str]
    output_kind: str


@dataclass
class IRComparison:
    equivalent: bool
    counterexample: Optional[dict[str, int | str]] = None
    solver_result: str = ""
    error: Optional[str] = None
    # LA-752: the observable-output contract of each compared program.
    # "return" is an explicit runtime contract; "final_definition" is an
    # INFERRED compatibility fallback -- verdicts conditioned on inferred
    # contracts are weaker evidence and must say so.
    original_output_kind: str = ""
    mutated_output_kind: str = ""
    output_contract_inferred: bool = False
    output_contract_mismatch: bool = False


_TOKEN_RE = re.compile(
    r"\s*(?:"
    r"(%[A-Za-z_]\w*)"
    r"|(0x[0-9a-fA-F]+|\d+)"
    r"|(<<|>>|//|[+\-*/%^&|~()])"
    r")"
)

_BINARY_PRECEDENCE = {
    "|": 10,
    "^": 20,
    "&": 30,
    "<<": 40,
    ">>": 40,
    "+": 50,
    "-": 50,
    "*": 60,
    "/": 60,
    "//": 60,
    "%": 60,
}


def _tokenize(rhs: str) -> list[str]:
    tokens: list[str] = []
    pos = 0
    while pos < len(rhs):
        match = _TOKEN_RE.match(rhs, pos)
        if match is None:
            raise IRParseError(f"unrecognized token in RHS {rhs!r} at offset {pos}")
        token = match.group(1) or match.group(2) or match.group(3)
        tokens.append(token)
        pos = match.end()
    if not tokens:
        raise IRParseError(f"empty RHS expression: {rhs!r}")
    return tokens


class _RHSParser:
    def __init__(self, tokens: list[str], resolve_var: Callable[[str], z3.BitVecRef]):
        self.tokens = tokens
        self.pos = 0
        self.resolve_var = resolve_var

    def parse(self) -> z3.BitVecRef:
        expr = self._parse_binary(0)
        if self.pos != len(self.tokens):
            raise IRParseError(f"unexpected token {self.tokens[self.pos]!r}")
        return expr

    def _peek(self) -> Optional[str]:
        if self.pos >= len(self.tokens):
            return None
        return self.tokens[self.pos]

    def _take(self) -> str:
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def _parse_binary(self, min_precedence: int) -> z3.BitVecRef:
        left = self._parse_unary()
        while True:
            op = self._peek()
            precedence = _BINARY_PRECEDENCE.get(op or "", -1)
            if precedence < min_precedence:
                return left
            self._take()
            right = self._parse_binary(precedence + 1)
            left = self._apply(op, left, right)

    def _parse_unary(self) -> z3.BitVecRef:
        token = self._peek()
        if token is None:
            raise IRParseError("unexpected end of expression")
        if token == "~":
            self._take()
            return ~self._parse_unary()
        if token == "-":
            self._take()
            return -self._parse_unary()
        if token == "+":
            self._take()
            return self._parse_unary()
        return self._parse_primary()

    def _parse_primary(self) -> z3.BitVecRef:
        token = self._take()
        if token == "(":
            expr = self._parse_binary(0)
            if self._peek() != ")":
                raise IRParseError("missing closing parenthesis")
            self._take()
            return expr
        if token.startswith("%"):
            return self.resolve_var(token)
        if re.fullmatch(r"0x[0-9a-fA-F]+|\d+", token):
            base = 16 if token.startswith("0x") else 10
            value = int(token, base) & ((1 << BITWIDTH) - 1)
            return z3.BitVecVal(value, BITWIDTH)
        raise IRParseError(f"expected variable, number, or '('; got {token!r}")

    @staticmethod
    def _apply(op: str, left: z3.BitVecRef, right: z3.BitVecRef) -> z3.BitVecRef:
        """Encode a Python-level arithmetic operator in signed BitVec semantics.

        LA-751: the pre-fix encoded `/` and `//` as z3.UDiv, `%` as URem,
        and `>>` as logical shift -- UNSIGNED machine operations.  For any
        negative operand (every BitVec input with the high bit set) these
        verify different semantics than Python execution: Python floor-
        divides toward -inf, its modulo follows the divisor's sign, and
        right shift is arithmetic.  Equivalence proofs over unsigned
        encodings certify behavior the runtime never exhibits.

        The encoding now uses the signed interpretation matching Python:
        - division truncates via SDiv then corrects toward -inf when the
          operands' signs differ and the division is inexact (floor);
        - modulo is a - floor(a/b)*b, matching Python exactly;
        - right shift is arithmetic (sign-preserving).
        Division-by-zero inputs remain outside the modeled contract:
        Python raises there, so equivalence is conditional on defined
        behavior, declared in ARITHMETIC_SEMANTICS.
        """
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op in ("/", "//"):
            # Python floor division: truncating SDiv corrected toward -inf
            # when signs differ and the division is inexact.
            q = left / right  # z3 `/` on BitVec is signed SDiv
            rem = left % right  # signed remainder, sign of dividend
            signs_differ = (left < 0) != (right < 0)
            inexact = rem != 0
            return z3.If(z3.And(signs_differ, inexact), q - 1, q)
        if op == "%":
            # Python modulo: a - floor(a/b) * b -- sign follows the divisor.
            q = left / right
            rem = left % right
            signs_differ = (left < 0) != (right < 0)
            inexact = rem != 0
            floor_q = z3.If(z3.And(signs_differ, inexact), q - 1, q)
            return left - floor_q * right
        if op == "^":
            return left ^ right
        if op == "&":
            return left & right
        if op == "|":
            return left | right
        if op == "<<":
            return left << right
        if op == ">>":
            # arithmetic shift: sign-preserving, matching Python.
            return left >> right  # z3 `>>` on BitVec is arithmetic
        raise IRParseError(f"unknown operator {op!r}")


# LA-751: the arithmetic-semantics contract this prover certifies.
# Equivalence verdicts are valid only within it.
ARITHMETIC_SEMANTICS = (
    "signed_bitvec64_python_floor_division_modulo_arithmetic_shift; "
    "division_by_zero_inputs_outside_model_python_raises; "
    "wraparound_at_64_bits_differs_from_python_arbitrary_precision"
)


def parse_rhs(rhs: str, resolve_var: Callable[[str], z3.BitVecRef]) -> z3.BitVecRef:
    """Parse an RHS expression with standard arithmetic/bitwise precedence."""
    return _RHSParser(_tokenize(rhs.strip()), resolve_var).parse()


def _split_assignment(line: str) -> Optional[tuple[str, str]]:
    if "=" not in line or "->" in line:
        return None
    lhs, rhs = line.split("=", 1)
    lhs = lhs.strip()
    if not re.fullmatch(r"%[A-Za-z_]\w*", lhs):
        return None
    return lhs, rhs.strip()


def parse_ir_program(ir_code: str, namespace: str) -> IRProgram:
    """Translate one straight-line IR program to constraints and an output.

    Variables defined in this program are namespaced so they cannot capture or
    be captured by variables in the other side of an equivalence query.  Free
    variables deliberately keep their source-level names: inputs are the only
    shared symbols and must never be independently alpha-renamed.
    """
    raw_lines = [line.strip() for line in ir_code.splitlines()]
    lines = [line for line in raw_lines if line and not line.startswith(";")]

    assignments: list[tuple[str, str]] = []
    for line in lines:
        split = _split_assignment(line)
        if split is not None:
            assignments.append(split)
    definitions = {lhs for lhs, _ in assignments}
    if len(definitions) != len(assignments):
        raise IRParseError("duplicate assignment to an SSA variable")

    inputs: dict[str, z3.BitVecRef] = {}
    locals_: dict[str, z3.BitVecRef] = {}
    defined_so_far: set[str] = set()
    constraints: list[z3.BoolRef] = []
    output: Optional[z3.BitVecRef] = None
    output_kind = ""
    last_definition: Optional[z3.BitVecRef] = None
    saw_return = False

    def resolve_var(name: str) -> z3.BitVecRef:
        if name in definitions:
            if name not in defined_so_far:
                raise IRParseError(f"use before definition: {name}")
            return locals_[name]
        if name not in inputs:
            inputs[name] = z3.BitVec(name, BITWIDTH)
        return inputs[name]

    for line in lines:
        if line.startswith("func @") or line.startswith("block "):
            continue
        split = _split_assignment(line)
        if split is not None:
            lhs, rhs = split
            rhs_expr = parse_rhs(rhs, resolve_var)
            local = z3.BitVec(f"{namespace}:{lhs}", BITWIDTH)
            locals_[lhs] = local
            constraints.append(local == rhs_expr)
            defined_so_far.add(lhs)
            last_definition = local
            continue

        ret_match = re.fullmatch(r"ret(?:\s+[A-Za-z][A-Za-z0-9_]*)?\s+(.+)", line)
        if ret_match:
            if saw_return:
                raise IRParseError("multiple returns are outside the straight-line subset")
            saw_return = True
            output = parse_rhs(ret_match.group(1).strip(), resolve_var)
            output_kind = "return"
            continue

        raise IRParseError(f"unsupported IR line: {line!r}")

    if output is None:
        if last_definition is None:
            raise IRParseError("no observable output (no return or definition)")
        output = last_definition
        output_kind = "final_definition"

    formula = z3.And(*constraints) if constraints else z3.BoolVal(True)
    return IRProgram(
        formula=formula,
        output=output,
        inputs=inputs,
        definitions=definitions,
        output_kind=output_kind,
    )


def compare_ir_programs(original: str, mutated: str, timeout_ms: int) -> IRComparison:
    """Compare two straight-line IR programs for all shared free inputs.

    UNSAT of ``output_original != output_mutated`` is universal equivalence.
    Parse errors, variable capture, and solver ``unknown`` are all reported as
    non-equivalence by callers; this function itself raises only parse errors.
    """
    orig = parse_ir_program(original, "orig")
    mut = parse_ir_program(mutated, "mut")

    capture = ((set(orig.inputs) & mut.definitions)
               | (set(mut.inputs) & orig.definitions))
    if capture:
        raise IRParseError(
            "input/local variable capture across compared programs: "
            + ",".join(sorted(capture))
        )

    # LA-752: honestly surface the output-contract provenance.  An
    # inferred final-definition contract is NOT the runtime's observable
    # contract -- dead or intermediate SSA state can be promoted to
    # "output" by the fallback, so equivalence under inference is weaker
    # evidence.  A KIND MISMATCH (one explicit return vs one inferred)
    # means the programs' observable channels are structurally different
    # and the verdict is conditioned on compatibility reinterpretation.
    contract_kwargs = {
        "original_output_kind": orig.output_kind,
        "mutated_output_kind": mut.output_kind,
        "output_contract_inferred": (
            orig.output_kind == "final_definition"
            or mut.output_kind == "final_definition"
        ),
        "output_contract_mismatch": orig.output_kind != mut.output_kind,
    }

    solver = z3.Solver()
    solver.set("timeout", timeout_ms)
    solver.add(orig.formula)
    solver.add(mut.formula)
    solver.add(orig.output != mut.output)
    result = solver.check()

    if result == z3.unsat:
        return IRComparison(equivalent=True, solver_result=str(result), **contract_kwargs)
    if result == z3.sat:
        model = solver.model()
        counterexample: dict[str, int | str] = {}
        for name, var in sorted((orig.inputs | mut.inputs).items()):
            value = model.eval(var, model_completion=True)
            try:
                counterexample[name] = value.as_long()
            except (AttributeError, TypeError):
                counterexample[name] = str(value)
        try:
            counterexample["original_output"] = model.eval(
                orig.output, model_completion=True
            ).as_long()
            counterexample["mutated_output"] = model.eval(
                mut.output, model_completion=True
            ).as_long()
        except (AttributeError, TypeError):
            pass
        return IRComparison(
            equivalent=False,
            counterexample=counterexample,
            **contract_kwargs,
            solver_result=str(result),
        )
    return IRComparison(
        equivalent=False,
        counterexample={"error": "solver unknown"},
        solver_result=str(result),
        error="solver unknown",
        **contract_kwargs,
    )
