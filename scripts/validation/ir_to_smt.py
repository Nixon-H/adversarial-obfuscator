"""
validation/ir_to_smt.py

Purpose:
Translates Nixon IR module objects into Z3 BitVec formulas. Handles basic
arithmetic/logic instructions, comparisons, phi nodes, memory (load/store),
block terminators (jmp/br/ret), and control-flow dispatch via a state
variable.

Security Relevance:
This is the bridge between the IR representation and the SMT proof system.
If the translation is incorrect, the IR-level proofs (mutation, fragment,
VM correctness) are meaningless. The translator must faithfully model IR
semantics.

Dependencies:
- z3 (BitVec solver)
"""
from __future__ import annotations
from scripts.z3_optional import z3

BITWIDTH = 64


class _SmtUnsupported(Exception):
    """The module cannot be faithfully modeled by this translator.

    Raising (instead of returning a vacuous True) lets the caller record a
    decline rather than a proof.
    """


def _as_bool(expr):
    """Coerce a Z3 expression to Bool so it can be used in If/And.

    A block formula is a BitVec (the block's output value), while the
    dispatch guards are Bool.  z3.If requires both branches to share a
    sort, and z3.And accepts Bool only -- feeding a BitVec raised
    "Sort mismatch at argument #1 for function (declare-fun and
    (Bool Bool) Bool) supplied sort is (_ BitVec 64)", which aborted the
    build under --validate fail.  A BitVec is truthy iff non-zero.
    """
    if z3.is_bool(expr):
        return expr
    if z3.is_bv(expr):
        return expr != z3.BitVecVal(0, expr.size())
    return z3.BoolVal(bool(expr))


