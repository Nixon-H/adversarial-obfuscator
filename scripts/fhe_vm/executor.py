"""
executor.py

Purpose:
Orchestrates the full FHE execution pipeline: key generation, input
encryption, circuit evaluation, and result decryption. Also provides
equivalence verification between the original IR function and the
FHE circuit.

Architectural Role:
Execution layer for the FHE VM. FHEExecutor wraps the BGV scheme,
circuit evaluator, and timing instrumentation into a unified API.
verify_equivalence() is a standalone function for testing correctness.

Execution Context:
FHEExecutor is instantiated when --fhe-vm is active. The
run_full_pipeline() method executes keygen -> encrypt -> execute ->
decrypt. Timing data is collected per stage for performance analysis.

Dependencies:
- scheme (BGVScheme, BGVParameters, BGVKeyPair)
- circuit (FHECircuit, CircuitEvaluator)
- ir_adapter (SSAToFHECircuit, is_fhe_compatible)
- irgen.compile (IrValue) for plaintext evaluation
- Standard library (time, typing)

Security Relevance:
The FHE execution pipeline provides computation on encrypted data.
The equivalence verification (verify_equivalence()) is critical: it
ensures the FHE circuit computes the same function as the original
IR. Without this check, a buggy circuit could silently produce wrong
results.

Maintenance Notes:
- _evaluate_ir_plain() is a simplified IR interpreter that handles
  only alloca/store/load/add/sub/mul/ret. Complex functions with
  control flow or calls will produce incorrect plaintext results.
- The run_full_pipeline() method catches all exceptions and returns
  a failure dict rather than propagating errors.
"""

from __future__ import annotations
import time
from typing import Optional, Any

from irgen.compile import IrValue
from .scheme import BGVScheme, BGVParameters, BGVKeyPair
from .circuit import FHECircuit, CircuitEvaluator
from .ir_adapter import SSAToFHECircuit, is_fhe_compatible  # noqa: F401 (this line binds a name used by an embedded template)


class FHEExecutor:
    def __init__(self, params: Optional[BGVParameters] = None):
        self.scheme = BGVScheme(params)
        self.keypair: Optional[BGVKeyPair] = None
        self.evaluator: Optional[CircuitEvaluator] = None
        self._timings: dict[str, float] = {}

    def generate_keys(self) -> BGVKeyPair:
        t0 = time.perf_counter()
        self.keypair = self.scheme.keygen()
        self.evaluator = CircuitEvaluator(self.scheme)
        elapsed = time.perf_counter() - t0
        self._timings['keygen'] = elapsed
        return self.keypair

    def encrypt_inputs(self, values: list[int]) -> list:
        t0 = time.perf_counter()
        result = self.scheme.encrypt_array(values)
        elapsed = time.perf_counter() - t0
        self._timings['encrypt'] = elapsed
        return result

    def execute(self, circuit: FHECircuit,
                encrypted_inputs: list) -> Any:
        if self.evaluator is None:
            raise RuntimeError("No evaluator; call generate_keys() first")
        t0 = time.perf_counter()
        result = self.evaluator.evaluate_encrypted(circuit, encrypted_inputs)
        elapsed = time.perf_counter() - t0
        self._timings['evaluate'] = elapsed
        return result

    def decrypt_result(self, ct_result) -> int:
        t0 = time.perf_counter()
        val = self.scheme.decrypt(ct_result)
        elapsed = time.perf_counter() - t0
        self._timings['decrypt'] = elapsed
        return val

    def get_timings(self) -> dict[str, float]:
        return dict(self._timings)

    def run_full_pipeline(self, circuit: FHECircuit,
                          inputs: list[int]) -> dict:
        """Run full FHE pipeline: keygen → encrypt → execute → decrypt.

        Returns dict with {'result': int, 'timings': dict, 'success': bool}.
        On failure, returns {'result': None, 'timings': {}, 'success': False,
        'error': str}.
        """
        # LA-539: a failure part-way through used to discard every
        # accumulated timing and all stage context, so callers could not
        # distinguish a keygen failure from a decrypt failure or measure
        # how far the pipeline got.  The stage is tracked and partial
        # timings are always returned.
        stage = "keygen"
        try:
            self.generate_keys()
            stage = "encrypt"
            encrypted = self.encrypt_inputs(inputs)
            stage = "execute"
            ct_result = self.execute(circuit, encrypted)
            stage = "decrypt"
            plain_result = self.decrypt_result(ct_result)
            return {
                'result': plain_result,
                'timings': self.get_timings(),
                'success': True,
                'error': None,
                'failed_stage': None,
            }
        except Exception as e:
            return {
                'result': None,
                'timings': self.get_timings(),
                'success': False,
                'error': str(e),
                'failed_stage': stage,
            }


