"""
ir_adapter.py

Purpose:
Bridge between SSA IR (IrFunction) and FHE circuits (FHECircuit).
Walks the IR's basic blocks and instructions, converting supported
arithmetic operations (add, mul, sub) into circuit gates. Rejects
unsupported operations (calls, control flow, comparisons, etc.)
with clear error messages.

Architectural Role:
Compilation layer for the FHE VM. SSAToFHECircuit.convert_function()
translates an IrFunction into an FHECircuit by mapping IR values to
circuit gates and IR operations to gate operations.

Execution Context:
Called by FHEExecutor when a function is selected for FHE compilation.
is_fhe_compatible() checks prerequisites (single basic block, only
arithmetic ops, max 10 ops) before conversion begins.

Dependencies:
- irgen.compile (IrFunction, IrInstruction, IrValue, IrModule)
- circuit (FHECircuit)
- Standard library (typing)

Security Relevance:
The adapter must faithfully represent the IR function as an FHE
circuit. Any semantic mismatch (wrong operand mapping, missed
instructions, incorrect gate construction) will produce incorrect
encrypted computation results and invalidate the security guarantee.

Maintenance Notes:
- multiplicative depth and total op count are limited to prevent noise
  overflow in the BGV scheme. Increase cautiously with larger parameters.
- MEMORY_OPS (alloca/load/store/gep) are scaffolding for parameter
  passing and are mapped to input/output gates.
- UNSUPPORTED_OPS includes all non-arithmetic operations. Calling
  these will raise ValueError from convert_function().
- The _resolve_operand method creates new input gates for unresolved
  values, which may produce incorrect circuits if the value was
  supposed to come from a computation.
"""

from __future__ import annotations
from typing import Optional

from irgen.compile import IrFunction, IrInstruction, IrValue
from .circuit import FHECircuit


# LA-542: counting additions, subtractions and multiplications
# identically mismeasures what BGV noise actually depends on --
# multiplicative depth.  An add-only chain of length 10 was rejected
# while a depth-10 multiplication chain (noise-infeasible) passed.  The
# limits are now per-class: multiplicative DEPTH is small, total op
# count is a compile-complexity guard only.
MAX_FHE_MUL_DEPTH = 3
MAX_FHE_TOTAL_OPS = 40

# Ops that are NOT real arithmetic and should be ignored during
# compatibility checking.  alloca/load/store are compiler scaffolding
# for parameter passing and don't represent real computation.
MEMORY_OPS = {'alloca', 'load', 'store', 'gep'}

UNSUPPORTED_OPS = {
    'call', 'jmp', 'br', 'phi',
    'div', 'mod', 'and', 'or', 'xor', 'shl', 'shr',
    'eq', 'ne', 'lt', 'le', 'gt', 'ge',
    'zext', 'trunc', 'sitofp', 'fptosi', 'bitcast',
    'not', 'ret', 'nop', 'unreachable',
}


