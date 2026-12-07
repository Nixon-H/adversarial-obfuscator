from __future__ import annotations

# numpy is imported through the shim: a direct import faults NATIVELY on
# Windows/CPython 3.14 and cannot be caught.
from obfuscator.core.np_safe import np

from .np_obfuscation import MatrixBranchingProgram

# Lazy on purpose: instantiating the generator at module scope runs numpy code
# at import time, which breaks the np_safe contract -- importing this module
# must stay safe where numpy is absent, and only actual use may fail.
_rng = None


def _get_rng(seed=None):
    global _rng
    if seed is not None:
        return np.random.default_rng(seed)
    if _rng is None:
        _rng = np.random.default_rng()
    return _rng


def verify_equivalence(
    ir_function,
    obfuscated_bp: MatrixBranchingProgram,
    num_samples: int = 100,
    seed: int = None,
) -> dict:
    """Test input/output equivalence across random inputs.

    Returns dict with:
        'equivalent'  — True if all samples match
        'score'       — fraction of matching outputs (0..1)
        'samples'     — number of samples tested
        'mismatches'  — list of (input_str, expected, got) for failures
    """
    if num_samples <= 0:
        raise ValueError("num_samples must be positive; zero samples cannot establish equivalence")
    param_count = len(getattr(ir_function, 'params', []))
    mismatches = []

    uninterpretable = 0
    first_error = None

    # LA-631: the pre-fix sampled only narrow uniform integers in
    # [-100, 99] -- edge magnitudes (0, +/-1, large values near the
    # encoding width) were never exercised.  Sampling now mixes wide-range
    # uniform values with boundary cases; the first samples are always
    # deterministic edge values so coverage does not depend on luck.
    edge_values = [0, 1, -1, 100, -100, 32767, -32768]
    # generator created ONCE -- reseeding per-sample would produce the
    # identical "random" value every iteration
    gen = _get_rng(seed)
    for sample_i in range(num_samples):
        inputs = []
        for p in range(param_count):
            if sample_i < len(edge_values):
                inputs.append(edge_values[sample_i % len(edge_values)])
            else:
                inputs.append(int(gen.integers(-32768, 32768)))
        input_bits = _to_bits(inputs)

        bp_output = obfuscated_bp.evaluate(input_bits, param_values=np.array(inputs, dtype=float))
        try:
            ir_output = _eval_ir_function(ir_function, inputs)
        except UninterpretableIR as e:
            # LA-630: an uninterpretable sample is not a mismatch and not
            # a match -- it is no evidence at all.
            uninterpretable += 1
            if first_error is None:
                first_error = str(e)
            continue

        if not _approx_equal(bp_output, ir_output, tol=1e-6):
            mismatches.append((str(inputs), ir_output, bp_output))

    evaluated = num_samples - uninterpretable
    score = 1.0 - len(mismatches) / max(evaluated, 1) if evaluated else 0.0
    if evaluated == 0:
        # no honest comparison happened at all -- unknown, never a verdict
        return {
            'equivalent': None,
            'score': None,
            'samples': num_samples,
            'evaluated': 0,
            'uninterpretable': uninterpretable,
            'mismatches': [],
            'note': 'UNKNOWN — IR uninterpretable: ' + str(first_error),
        }
    # LA-632: a clean pass over N random samples is not a proof and not
    # a validation gate -- it bounds the error rate statistically.  With
    # zero failures in N independent samples the true mismatch rate can
    # still be as high as ~3/N at 95% confidence (rule of three); the
    # verdict now carries that bound, the seed for reproducibility, and
    # an explicit validation_semantics field so callers cannot mistake a
    # stochastic partial pass for successful validation.
    confidence_bound = 3.0 / max(evaluated, 1)
    return {
        'equivalent': len(mismatches) == 0,
        'score': score,
        'samples': num_samples,
        'evaluated': evaluated,
        'uninterpretable': uninterpretable,
        'mismatches': mismatches,
        'seed': seed,
        'mismatch_rate_bound_95pct': confidence_bound if len(mismatches) == 0 else None,
        'validation_semantics': (
            'statistical-evidence-only: a passing verdict bounds the mismatch rate '
            'below %.4f at 95%% confidence over sampled inputs; it is NOT proof of '
            'equivalence and MUST NOT be used as a validation gate' % confidence_bound
        ) if len(mismatches) == 0 else 'FAILED: mismatches observed on sampled inputs',
        'note': 'MEASURED equivalence — not a formal proof'
                + ('' if uninterpretable == 0 else
                   f' ({uninterpretable} samples uninterpretable, verdict covers {evaluated})'),
    }


def compute_equivalence_score(original_func, obfuscated_bp: MatrixBranchingProgram) -> float:
    """Fraction of matching outputs across random inputs."""
    result = verify_equivalence(original_func, obfuscated_bp, num_samples=100)
    return result['score']


def _to_bits(values: list[int], bits_per_value: int = 16) -> list[int]:
    """Encode integer inputs to bits for branching-program evaluation.

    LA-631: the pre-fix encoded abs(v) -- negative inputs produced the
    SAME bits as their positive counterparts, so the branching program
    was evaluated on a different value than the IR oracle received, and
    equivalence verdicts compared semantics at different inputs.  The
    encoding is now two's-complement over bits_per_value bits: sign and
    magnitude are both represented, distinct signed inputs map to
    distinct bit strings, and the encoding is invertible.
    """
    bits = []
    mask = (1 << bits_per_value) - 1
    for v in values:
        tc = int(v) & mask  # two's complement modulo 2^bits_per_value
        for j in range(bits_per_value):
            bits.append((tc >> j) & 1)
    return bits or [0]