def verify_equivalence(original_ir, fhe_circuit: FHECircuit,
                       test_inputs: Optional[list[list[int]]] = None) -> dict:
    """Verify that the FHE circuit matches the original IR.

    Tests on random inputs and checks that plain evaluation of the
    circuit matches the expected output.
    """
    from .scheme import BGVParameters
    params = BGVParameters()
    scheme = BGVScheme(params)
    scheme.keygen()
    evaluator = CircuitEvaluator(scheme)

    num_inputs = len(fhe_circuit.input_gates)
    input_space_size = params.t ** num_inputs
    exhaustive_limit = 10000

    if test_inputs is None:
        if input_space_size <= exhaustive_limit:
            import itertools
            test_inputs = [
                list(values)
                for values in itertools.product(range(params.t), repeat=num_inputs)
            ]
        else:
            # Large input spaces cannot be exhaustively tested by enumeration.
            # These samples are still useful diagnostics, but they must not be
            # reported as a proof of equivalence.
            import random
            test_inputs = [
                [random.randint(0, params.t - 1) for _ in range(num_inputs)]
                for _ in range(100)
            ]

    failures = 0
    total = 0
    details = []
    fhe_path_failures = 0
    fhe_path_tested = 0

    malformed = 0
    for inp in test_inputs:
        # LA-538: short inputs used to be silently zero-padded, hiding
        # arity errors in the caller's test set, and out-of-range values
        # (>= plaintext modulus) were never validated.  Malformed inputs
        # are verification errors counted as failures -- never silent
        # participants in an equivalence verdict.
        if len(inp) != num_inputs or any(
                not isinstance(v, int) or v < 0 or v >= params.t for v in inp):
            malformed += 1
            total += 1
            failures += 1
            details.append({
                'inputs': list(inp),
                'expected': None,
                'circuit_result': None,
                'equivalent': False,
                'input_error': 'malformed: wrong arity or out of plaintext-modulus range',
            })
            continue
        padded = list(inp)
        try:
            expected = _evaluate_ir_plain(original_ir, padded, modulo=params.t)
        except Exception as oracle_exc:
            # LA-537: an oracle that cannot interpret the reference
            # function (calls, phi nodes, unimplemented semantics) makes
            # the function UNVERIFIABLE -- the verdict must say so rather
            # than crash or fabricate either direction.
            total += 1
            failures += 1
            details.append({
                'inputs': list(inp),
                'expected': None,
                'circuit_result': None,
                'equivalent': False,
                'oracle_error': str(oracle_exc)[:200],
            })
            continue

        # LA-536: the pre-fix compared plaintext circuit evaluation
        # against the plaintext IR interpreter and never ran the FHE
        # path at all -- the generated keys were discarded unused, so a
        # positive verdict said nothing about encrypted execution.
        # The verification now runs the REAL pipeline for every test
        # input: encrypt -> evaluate_encrypted -> decrypt -> compare.
        # A broken encrypted path (wrong noise handling, gate evaluation,
        # decryption) is exactly what this verification exists to catch.
        try:
            encrypted_inputs = scheme.encrypt_array(padded)
            ct_result = evaluator.evaluate_encrypted(fhe_circuit, encrypted_inputs)
            circuit_result = scheme.decrypt(ct_result)
            fhe_path_tested += 1
        except Exception as exc:
            circuit_result = None
            fhe_path_failures += 1
            details.append({
                'inputs': padded,
                'expected': expected,
                'circuit_result': None,
                'equivalent': False,
                'fhe_error': str(exc)[:200],
            })
            total += 1
            failures += 1
            continue

        equivalent = (circuit_result == expected)
        total += 1
        if not equivalent:
            failures += 1
        details.append({
            'inputs': padded,
            'expected': expected,
            'circuit_result': circuit_result,
            'equivalent': equivalent,
        })

    # LA-538: coverage_complete used to count unique (padded!) caller
    # inputs against the input-space size -- sampled or malformed sets
    # could be mislabeled complete.  Coverage is complete only when the
    # tested valid inputs ARE the full Cartesian domain.
    import itertools as _it
    if input_space_size <= exhaustive_limit:
        full_domain = {
            tuple(values)
            for values in _it.product(range(params.t), repeat=num_inputs)
        }
        tested_valid = {
            tuple(inp) for inp in test_inputs
            if len(inp) == num_inputs and all(
                isinstance(v, int) and 0 <= v < params.t for v in inp)
        }
        coverage_complete = tested_valid >= full_domain
    else:
        coverage_complete = False

    return {
        'total': total,
        'failures': failures,
        'passed': total - failures,
        # Sample agreement is not universal equivalence.  The positive proof
        # verdict is reserved for complete coverage of the finite plaintext
        # input domain; sample-only outcomes remain diagnostic evidence.
        'equivalent': failures == 0 and coverage_complete,
        'sample_equivalent': failures == 0,
        'coverage_complete': coverage_complete,
        'oracle_unverifiable': any('oracle_error' in d for d in details),
        'input_space_size': input_space_size,
        # LA-536: verdict provenance -- the positive proof now means the
        # ENCRYPTED pipeline was executed and matched, not plaintext-only
        # agreement.  Consumers can see exactly how much of the FHE path
        # was exercised.
        'fhe_path_tested': fhe_path_tested,
        'fhe_path_failures': fhe_path_failures,
        'details': details,
    }


