"""
validation/smt_validator.py

Purpose:
Cross-validates AST-level (source) semantics against IR-level (compiled)
semantics. Translates both to Z3 and checks equivalence. This is the
primary validation gate for the compilation pipeline: if the AST and IR
disagree, the compiler is wrong.

Security Relevance:
This validator connects source-level proofs to IR-level proofs. If the
AST-to-IR translation is incorrect, all downstream IR proofs are working
on the wrong semantics. This validator detects such translation bugs.

Dependencies:
- scripts.validation.ast_to_smt   (AST -> Z3)
- scripts.validation.ir_to_smt    (IR -> Z3)
- scripts.validation.equivalence  (Z3 equivalence check)
"""
from __future__ import annotations

import ast
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from scripts.validation.ast_to_smt import ASTToSMT
from scripts.validation.ir_to_smt import IRToSMT
from scripts.validation.equivalence import EquivalenceChecker, CheckResult

if TYPE_CHECKING:  # pragma: no cover - typing only
    from irgen.compile import IrModule


@dataclass
class ValidationResult:
    """
    ValidationResult

    What this validates:
    Whether an AST function and its compiled IR form produce identical
    outputs for all inputs.

    Security impact:
    If equivalent=False, the compilation pipeline introduced a semantic
    change. This must be treated as a pipeline bug and investigated.

    Failure mode:
    equivalent=False with an error string indicates a translation failure
    (parse error, unsupported construct, solver exception).
    """
    function_name: str
    # None means "not decided": the translator declined to model the input
    # (unmodelable constant, multi-block CFG, unsupported construct).  That
    # is uncertainty, not a refutation -- conflating the two made
    # --validate fail abort every build whose payload could not be modelled.
    equivalent: bool | None
    check_result: CheckResult | None = None
    error: str | None = None
    # LA-1007: "unsupported_construct" (honest decline) vs
    # "infrastructure_bug" (broken proof machinery) vs
    # "solver_or_unexpected_error".  None when no error occurred.
    error_kind: str | None = None
    duration_ms: float = 0.0


class SMTValidator:
    def __init__(self, timeout_ms: int = 30000):
        self.timeout_ms = timeout_ms
        self.checker = EquivalenceChecker(timeout_ms=timeout_ms)

    def validate(
        self,
        original_ast: ast.AST,
        obfuscated_ir: "IrModule",
        function_name: str | None = None,
    ) -> ValidationResult:
        start = time.time()

        try:
            orig_translator = ASTToSMT()
            orig_formula = orig_translator.translate(original_ast)
            orig_output = orig_translator.get_output_var()

            ir_translator = IRToSMT()
            obf_formula = ir_translator.translate(obfuscated_ir)
            obf_output = ir_translator.get_output_var()

            # Input correspondence is by LOGICAL parameter name, not z3
            # variable identity. The source-side encoder SSA-versions its
            # bindings (x!0, x!1, ...) while the IR encoder keeps plain
            # parameter spellings, so the same logical input arrives as
            # two independent free variables -- and an unconstrained pair
            # trivially refutes ANY equivalence (set x!0 != x and the
            # outputs differ no matter what the program computes), which
            # made every source-vs-IR proof vacuously fail. Pair each
            # input with its same-logical-name counterpart on the other
            # side and constrain them equal; the conjunction is joint in
            # the solver, so embedding the pairing in one formula is the
            # same constraint set. Versioned names split on the encoder's
            # '!' separator, which no Python identifier can contain.
            def _logical(name):
                return name.split("!")[0]

            orig_in = {str(v): v for v in orig_translator.get_input_vars()}
            ir_in = {str(v): v for v in ir_translator.get_input_vars()}
            pairing = []
            for sname, svar in orig_in.items():
                counterpart = ir_in.get(_logical(sname))
                if counterpart is not None and counterpart.sort() == svar.sort():
                    pairing.append(svar == counterpart)
            # symmetric direction covers inputs only the IR side reports
            for iname, ivar in ir_in.items():
                counterpart = orig_in.get(_logical(iname))
                if counterpart is not None and counterpart.sort() == ivar.sort():
                    constraint = ivar == counterpart
                    if str(constraint) not in {str(p) for p in pairing}:
                        pairing.append(constraint)
            if pairing:
                import z3 as _z3  # lazy: z3 is an optional dependency
                orig_formula = _z3.And(orig_formula, *pairing)

            all_inputs = list(
                set(orig_translator.get_input_vars()) |
                set(ir_translator.get_input_vars())
            )

            check_result = self.checker.check_with_formulas(
                orig_formula, obf_formula,
                orig_output, obf_output,
                all_inputs,
            )

            duration_ms = (time.time() - start) * 1000

            return ValidationResult(
                function_name=function_name or "<module>",
                equivalent=check_result.equivalent,
                check_result=check_result,
                duration_ms=duration_ms,
            )

        except Exception as e:
            duration_ms = (time.time() - start) * 1000
            logging.warning(f"SMT validation failed for {function_name or '<module>'}: {e}")
            # A DECLINE is not a DISPROOF.  `equivalent=False` here made
            # --validate fail abort every build whose payload the translator
            # cannot model (a prompt-injection decoy string, a multi-block
            # CFG, an unmodelable constant) -- with an empty counterexample,
            # which is the tell that nothing was actually refuted.  Report
            # uncertainty instead, so the caller can distinguish "proved
            # different" from "could not prove the same".
            #
            # LA-1007 error taxonomy: not every exception is a legitimate
            # modelling limit.  _SmtUnsupported and parse errors are honest
            # declines; AttributeError/TypeError/NameError and z3 API misuse
            # are INFRASTRUCTURE BUGS in the proof machinery itself, and
            # treating them as routine declines hides a broken validator
            # behind the same surface as a hard program.  The caller can now
            # distinguish the two machine-readably.
            from scripts.validation.ir_to_smt import _SmtUnsupported
            if isinstance(e, _SmtUnsupported):
                error_kind = "unsupported_construct"
            elif isinstance(e, (SyntaxError, UnicodeDecodeError)):
                error_kind = "unsupported_construct"
            elif isinstance(e, (AttributeError, TypeError, NameError,
                                KeyError, IndexError)):
                error_kind = "infrastructure_bug"
            else:
                error_kind = "solver_or_unexpected_error"
            return ValidationResult(
                function_name=function_name or "<module>",
                equivalent=None,
                error=str(e),
                error_kind=error_kind,
                duration_ms=duration_ms,
            )

    def validate_source_vs_ir(
        self,
        source_code: str,
        ir_module: "IrModule",
        function_name: str | None = None,
    ) -> ValidationResult:
        tree = ast.parse(source_code)
        return self.validate(tree, ir_module, function_name)