class UninterpretableIR(Exception):
    """The IR cannot be honestly interpreted -- unknown names, unsupported
    control flow, division by zero, or missing return shape.  LA-630: the
    pre-fix substituted ZERO for every one of these cases, so the oracle
    compared fabricated values and reported equivalence verdicts on
    semantics it never evaluated."""


def _eval_ir_function(ir_function, inputs: list[int]) -> float:
    body = getattr(ir_function, 'blocks', None)
    if not body:
        raise UninterpretableIR("function has no blocks -- nothing to interpret")
    if len(body) > 1:
        # LA-630: multi-block control flow is genuinely unsupported by
        # this interpreter -- the pre-fix silently evaluated the FIRST
        # block only and treated the result as the function's semantics.
        raise UninterpretableIR(
            f"multi-block control flow unsupported ({len(body)} blocks)")
    block = body[0]
    state = {f'%{n}': v for (n, _t), v in zip(
        getattr(ir_function, 'params', []), inputs)}
    state['1'] = 1
    state['0'] = 0

    for inst in getattr(block, 'instructions', []):
        _simulate_inst(inst, state)
    term = getattr(block, 'terminator', None)
    if term and term.opcode == 'ret':
        operands = getattr(term, 'operands', [])
        if len(operands) >= 2:
            v = operands[1]
            if isinstance(v, int):
                return float(v)
            if hasattr(v, 'name') and v.name in state:
                return float(state[v.name])
            if hasattr(v, 'name'):
                try:
                    return float(v.name)
                except (ValueError, TypeError):
                    raise UninterpretableIR(
                        f"return operand {v.name!r} unresolvable -- fabricated zero forbidden")
        raise UninterpretableIR("return terminator has no value operand")
    raise UninterpretableIR("block has no return terminator -- semantics undefined")


def _simulate_inst(inst, state: dict):
    op = getattr(inst, 'opcode', '')
    operands = getattr(inst, 'operands', [])
    result = getattr(inst, 'result', None)
    result_name = getattr(result, 'name', None) if result else None

    args = []
    for opnd in operands:
        if isinstance(opnd, int):
            args.append(float(opnd))
        elif hasattr(opnd, 'name'):
            try:
                args.append(float(opnd.name))
            except (ValueError, TypeError):
                if opnd.name not in state:
                    raise UninterpretableIR(
                        f"unknown operand name {opnd.name!r} -- zero substitution forbidden")
                args.append(float(state[opnd.name]))
        else:
            args.append(0.0)

    if op == 'store' and len(args) >= 1 and len(operands) >= 2:
        ptr = operands[1]
        if hasattr(ptr, 'name'):
            state[ptr.name] = args[0]
        return

    if result_name is None:
        return

    if op == 'load':
        state[result_name] = args[0] if args else 0.0
    elif op == 'alloca':
        state[result_name] = 0.0
    elif op == 'gep':
        state[result_name] = 0.0
    elif op == 'phi':
        if args:
            state[result_name] = args[0]
    elif op == 'not':
        state[result_name] = 1.0 if args[0] == 0.0 else 0.0
    elif op == 'nop':
        pass
    elif op == 'zext':
        state[result_name] = args[0] if args else 0.0
    elif op == 'call' and len(operands) >= 1:
        state[result_name] = args[0] if args else 0.0
    elif op in ('eq', 'ne', 'lt', 'le', 'gt', 'ge') and len(args) >= 2:
        if op == 'eq':
            state[result_name] = 1.0 if args[0] == args[1] else 0.0
        elif op == 'ne':
            state[result_name] = 1.0 if args[0] != args[1] else 0.0
        elif op == 'lt':
            state[result_name] = 1.0 if args[0] < args[1] else 0.0
        elif op == 'le':
            state[result_name] = 1.0 if args[0] <= args[1] else 0.0
        elif op == 'gt':
            state[result_name] = 1.0 if args[0] > args[1] else 0.0
        elif op == 'ge':
            state[result_name] = 1.0 if args[0] >= args[1] else 0.0
    elif len(args) >= 2:
        if op == 'add':
            state[result_name] = args[0] + args[1]
        elif op == 'sub':
            state[result_name] = args[0] - args[1]
        elif op == 'mul':
            state[result_name] = args[0] * args[1]
        elif op == 'div':
            if args[1] == 0:
                raise UninterpretableIR("division by zero -- fabricated zero forbidden")
            state[result_name] = args[0] / args[1]
        elif op == 'mod':
            if args[1] == 0:
                raise UninterpretableIR("modulo by zero -- fabricated zero forbidden")
            state[result_name] = args[0] % args[1]
        elif op == 'and':
            state[result_name] = float(int(args[0]) & int(args[1]))
        elif op == 'or':
            state[result_name] = float(int(args[0]) | int(args[1]))
        elif op == 'xor':
            state[result_name] = float(int(args[0]) ^ int(args[1]))
        elif op == 'shl':
            state[result_name] = float(int(args[0]) << int(args[1]))
        elif op == 'shr':
            state[result_name] = float(int(args[0]) >> int(args[1]))


def _approx_equal(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(a - b) < tol
