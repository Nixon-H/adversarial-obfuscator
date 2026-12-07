from __future__ import annotations

import hashlib
import re
import time
from scripts.z3_optional import z3

from scripts.validation.equivalence import EquivalenceChecker
from scripts.validation.ir_to_smt import IRToSMT
from scripts.preservation.report import StageResult

BITWIDTH = 64


def _strip_comma(s: str) -> str:
    return s.rstrip(",")


def _resolve_val(name: str, z3_vars: dict) -> z3.BitVecRef | None:
    name = _strip_comma(name)
    store_key = name + "_store"
    if store_key in z3_vars:
        return z3_vars[store_key]
    if name in z3_vars:
        return z3_vars[name]
    try:
        clean = name.lstrip("%")
        return z3.BitVecVal(int(clean) & ((1 << BITWIDTH) - 1), BITWIDTH)
    except (ValueError, TypeError):
        pass
    return None


_MODELED_OPCODES = frozenset({
    "ret", "alloca", "store", "load", "icmp", "select", "zext",
    "add", "sub", "mul", "udiv", "sdiv", "and", "or", "xor", "shl",
    "lshr", "ashr", "srem", "urem",
})


def _parse_llvm_ir_smt(llvm_ir: str, coverage: dict | None = None) -> tuple[z3.BoolRef, list[z3.BitVecRef], z3.BitVecRef | None]:
    z3_vars: dict[str, z3.BitVecRef] = {}
    output_var: z3.BitVecRef | None = None
    constraints: list[z3.BoolRef] = []
    param_names: list[str] = []

    func_match = re.search(r'define\s+\S+\s+@(\w+)\s*\(([^)]*)\)', llvm_ir)
    if not func_match:
        raise ValueError("could not parse LLVM IR: no function definition")

    params_str = func_match.group(2)
    if params_str.strip():
        for p in params_str.split(","):
            p = p.strip()
            m = re.match(r'\S+\s+%([\w.-]+)', p)
            if m:
                name = m.group(1)
                var = z3.BitVec(name, BITWIDTH)
                z3_vars["%" + name] = var
                param_names.append(name)

    body_match = re.search(r'define\s+\S+\s+@\w+\s*\([^)]*\)\s*\{([^}]+)\}', llvm_ir, re.DOTALL)
    if not body_match:
        raise ValueError("could not parse LLVM IR: no function definition")

    body = body_match.group(1)
    lines = []
    for line in body.split("\n"):
        line = line.strip()
        if not line or line.endswith(":"):
            continue
        lines.append(line)

    alloca_set: set[str] = set()

    for line in lines:
        result_name = None
        eq_idx = line.find(" = ")
        if eq_idx >= 0:
            maybe_result = line[:eq_idx].strip()
            if maybe_result.startswith("%"):
                result_name = maybe_result
                line = line[eq_idx + 3:].strip()

        parts = line.split()
        if not parts:
            continue
        opcode = parts[0]
        if coverage is not None:
            # LA-718: honest extraction coverage -- the pre-fix silently
            # dropped branches/phi/calls/unknown instructions and the
            # equivalence verdict never revealed that only a subset of
            # the artifact's semantics was modeled.
            base_op = opcode.split(".")[0]
            coverage["total_instructions"] = coverage.get("total_instructions", 0) + 1
            if base_op in _MODELED_OPCODES:
                coverage["modeled_instructions"] = coverage.get("modeled_instructions", 0) + 1
            else:
                coverage.setdefault("unsupported_opcodes", {}).setdefault(base_op, 0)
                coverage["unsupported_opcodes"][base_op] += 1

        if opcode == "ret":
            if len(parts) >= 3:
                val = _resolve_val(parts[2], z3_vars)
                if val is not None:
                    output_var = val

        elif opcode == "alloca" and result_name:
            alloca_set.add(result_name)

        elif opcode == "store" and len(parts) >= 5:
            val_name = _strip_comma(parts[2])
            ptr_name = parts[4]
            val = _resolve_val(val_name, z3_vars)
            if val is not None and ptr_name in alloca_set:
                z3_vars[ptr_name + "_store"] = val

        elif opcode == "load" and result_name and len(parts) >= 4:
            ptr_name = parts[3]
            store_key = ptr_name + "_store"
            if store_key in z3_vars:
                z3_vars[result_name] = z3_vars[store_key]
            elif ptr_name in alloca_set:
                z3_vars[result_name] = z3.BitVec(result_name.lstrip("%"), BITWIDTH)

        elif opcode in ("add", "sub", "mul", "udiv", "sdiv", "and", "or",
                        "xor", "shl", "lshr", "ashr", "srem", "urem"):
            if len(parts) >= 4:
                lhs = _resolve_val(parts[2], z3_vars)
                rhs = _resolve_val(parts[3], z3_vars)
                if lhs is not None and rhs is not None and result_name:
                    if opcode == "add":
                        val = lhs + rhs
                    elif opcode == "sub":
                        val = lhs - rhs
                    elif opcode == "mul":
                        val = lhs * rhs
                    elif opcode == "and":
                        val = lhs & rhs
                    elif opcode == "or":
                        val = lhs | rhs
                    elif opcode == "xor":
                        val = lhs ^ rhs
                    elif opcode == "shl":
                        val = lhs << rhs
                    elif opcode == "lshr":
                        val = z3.LShR(lhs, rhs)
                    elif opcode == "ashr":
                        val = lhs >> rhs
                    elif opcode == "udiv":
                        val = z3.BVUDiv(lhs, rhs)
                    elif opcode == "sdiv":
                        val = z3.BVSDiv(lhs, rhs)
                    elif opcode == "srem":
                        val = z3.SRem(lhs, rhs)
                    elif opcode == "urem":
                        val = z3.BVURem(lhs, rhs)
                    else:
                        val = lhs
                    z3_vars[result_name] = val

        elif opcode == "icmp" and len(parts) >= 5:
            predicate = parts[1]
            lhs = _resolve_val(parts[3], z3_vars)
            rhs = _resolve_val(parts[4], z3_vars)
            if lhs is not None and rhs is not None and result_name:
                if predicate == "eq":
                    cond = (lhs == rhs)
                elif predicate == "ne":
                    cond = (lhs != rhs)
                # z3's <, <=, >, >= on BitVecs are SIGNED comparisons;
                # LLVM's ult/ule/ugt/uge are unsigned. Conflating them
                # inverted the proof result for any icmp over values with
                # the high bit set (e.g. `icmp ult i64 %x, 0` is false for
                # every x, but signed x < 0 is true for negative inputs).
                elif predicate == "slt":
                    cond = lhs < rhs
                elif predicate == "ult":
                    cond = z3.ULT(lhs, rhs)
                elif predicate == "sle":
                    cond = lhs <= rhs
                elif predicate == "ule":
                    cond = z3.ULE(lhs, rhs)
                elif predicate == "sgt":
                    cond = lhs > rhs
                elif predicate == "ugt":
                    cond = z3.UGT(lhs, rhs)
                elif predicate == "sge":
                    cond = lhs >= rhs
                elif predicate == "uge":
                    cond = z3.UGE(lhs, rhs)
                else:
                    cond = (lhs == rhs)
                z3_vars[result_name] = z3.If(cond, z3.BitVecVal(1, BITWIDTH), z3.BitVecVal(0, BITWIDTH))

        elif opcode == "select" and len(parts) >= 7:
            # `select i1 %cond, i64 %a, i64 %b` -- the type tokens interleave
            # with the operands, so the operands are at indices 2/4/6, not
            # 1/3/4. At 1/3/4 the condition resolved to the type token `i1`
            # (never a z3 var), so the select result was never bound and the
            # downstream `ret` had no output variable.
            cond = _resolve_val(parts[2], z3_vars)
            tval = _resolve_val(parts[4], z3_vars)
            fval = _resolve_val(parts[6], z3_vars)
            if cond is not None and tval is not None and fval is not None and result_name:
                z3_vars[result_name] = z3.If(cond != 0, tval, fval)

        elif opcode == "zext" and len(parts) >= 3:
            val = _resolve_val(parts[2], z3_vars)
            if val is not None and result_name:
                z3_vars[result_name] = val

    input_vars = [v for k, v in z3_vars.items()
                  if k.startswith("%") and not re.match(r'^%\d+$', k)]
    if not input_vars:
        input_vars = [v for k, v in z3_vars.items() if k.startswith("%")]
    if coverage is not None:
        # LA-718: a conjunction of zero constraints is vacuously true --
        # it constrains NOTHING and must never read as verification
        # evidence without an explicit vacuity declaration.
        coverage["constraint_count"] = len(constraints)
        coverage["vacuous_constraints"] = not constraints
    final_formula = z3.And(*constraints) if constraints else z3.BoolVal(True)

    return final_formula, input_vars, output_var