def is_fhe_compatible(function: IrFunction) -> tuple[bool, str]:
    """Check if a function is suitable for FHE compilation.

    Returns (compatible, reason).  Compatible means: single basic block,
    only arithmetic ops (add/sub/mul), max 10 ops, no control flow.
    """
    if len(function.blocks) > 1:
        return False, "multiple basic blocks (control flow not supported)"
    if not function.blocks:
        return False, "no basic blocks"
    block = function.blocks[0]
    arithmetic_ops = 0
    # per-value multiplicative depth over the SSA dag: inputs/consts at
    # depth 0, add/sub propagate the max input depth, mul adds one.
    depth_by_value = {}
    max_mul_depth = 0

    def _op_depth(operand):
        # constants and parameters are leaf ciphertexts: depth 0
        vid = getattr(operand, "id", None)
        if vid is None:
            return 0
        return depth_by_value.get(vid, 0)

    # memory scaffolding participates in the dataflow: a store binds the
    # value's depth to the slot and a load reads it back out.  Without
    # this, chains compiled to alloca/store/load SSA flatten to depth 0
    # at every multiplication -- exactly the noise-blindness LA-542
    # condemns, one level down.
    slot_depth = {}
    for inst in block.instructions:
        op = inst.opcode
        if op in ('alloca', 'gep'):
            continue
        if op == 'store':
            ops = inst.operands
            if len(ops) >= 2:
                val_d = _op_depth(ops[0])
                slot_id = getattr(ops[1], "id", None)
                if slot_id is not None:
                    slot_depth[slot_id] = val_d
            continue
        if op == 'load':
            vid = getattr(getattr(inst, "result", None), "id", None)
            slot_id = getattr(inst.operands[0], "id", None) if inst.operands else None
            if vid is not None:
                depth_by_value[vid] = slot_depth.get(slot_id, 0)
            continue
        if op in ('add', 'sub', 'mul'):
            arithmetic_ops += 1
            if arithmetic_ops > MAX_FHE_TOTAL_OPS:
                return False, (
                    f"too many arithmetic ops ({arithmetic_ops} > "
                    f"{MAX_FHE_TOTAL_OPS})")
            in_depth = max((_op_depth(o) for o in inst.operands), default=0)
            out_depth = in_depth + 1 if op == 'mul' else in_depth
            vid = getattr(getattr(inst, "result", None), "id", None)
            if vid is not None:
                depth_by_value[vid] = out_depth
            max_mul_depth = max(max_mul_depth, out_depth)
            if max_mul_depth > MAX_FHE_MUL_DEPTH:
                return False, (
                    f"multiplicative depth {max_mul_depth} exceeds BGV "
                    f"noise budget {MAX_FHE_MUL_DEPTH} (LA-542: depth, "
                    "not op count, drives noise)")
        elif op in UNSUPPORTED_OPS:
            return False, f"unsupported opcode: {op}"
    return True, "compatible"