def _evaluate_ir_plain(function, inputs: list[int], modulo: Optional[int] = None) -> int:
    """Evaluate an IrFunction on plain integer inputs.

    LA-537: the pre-fix interpreted only blocks[0], ignored control flow
    and calls, zero-substituted missing parameters and unresolved values,
    and fell back to abs(last_val) when no return was interpreted -- an
    oracle that could certify wrong functions or reject correct ones.
    This oracle now:
      * rejects arity mismatch loudly (never zero-padding parameters),
      * executes multi-block control flow by following terminators
        (br/cbr) with a step budget,
      * raises OracleUnsupported for calls, phi nodes, or opcodes whose
        semantics it does not implement -- equivalence verdicts for such
        functions cannot be issued rather than being fabricated,
      * raises OracleUnresolvable for values that resolve to nothing --
        zero is never invented,
      * requires a real interpreted return; there is no last-val fallback.
    """
    from irgen.compile import IrValue  # noqa: F401 (embedded template binding)

    class OracleUnsupported(Exception):
        pass

    class OracleUnresolvable(Exception):
        pass

    if len(inputs) < len(function.params):
        raise ValueError(
            "_evaluate_ir_plain: arity mismatch -- function expects "
            f"{len(function.params)} inputs, got {len(inputs)}")

    param_map: dict[str, int] = {}
    for i, (pname, _) in enumerate(function.params):
        param_map[pname] = inputs[i]

    def resolve(val, values) -> int:
        resolved = _resolve_ir_value_strict(val, values, param_map)
        if resolved is None:
            raise OracleUnresolvable(f"unresolvable value: {val!r}")
        return resolved

    mod = lambda x: (x % modulo) if modulo else x  # noqa: E731
    values: dict[int, int] = {}
    blocks = {i: b for i, b in enumerate(function.blocks)}
    if not blocks:
        raise OracleUnsupported("function has no blocks")
    # locate entry block: first in order
    block_order = list(function.blocks)
    current = block_order[0]
    steps = 0
    step_budget = 10000
    ret_value = None

    while current is not None:
        steps += 1
        if steps > step_budget:
            raise OracleUnsupported("step budget exhausted (possible infinite loop)")
        advance = None
        for inst in current.instructions:
            op = inst.opcode
            if op == 'alloca':
                if inst.result:
                    values[inst.result.id] = 0
            elif op == 'store':
                val = resolve(inst.operands[0], values)
                if inst.operands[1] and hasattr(inst.operands[1], 'id'):
                    values[inst.operands[1].id] = val
            elif op == 'load':
                ptr = inst.operands[0]
                if inst.result and hasattr(ptr, 'id'):
                    if ptr.id not in values:
                        raise OracleUnresolvable(f"load from never-stored slot {ptr.id}")
                    values[inst.result.id] = values[ptr.id]
            elif op in ('add', 'sub', 'mul'):
                l = resolve(inst.operands[0], values)
                r = resolve(inst.operands[1], values)
                if inst.result:
                    if op == 'add':
                        values[inst.result.id] = mod(l + r)
                    elif op == 'sub':
                        values[inst.result.id] = mod(l - r)
                    else:
                        values[inst.result.id] = mod(l * r)
            elif op in ('icmp', 'cmp'):
                # comparisons resolve to 0/1 for branch decisions
                l = resolve(inst.operands[0], values)
                r = resolve(inst.operands[1], values)
                pred = None
                for o in inst.operands[2:]:
                    if isinstance(o, str):
                        pred = o
                    elif hasattr(o, 'value') and isinstance(getattr(o, 'value'), str):
                        pred = o.value
                if pred is None and hasattr(inst, 'predicate'):
                    pred = inst.predicate
                if inst.result:
                    if pred in (None, 'eq', 'eql', '=='):
                        values[inst.result.id] = int(l == r)
                    elif pred in ('ne', 'neq', '!='):
                        values[inst.result.id] = int(l != r)
                    elif pred in ('lt', 'slt', '<'):
                        values[inst.result.id] = int(l < r)
                    elif pred in ('le', 'sle', '<='):
                        values[inst.result.id] = int(l <= r)
                    elif pred in ('gt', 'sgt', '>'):
                        values[inst.result.id] = int(l > r)
                    elif pred in ('ge', 'sge', '>='):
                        values[inst.result.id] = int(l >= r)
                    else:
                        raise OracleUnsupported(f"comparison predicate {pred!r}")
            elif op == 'ret':
                if inst.operands and len(inst.operands) >= 2:
                    ret_value = resolve(inst.operands[1], values)
                    return ret_value
                raise OracleUnsupported("ret without value operand")
            elif op in ('br', 'cbr', 'jmp', 'call', 'phi'):
                # control flow handled at the terminator level; a mid-block
                # instance of these is non-canonical
                if op in ('call', 'phi'):
                    raise OracleUnsupported(f"opcode {op!r} not interpretable")
            else:
                raise OracleUnsupported(f"opcode {op!r} not interpretable")
        # follow terminator
        term = getattr(current, 'terminator', None)
        if term is None:
            raise OracleUnsupported("block without terminator and no ret")
        top = term.opcode
        if top == 'ret':
            if len(term.operands) >= 2:
                return resolve(term.operands[1], values)
            raise OracleUnsupported("ret terminator without value")
        if top in ('br', 'jmp'):
            target = term.operands[0] if term.operands else None
            advance = _resolve_block_target(target, function)
        elif top == 'cbr':
            if len(term.operands) < 3:
                raise OracleUnsupported("cbr missing operands")
            cond = resolve(term.operands[0], values)
            target = term.operands[1] if cond else term.operands[2]
            advance = _resolve_block_target(target, function)
        else:
            raise OracleUnsupported(f"terminator {top!r} not interpretable")
        if advance is None:
            raise OracleUnresolvable("branch target did not resolve to a block")
        current = advance

    raise OracleUnsupported("no interpreted return -- evaluation fell off all blocks")


