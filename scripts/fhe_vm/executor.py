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

    for inp in test_inputs:
        padded = inp[:num_inputs]
        while len(padded) < num_inputs:
            padded.append(0)
        expected = _evaluate_ir_plain(original_ir, padded, modulo=params.t)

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

    covered_inputs = {
        tuple((inp[:num_inputs] + [0] * max(0, num_inputs - len(inp))))
        for inp in test_inputs
    }
    coverage_complete = len(covered_inputs) >= input_space_size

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
    """Evaluate an IrFunction on plain integer inputs."""
    from irgen.compile import IrValue  # noqa: F401 (this line binds a name used by an embedded template)
    values: dict[int, int] = {}
    param_map: dict[str, int] = {}
    for i, (pname, _) in enumerate(function.params):
        param_map[pname] = inputs[i] if i < len(inputs) else 0
    block = function.blocks[0]
    last_val = 0
    for inst in block.instructions:
        op = inst.opcode
        if op == 'alloca':
            if inst.result:
                values[inst.result.id] = 0
        elif op == 'store':
            val = _resolve_ir_value(inst.operands[0], values, param_map)
            if inst.operands[1] and hasattr(inst.operands[1], 'id'):
                values[inst.operands[1].id] = val
        elif op == 'load':
            ptr = inst.operands[0]
            if inst.result and hasattr(ptr, 'id'):
                values[inst.result.id] = values.get(ptr.id, 0)
                last_val = values[inst.result.id]
        elif op == 'add':
            l = _resolve_ir_value(inst.operands[0], values, param_map)
            r = _resolve_ir_value(inst.operands[1], values, param_map)
            if inst.result:
                res = l + r
                values[inst.result.id] = res % modulo if modulo else res
                last_val = values[inst.result.id]
        elif op == 'sub':
            l = _resolve_ir_value(inst.operands[0], values, param_map)
            r = _resolve_ir_value(inst.operands[1], values, param_map)
            if inst.result:
                res = l - r
                values[inst.result.id] = res % modulo if modulo else res
                last_val = values[inst.result.id]
        elif op == 'mul':
            l = _resolve_ir_value(inst.operands[0], values, param_map)
            r = _resolve_ir_value(inst.operands[1], values, param_map)
            if inst.result:
                res = l * r
                values[inst.result.id] = res % modulo if modulo else res
                last_val = values[inst.result.id]
        elif op == 'ret':
            if inst.operands and len(inst.operands) >= 2:
                return _resolve_ir_value(inst.operands[1], values, param_map)
    if block.terminator and block.terminator.opcode == 'ret':
        term_op = block.terminator
        if len(term_op.operands) >= 2:
            return _resolve_ir_value(term_op.operands[1], values, param_map)
    return abs(last_val) % modulo if modulo else abs(last_val)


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