def check_ir_llvm(
    ir_module,
    llvm_ir: str,
    timeout_ms: int = 30000,
) -> StageResult:
    start = time.time()
    # LA-719: canonical serialization, not object str()
    from scripts.preservation.canonical import canonical_hash
    input_hash = canonical_hash(ir_module)
    output_hash = hashlib.sha256(llvm_ir.encode("utf-8")).hexdigest()

    try:
        ir_translator = IRToSMT()
        ir_formula = ir_translator.translate(ir_module)
        ir_output = ir_translator.get_output_var()
        ir_inputs = ir_translator.get_input_vars()

        coverage: dict = {}
        llvm_formula, llvm_inputs, llvm_output = _parse_llvm_ir_smt(
            llvm_ir, coverage)

        all_inputs = list(set(ir_inputs) | set(llvm_inputs))

        checker = EquivalenceChecker(timeout_ms=timeout_ms)
        check_result = checker.check_with_formulas(
            ir_formula, llvm_formula,
            ir_output, llvm_output,
            all_inputs,
        )
        elapsed = (time.time() - start) * 1000

        # LA-718: honest coverage degradation.  A z3 verdict computed
        # over a PARTIAL extraction of the LLVM artifact is not evidence
        # of the artifact's real semantics: dropped branches/phi/calls
        # can encode arbitrary divergence the solver never saw.  When
        # coverage is partial or constraints are vacuous the stage
        # cannot verify -- passed is False and the coverage breakdown is
        # machine-readable in the evidence rather than the verdict
        # silently inheriting the partial extraction.
        unsupported = coverage.get("unsupported_opcodes", {})
        # LA-718 correction: vacuous constraints are LEGITIMATE for
        # pure-SSA straightline artifacts -- semantics flow through the
        # output expression trees (verified: x+1 vs x+2 correctly
        # discriminated non-equivalent), and the constraint list exists
        # only for explicit assertions.  Unsupported opcodes are the
        # real coverage loss: dropped br/phi/calls can encode arbitrary
        # divergence the solver never saw.  vacuous_constraints remains
        # in the evidence as informational metadata only.
        partial = bool(unsupported)
        cx = dict(check_result.counterexample or {})
        cx["extraction_coverage"] = {
            "total_instructions": coverage.get("total_instructions", 0),
            "modeled_instructions": coverage.get("modeled_instructions", 0),
            "unsupported_opcodes": dict(unsupported),
            "constraint_count": coverage.get("constraint_count", 0),
            "vacuous_constraints": coverage.get("vacuous_constraints", False),
        }
        verified = check_result.equivalent and not partial
        if check_result.equivalent and partial:
            cx["failure_kind"] = "partial_extraction_unverified"
            cx["note"] = (
                "z3 equivalence over a partial extraction is not evidence "
                "of artifact semantics; unsupported instructions or vacuous "
                "constraints mean the verdict cannot be trusted (LA-718)")

        return StageResult(
            stage_name="ir_llvm",
            passed=verified,
            input_hash=input_hash,
            output_hash=output_hash,
            counterexample=cx,
            duration_ms=elapsed,
        )
    except Exception as e:
        elapsed = (time.time() - start) * 1000
        return StageResult(
            stage_name="ir_llvm",
            passed=False,
            input_hash=input_hash,
            output_hash=output_hash,
            counterexample={"error": str(e)},
            duration_ms=elapsed,
        )