def _resolve_block_target(target, function):
    """Resolve a branch operand to a block object by index, label, or identity."""
    if target is None:
        return None
    blocks = list(function.blocks)
    if isinstance(target, int) and 0 <= target < len(blocks):
        return blocks[target]
    for b in blocks:
        if target is b:
            return b
        if hasattr(target, 'id') and hasattr(b, 'id') and target.id == b.id:
            return b
        tname = getattr(target, 'name', None) or (target if isinstance(target, str) else None)
        bname = getattr(b, 'name', None)
        if tname is not None and bname is not None and tname == bname:
            return b
        if isinstance(tname, str) and bname is not None and tname.lstrip('%') == str(bname).lstrip('%'):
            return b
    return None


def _resolve_ir_value_strict(val, values: dict[int, int], param_map: dict[str, int]):
    """Strict resolution: returns None when nothing resolution exists --
    the caller decides, zero is never invented."""
    if isinstance(val, IrValue):
        if val.id in values:
            return values[val.id]
        name = val.name or ''
        if name in param_map:
            return param_map[name]
        stripped = name.lstrip('%')
        if stripped != name and stripped in param_map:
            return param_map[stripped]
        try:
            return int(name)
        except (ValueError, TypeError):
            return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _resolve_ir_value(val, values: dict[int, int],
                      param_map: dict[str, int]) -> int:
    if isinstance(val, IrValue):
        if val.id in values:
            return values[val.id]
        name = val.name or ''
        if name in param_map:
            return param_map[name]
        stripped = name.lstrip('%')
        if stripped != name and stripped in param_map:
            return param_map[stripped]
        try:
            return int(name)
        except (ValueError, TypeError):
            return 0
    try:
        return int(val)
    except (ValueError, TypeError):
        return 0