class IRToSMT:
    """
    Translates IR modules into Z3 formulas for equivalence checking.

    What it validates:
    - Each instruction maps to a Z3 BitVec constraint on register state.
    - Control flow is encoded via a block-index state variable.
    - Phi nodes approximate merge semantics via ITE.

    Security impact:
    If an IR instruction is not handled (opcode missing), it silently
    returns None and is NOT encoded. The resulting formula is weaker than
    the actual IR semantics, potentially enabling false equivalence proofs.

    Failure mode:
    Unsupported opcodes produce no constraints -> may certify incorrect
    transformations. Keep _translate_instruction's opcode list current.
    """
    def __init__(self):
        self.z3_vars: dict[str, z3.BitVecRef] = {}
        self.z3_registers: dict[int, z3.BitVecRef] = {}
        self._output_var: z3.BitVecRef | None = None
        self._func_inputs: list[z3.BitVecRef] = []
        # Memory is keyed by ALLOCATION PROVENANCE, not by hash(str(pointer)).
        # The old textual z3 keys treated `p` and `p + 0` as different memory
        # locations, so an overwrite through a zero-offset alias vanished and
        # the proof certified the corrupted program.  Provenance keys make
        # distinct allocas independent (their runtime addresses cannot alias)
        # while exact identity-preserving aliases share one cell.  Any other
        # pointer derivation is outside this small model and declines.
        self._memory: dict[tuple[str, int], z3.BitVecRef] = {}
        self._memory_origins: dict[int, tuple[str, int]] = {}
        self._alloca_count = 0
        self._param_reg_ids: set[int] = set()

    def _bv(self, name: str) -> z3.BitVecRef:
        return z3.BitVec(name, BITWIDTH)

    def _ensure_param(self, name: str) -> z3.BitVecRef:
        if name not in self.z3_vars:
            self.z3_vars[name] = self._bv(name)
        return self.z3_vars[name]

    def _make_state_var(self) -> z3.BitVecRef:
        return self._bv("__state__")

    def translate(self, module) -> z3.BoolRef:
        constraints = []
        for func in module.functions:
            blocks = getattr(func, "blocks", []) or []
            if len(blocks) > 1:
                # The block-dispatch encoding admits contradictory state
                # constraints for multi-block CFGs (unsat => "equivalent"
                # regardless of the transformation). Only single-block
                # functions are provable with this encoding; DECLINE.
                raise _SmtUnsupported(
                    "multi-block CFG (%d blocks) is not modeled" % len(blocks))
            result = self._translate_function(func)
            if result is not None:
                constraints.append(result)
        # Same sort guard: a function result can be a BitVec (its output
        # value), and z3.And accepts Bool only.
        return (z3.And(*[_as_bool(c) for c in constraints])
                if constraints else z3.BoolVal(True))

    def _translate_function(self, func) -> z3.BoolRef | None:
        self.z3_registers = {}
        self._output_var = None
        self._memory = {}
        self._memory_origins = {}
        self._alloca_count = 0
        self._param_reg_ids = set()
        # LA-1008: inputs are per-function.  Without this reset, every
        # earlier function's parameters accumulated into later functions'
        # input sets in multi-function modules, contaminating the proof
        # inputs with irrelevant variables.
        self._func_inputs = []

        param_name_to_var = {}
        for idx, (pname, ptype) in enumerate(func.params):
            pname_clean = pname.lstrip("%")
            var = self._ensure_param(pname_clean)
            self._func_inputs.append(var)
            param_name_to_var[pname_clean] = var

        if func.entry_block:
            for inst in func.entry_block.instructions:
                if inst.opcode == 'store' and len(inst.operands) >= 1:
                    operand = inst.operands[0]
                    if hasattr(operand, 'id') and hasattr(operand, 'name'):
                        op_name = str(operand).lstrip("%").split()[0]
                        if op_name in param_name_to_var:
                            self.z3_registers[operand.id] = param_name_to_var[op_name]
                            self._param_reg_ids.add(operand.id)

        state_var = self._make_state_var()

        block_labels_map: dict[str, int] = {}
        for i, block in enumerate(func.blocks):
            block_labels_map[block.label] = i

        block_smts = []
        for i, block in enumerate(func.blocks):
            block_formula = self._translate_block(block, block_labels_map, state_var)
            block_smts.append((i, block_formula))

        dispatch = []
        entry_state = z3.BitVecVal(block_labels_map.get(func.entry_block.label if func.entry_block else "entry", 0), BITWIDTH)
        for i, (bidx, formula) in enumerate(block_smts):
            guard = (state_var == z3.BitVecVal(bidx, BITWIDTH))
            # A block formula is a BitVec (it encodes the block's output
            # value), but z3.If's branches must share a sort and z3.And only
            # accepts Bool.  Mixing them raised
            #   "Sort mismatch at argument #1 for function
            #    (declare-fun and (Bool Bool) Bool) supplied sort is (_ BitVec 64)"
            # which aborted the whole build under --validate fail.  Coerce a
            # BitVec branch to a Bool predicate before it reaches If/And.
            masked_formula = z3.If(guard, _as_bool(formula), z3.BoolVal(True))
            dispatch.append(masked_formula)

        dispatch.append(state_var == entry_state)
        return z3.And(*dispatch)

    def _get_param_ir_value(self, func, param_idx):
        if func.entry_block and func.entry_block.instructions:
            for inst in func.entry_block.instructions:
                if inst.opcode == 'store' and len(inst.operands) >= 1:
                    op = inst.operands[0]
                    if hasattr(op, 'result') and op.result is not None:
                        return op.result
        return None

    def _translate_block(self, block, block_labels_map: dict[str, int], state_var: z3.BitVecRef) -> z3.BoolRef:
        constraints = []
        for inst in block.instructions:
            result = self._translate_instruction(inst)
            if result is not None:
                constraints.append(result)

        if block.terminator:
            term_result = self._translate_terminator(block.terminator, block_labels_map, state_var, block.label)
            if term_result is not None:
                constraints.append(term_result)

        # Same sort guard as the dispatch site: an instruction's result is a
        # BitVec, and z3.And accepts Bool only.
        return (z3.And(*[_as_bool(c) for c in constraints])
                if constraints else z3.BoolVal(True))

    def _memory_origin(self, operand):
        """Return the allocation provenance of a pointer operand, if known."""
        rid = None
        if hasattr(operand, 'id') and isinstance(operand.id, int):
            rid = operand.id
        elif hasattr(operand, 'result') and operand.result is not None:
            rid = operand.result.id
        if rid is None:
            return None
        return self._memory_origins.get(rid)

    @staticmethod
    def _literal_int(operand):
        """Return an IR literal integer, or None for a non-literal operand."""
        try:
            return int(str(operand))
        except (TypeError, ValueError):
            return None

    def _identity_memory_origin(self, opcode, left, right):
        """Propagation bound for exact zero/one identities on pointer values.

        The IR has no faithful pointer-arithmetic model here.  The only
        derivations whose provenance is exact are identities such as ``p+0``
        (and the commutative spelling ``0+p``).  Every other derived pointer
        remains unknown and any memory access through it must decline.
        """
        left_origin = self._memory_origin(left)
        right_origin = self._memory_origin(right)
        left_lit = self._literal_int(left)
        right_lit = self._literal_int(right)
        if left_origin is not None and right_lit == 0 and opcode in (
                'add', 'sub', 'or', 'xor', 'shl', 'shr'):
            return left_origin
        if right_origin is not None and left_lit == 0 and opcode in (
                'add', 'or', 'xor'):
            return right_origin
        if left_origin is not None and right_lit == 1 and opcode in ('mul', 'div'):
            return left_origin
        return None

    def _get_ir_value(self, operand) -> z3.BitVecRef:
        op_str = str(operand)
        if hasattr(operand, 'id') and isinstance(operand.id, int):
            rid = operand.id
            if rid in self.z3_registers:
                return self.z3_registers[rid]
            try:
                val = int(op_str)
                return z3.BitVecVal(val & ((1 << BITWIDTH) - 1), BITWIDTH)
            except (ValueError, TypeError):
                fresh = self._bv(f"reg_{rid}")
                self.z3_registers[rid] = fresh
                return fresh
        if hasattr(operand, 'result') and operand.result is not None:
            rid = operand.result.id
            if rid in self.z3_registers:
                return self.z3_registers[rid]
            try:
                val = int(str(operand.result))
                return z3.BitVecVal(val & ((1 << BITWIDTH) - 1), BITWIDTH)
            except (ValueError, TypeError):
                fresh = self._bv(f"reg_{rid}")
                self.z3_registers[rid] = fresh
                return fresh
        if isinstance(operand, int):
            return z3.BitVecVal(operand & ((1 << BITWIDTH) - 1), BITWIDTH)
        try:
            val = int(op_str)
            return z3.BitVecVal(val & ((1 << BITWIDTH) - 1), BITWIDTH)
        except (ValueError, TypeError):
            pass
        return self._bv(f"op_{op_str}")

    def _translate_instruction(self, inst) -> z3.BoolRef | None:
        if inst.opcode in ('add', 'sub', 'mul', 'and', 'or', 'xor', 'shl', 'shr', 'div', 'mod'):
            if len(inst.operands) >= 2:
                lhs = self._get_ir_value(inst.operands[0])
                rhs = self._get_ir_value(inst.operands[1])
                if inst.result is not None:
                    rid = inst.result.id
                    if inst.opcode == 'add':
                        val = lhs + rhs
                    elif inst.opcode == 'sub':
                        val = lhs - rhs
                    elif inst.opcode == 'mul':
                        val = lhs * rhs
                    elif inst.opcode == 'and':
                        val = lhs & rhs
                    elif inst.opcode == 'or':
                        val = lhs | rhs
                    elif inst.opcode == 'xor':
                        val = lhs ^ rhs
                    elif inst.opcode == 'shl':
                        val = lhs << rhs
                    elif inst.opcode == 'shr':
                        val = z3.LShR(lhs, rhs)
                    elif inst.opcode == 'div':
                        val = z3.BVSDiv(lhs, rhs)
                    elif inst.opcode == 'mod':
                        val = z3.SRem(lhs, rhs)
                    else:
                        val = lhs
                    self.z3_registers[rid] = val
                    identity_origin = self._identity_memory_origin(
                        inst.opcode, inst.operands[0], inst.operands[1])
                    if identity_origin is not None:
                        self._memory_origins[rid] = identity_origin
                    return z3.BoolVal(True)
        elif inst.opcode in ('eq', 'ne', 'lt', 'le', 'gt', 'ge'):
            if len(inst.operands) >= 2:
                lhs = self._get_ir_value(inst.operands[0])
                rhs = self._get_ir_value(inst.operands[1])
                if inst.result is not None:
                    rid = inst.result.id
                    if inst.opcode == 'eq':
                        cond = (lhs == rhs)
                    elif inst.opcode == 'ne':
                        cond = (lhs != rhs)
                    elif inst.opcode == 'lt':
                        cond = lhs < rhs
                    elif inst.opcode == 'le':
                        cond = lhs <= rhs
                    elif inst.opcode == 'gt':
                        cond = lhs > rhs
                    elif inst.opcode == 'ge':
                        cond = lhs >= rhs
                    else:
                        cond = (lhs == rhs)
                    result_bv = z3.If(cond, z3.BitVecVal(1, BITWIDTH), z3.BitVecVal(0, BITWIDTH))
                    self.z3_registers[rid] = result_bv
                    return z3.BoolVal(True)
        elif inst.opcode == 'phi':
            # LA-1006 root fix: the pre-fix encoding selected phi operands
            # through fresh unconstrained `_phi_guard_*` variables unrelated
            # to predecessor-edge conditions -- the solver could choose ANY
            # incoming value independent of the CFG path, making phi-bearing
            # proofs unsound.  Phi semantics are path-dependent by
            # definition; this encoding already declines multi-block control
            # flow, and a phi in a single-block function has no honest
            # predecessor-edge semantics to encode.  DECLINE rather than
            # invent unconstrained guards.
            raise _SmtUnsupported(
                "phi nodes encode predecessor-edge control flow, which this "
                "single-block encoding does not model -- declining rather "
                "than inventing unconstrained guard variables")
        elif inst.opcode == 'zext':
            if inst.operands and inst.result is not None:
                val = self._get_ir_value(inst.operands[0])
                rid = inst.result.id
                self.z3_registers[rid] = val
                return z3.BoolVal(True)
        elif inst.opcode == 'load':
            if inst.result is not None and inst.operands:
                rid = inst.result.id
                origin = self._memory_origin(inst.operands[0])
                if origin is None:
                    raise _SmtUnsupported(
                        "load through pointer with unmodeled provenance")
                if origin not in self._memory:
                    raise _SmtUnsupported(
                        "load from allocation before any modeled store")
                self.z3_registers[rid] = self._memory[origin]
                return None
        elif inst.opcode == 'alloca':
            if inst.result is not None:
                rid = inst.result.id
                self._alloca_count += 1
                ptr = self._bv(f"alloca_{rid}")
                self.z3_registers[rid] = ptr
                self._memory_origins[rid] = ("alloca", rid)
            return None
        elif inst.opcode == 'store':
            if len(inst.operands) >= 2:
                val = self._get_ir_value(inst.operands[0])
                origin = self._memory_origin(inst.operands[1])
                if origin is None:
                    raise _SmtUnsupported(
                        "store through pointer with unmodeled provenance")
                self._memory[origin] = val
            return None
        elif inst.opcode == 'call':
            # A call can have externally visible effects and its result is not
            # congruent in this bit-vector model.  Treating it as a no-op (the
            # old encoding) made its result an unconstrained fresh value when
            # consumed, which could certify arbitrary semantic corruption.
            raise _SmtUnsupported("IR call side effects/results unmodelable")
        elif inst.opcode == 'nop':
            return None
        # DECLINE, not crash.  A raw NotImplementedError escaped the
        # translator and was reported by the caller as a validation FAILURE
        # with an empty counterexample -- so --validate fail aborted builds
        # on any payload containing an opcode this encoding does not model
        # (gep was the first one hit).  _SmtUnsupported is the documented
        # "cannot model this" signal; the caller records a decline.
        raise _SmtUnsupported(
            "unsupported IR opcode: %s"
            % (inst.opcode if hasattr(inst, 'opcode') else 'unknown'))

    def _translate_terminator(self, term, block_labels_map: dict[str, int],
                               state_var: z3.BitVecRef, current_label: str) -> z3.BoolRef | None:
        if term.opcode == 'ret':
            if term.operands:
                val = self._get_ir_value(term.operands[1]) if len(term.operands) >= 2 else None
                if val is not None:
                    self._output_var = val
            return None
        elif term.opcode == 'jmp':
            target_label = term.operands[0] if term.operands else None
            if target_label and target_label in block_labels_map:
                next_state = z3.BitVecVal(block_labels_map[target_label], BITWIDTH)
                return state_var == next_state
            return None
        elif term.opcode == 'br':
            if len(term.operands) >= 3:
                cond = self._get_ir_value(term.operands[0])
                true_label = term.operands[1]
                false_label = term.operands[2]
                cond_bool = (cond != 0)
                true_state = z3.BitVecVal(block_labels_map.get(true_label, 0), BITWIDTH)
                false_state = z3.BitVecVal(block_labels_map.get(false_label, 0), BITWIDTH)
                return state_var == z3.If(cond_bool, true_state, false_state)
        return None

    def get_output_var(self) -> z3.BitVecRef | None:
        return self._output_var

    def get_input_vars(self) -> list[z3.BitVecRef]:
        return self._func_inputs


def ir_to_smt_formula(module) -> tuple[z3.BoolRef, IRToSMT]:
    translator = IRToSMT()
    formula = translator.translate(module)
    return formula, translator