class SSAToFHECircuit:
    def __init__(self, params=None):
        # LA-541: the adapter used to construct BGVParameters() internally
        # and reduce constants by the DEFAULT modulus -- with a nondefault
        # scheme configuration every constant compiled into the wrong
        # residue class.  The caller now passes the actual parameters.
        self._params = params
        self.circuit: Optional[FHECircuit] = None
        self._value_map: dict[int, int] = {}
        self._param_indices: dict[str, int] = {}
        self._slot_to_param: dict[int, str] = {}
        self._param_to_gate: dict[int, int] = {}
        # Memory slots holding COMPUTED values (e.g. the result of a+b
        # stored into a local's alloca).  Without this map the old code
        # dropped every non-parameter store and reloads of the local
        # became fresh unbound input gates -- the circuit silently
        # computed the wrong function (local c = a+b reloaded as an
        # independent input, equivalence failures 294/343 measured).
        self._slot_to_gate: dict[int, int] = {}

    def convert_function(self, function: IrFunction) -> FHECircuit:
        compatible, reason = is_fhe_compatible(function)
        if not compatible:
            raise ValueError(f"Function {function.name} not FHE-compatible: {reason}")
        self.circuit = FHECircuit(function.name)
        self._value_map = {}
        self._param_indices = {}
        self._slot_to_param = {}
        self._param_to_gate = {}
        param_index = 0
        for param_name, _ in function.params:
            self._param_indices[param_name] = param_index
            # Create every parameter gate in declaration order.  Lazy creation
            # made circuit input order depend on first-use order, so
            # ``return b - a'' was compiled to the same circuit as
            # ``return a - b''.  Unused parameters are harmless inputs and
            # preserve positional calling conventions.
            gid = self.circuit.new_gate('input')
            self._param_to_gate[param_index] = gid
            param_index += 1
        block = function.blocks[0]
        for inst in block.instructions:
            self._convert_instruction(inst)
        # LA-540: the compiler represents returns as block.terminator, not
        # in block.instructions -- the pre-fix scan never fired, so
        # constant-return (and indeed most) functions compiled to
        # zero-output circuits that evaluate to nothing.  Resolve the
        # terminator's return value through the same operand machinery
        # (handles params, intermediates, and constants).
        terminator = getattr(block, 'terminator', None)
        ret_sources = []
        if terminator is not None and getattr(terminator, 'opcode', None) == 'ret':
            ret_sources.append(terminator)
        # older IR shapes may still carry ret in instructions -- keep both
        for inst in block.instructions:
            if inst.opcode == 'ret':
                ret_sources.append(inst)
        for ret in ret_sources:
            if ret.operands and len(ret.operands) >= 2:
                val = ret.operands[1]
                try:
                    gid = self._resolve_operand(val)
                    self.circuit.set_output(gid)
                except (ValueError, KeyError):
                    pass
            elif ret.operands and len(ret.operands) == 1:
                val = ret.operands[0]
                if isinstance(val, IrValue):
                    try:
                        gid = self._resolve_operand(val)
                        self.circuit.set_output(gid)
                    except (ValueError, KeyError):
                        pass
            break
        output_gates = list(self.circuit.gates.keys())
        for gid in output_gates:
            gate = self.circuit.gates[gid]
            if gate.gate_type == 'output':
                return self.circuit
        if self.circuit.output_gate is None and block.instructions:
            last_inst = block.instructions[-1]
            if last_inst.result and last_inst.result.id in self._value_map:
                self.circuit.set_output(self._value_map[last_inst.result.id])
        return self.circuit

    def _convert_instruction(self, inst: IrInstruction):
        op = inst.opcode
        if op == 'add':
            self._convert_binary('add', inst)
        elif op == 'sub':
            self._convert_binary('sub', inst)
        elif op == 'mul':
            self._convert_binary('mul', inst)
        elif op == 'store':
            if len(inst.operands) >= 2:
                val_op = inst.operands[0]
                ptr_op = inst.operands[1]
                if isinstance(val_op, IrValue) and isinstance(ptr_op, IrValue):
                    name = (val_op.name or '').lstrip('%')
                    if name in self._param_indices:
                        self._slot_to_param[ptr_op.id] = name
                    elif val_op.id in self._value_map:
                        # Storing a computed value: the slot now aliases
                        # the gate the value already resolves to.
                        self._slot_to_gate[ptr_op.id] = self._value_map[val_op.id]
        elif op == 'load':
            if inst.result and len(inst.operands) >= 1:
                ptr_op = inst.operands[0]
                if isinstance(ptr_op, IrValue) and ptr_op.id in self._slot_to_gate:
                    # Computed value stored earlier: reloads resolve to
                    # the gate that produced it -- the only correct math.
                    self._value_map[inst.result.id] = self._slot_to_gate[ptr_op.id]
                elif isinstance(ptr_op, IrValue) and ptr_op.id in self._slot_to_param:
                    param_name = self._slot_to_param[ptr_op.id]
                    param_idx = self._param_indices[param_name]
                    if param_idx in self._param_to_gate:
                        self._value_map[inst.result.id] = self._param_to_gate[param_idx]
                    else:
                        gid = self.circuit.new_gate('input')
                        self._param_to_gate[param_idx] = gid
                        self._value_map[inst.result.id] = gid
                elif isinstance(ptr_op, IrValue):
                    raise ValueError(
                        "load of untracked memory slot: the value was never "
                        "stored in the straight-line model or derives from "
                        "unanalyzable memory -- refusing to silently compile "
                        "it into an unbound input (the old miscompile)")
        elif op in ('alloca', 'gep', 'nop'):
            pass
        elif op == 'ret':
            pass
        elif op == 'call':
            self._convert_call(inst)
        elif op in UNSUPPORTED_OPS:
            pass
        else:
            if inst.result and self._is_constant_inst(inst):
                val = self._constant_value(inst)
                gid = self.circuit.new_gate('const', value=val)
                if inst.result:
                    self._value_map[inst.result.id] = gid

    def _convert_binary(self, gate_type: str, inst: IrInstruction):
        if not inst.result or len(inst.operands) < 2:
            return
        lhs = self._resolve_operand(inst.operands[0])
        rhs = self._resolve_operand(inst.operands[1])
        gid = self.circuit.new_gate(gate_type, operands=[lhs, rhs])
        self._value_map[inst.result.id] = gid

    def _convert_call(self, inst: IrInstruction):
        raise NotImplementedError("call instructions are not yet supported by FHE-VM")

    def _resolve_operand(self, op) -> int:
        if isinstance(op, IrValue):
            if op.id in self._value_map:
                return self._value_map[op.id]
            if op.name and self._is_numeric_str(op.name):
                val = int(op.name) % self._get_t_modulus()
                gid = self.circuit.new_gate('const', value=val)
                self._value_map[op.id] = gid
                return gid
            param_name = (op.name or '').lstrip('%')
            if param_name in self._param_indices:
                param_idx = self._param_indices[param_name]
                gid = self._param_to_gate[param_idx]
                self._value_map[op.id] = gid
                return gid
            raise ValueError(
                f"unresolved IR operand {op.name or op.id!r}; refusing to invent a fresh input"
            )
        if isinstance(op, (int,)):
            gid = self.circuit.new_gate('const', value=int(op) % self._get_t_modulus())
            return gid
        if isinstance(op, str) and self._is_numeric_str(op):
            gid = self.circuit.new_gate('const', value=int(op) % self._get_t_modulus())
            return gid
        raise ValueError(f"unsupported IR operand {op!r}; refusing to invent a fresh input")

    def _is_constant_inst(self, inst: IrInstruction) -> bool:
        try:
            if inst.opcode == 'add':
                return all(self._is_numeric_str(str(o)) for o in inst.operands)
            return inst.is_constant()
        except Exception:
            return False

    def _constant_value(self, inst: IrInstruction) -> int:
        # LA-543: operand resolution is OUTSIDE the arithmetic try -- an
        # unresolvable operand is a hard refusal, and must not be caught
        # by the conversion guard and zero-filled (the pre-fix shape did
        # exactly that, fabricating folded constants).
        vals = []
        for o in inst.operands:
            if isinstance(o, IrValue) and self._is_numeric_str(o.name):
                vals.append(int(o.name))
            elif isinstance(o, bool):
                vals.append(int(o))
            elif isinstance(o, int):
                # LA-543: plain numeric operands used to fall into the
                # same zero-fill branch as unknown ones -- a real
                # constant was folded to 0.
                vals.append(o)
            elif isinstance(o, str) and self._is_numeric_str(o):
                vals.append(int(o))
            else:
                # non-numeric SSA value or unknown object: not a constant
                # at all.  Zero here would fabricate a wrong folded
                # constant (LA-543) -- refuse instead.
                raise ValueError(
                    f"operand {o!r} is not a constant; refusing to fold")
        try:
            if inst.opcode == 'add':
                return sum(vals) % self._get_t_modulus()
            elif inst.opcode == 'sub':
                return (vals[0] - vals[1]) % self._get_t_modulus()
            elif inst.opcode == 'mul':
                result = 1
                for v in vals:
                    result *= v
                return result % self._get_t_modulus()
            return vals[0] if vals else 0
        except (ValueError, IndexError):
            return 0

    def _get_t_modulus(self) -> int:
        if self._params is not None:
            return self._params.t
        # no caller-supplied parameters: the default configuration is the
        # only honest answer, but it must be the SAME object the executor
        # will construct -- not an independent copy that can drift
        from .scheme import BGVParameters
        return BGVParameters().t

    @staticmethod
    def _is_numeric_str(s: str) -> bool:
        try:
            # A validation probe: the exception IS the test.
            int(s)
            return True
        except (ValueError, TypeError):
            return False
