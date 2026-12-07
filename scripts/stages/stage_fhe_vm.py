"""
stage_fhe_vm.py

Purpose:
Compiles crown-jewel IR functions into Fully Homomorphic Encryption (FHE)
circuits.  Compatible functions (≤10 arithmetic ops, single basic block,
no control flow/memory) are compiled to BGV scheme circuits, verified
for equivalence, and benchmarked for overhead.

Architectural Role:
Experimental compilation phase — evaluates whether selected function
bodies CAN be represented as FHE circuits operating on encrypted data.
Line audit LA-299: nothing is replaced or integrated -- no executable
replacement code is emitted, no circuit is linked into the runtime, and
the payload/IR is unmodified.  Even a fully "compiled" function remains
exactly as protected as it was before this stage; the manifest is
compile-feasibility evidence only.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, time, typing, ..common, scripts.fhe_vm (BGVScheme, FHEExecutor, etc.)

Security Relevance:
FHE circuits allow computation on encrypted data without decryption,
providing mathematical confidentiality for selected functions.
"""

from __future__ import annotations
import json
import os
import time  # noqa: F401 (this line binds a name used by an embedded template)

from ..common import log, BUILD_DIR


def stage_fhe_vm(args, ir_module=None):
    """Run FHE-VM compilation on the IR module.

    Args:
        args: argparse namespace with .fhe_vm and .fhe_vm_functions
        ir_module: IrModule from compile_py_to_ir, or None (will try to load)

    Returns:
        dict with manifest info, or None on failure.
    """
    log("FHE_VM", "FHE-VM compilation enabled")

    if ir_module is None:
        # Line audit LA-263: the fallback used to compile args.payload --
        # the ORIGINAL unobfuscated source -- so FHE compatibility and
        # benchmark evidence described different code than the artifact
        # being built.  The conflict-degradation layer already disables
        # fhe_vm when the IR stage is skipped (or aborts the build when
        # the feature was explicitly requested), so reaching this point
        # without an IR module is a pipeline inconsistency, not a case to
        # paper over with wrong-input evidence.
        log("FHE_VM",
            "No IR module available -- refusing to compile the "
            "unobfuscated payload as a substitute (LA-263)")
        return None

    from scripts.fhe_vm import BGVScheme, FHEExecutor, SSAToFHECircuit, is_fhe_compatible, verify_equivalence  # noqa: F401 (this line binds a name used by an embedded template)

    target_funcs_str = getattr(args, 'fhe_vm_functions', None)
    target_funcs = None
    if target_funcs_str:
        target_funcs = set(f.strip() for f in target_funcs_str.split(',') if f.strip())

    # LA-544: the default BGV parameters are demonstration-scale
    # (n=8/t=7/q~2^30) -- trivially insecure.  The manifest must carry
    # the honest security verdict so no consumer can read FHE compilation
    # here as crown-jewel protection evidence.
    from scripts.fhe_vm.scheme import BGVParameters
    security = BGVParameters().security_assessment()
    if security['demonstration_only']:
        log("FHE_VM", "WARNING: " + security['verdict'])

    manifest = {
        'enabled': True,
        'security_assessment': security,
        # Machine-readable honest boundary (LA-1590): compiling a circuit in
        # a side manifest is not artifact protection.  No function body is
        # replaced, no runtime dispatch exists, and this output must not be
        # consumed as protection evidence.  The stage is compile-feasibility
        # measurement only unless a future integration layer proves dispatch.
        'artifact_modified': False,
        'runtime_dispatch': False,
        'protection_evidence': False,
        'evidence_scope': (
            'compile-feasibility measurement only; the payload IR/artifact '
            'is unmodified and no encrypted execution path is integrated'
        ),
        'functions': {},
        'summary': {
            'total_functions': len(ir_module.functions),
            'compatible': 0,
            'compiled': 0,
            'verified': 0,
            'failed': 0,
            'total_keygen_ms': 0.0,
            'total_encrypt_ms': 0.0,
            'total_evaluate_ms': 0.0,
            'total_decrypt_ms': 0.0,
        },
    }

    from scripts.fhe_vm.scheme import BGVParameters as _BGVParameters
    # LA-541: one shared params object for the whole compilation run --
    # adapter constant reduction and executor encryption can never drift
    # into different residue classes
    _shared_fhe_params = _BGVParameters()

    for func in ir_module.functions:
        func_name = func.name

        if target_funcs is not None and func_name not in target_funcs:
            continue

        if func_name.startswith('__'):
            manifest['functions'][func_name] = {'status': 'skipped_internal'}
            continue

        compatible, reason = is_fhe_compatible(func)
        if not compatible:
            manifest['functions'][func_name] = {
                'status': 'incompatible',
                'reason': reason,
            }
            continue

        manifest['summary']['compatible'] += 1

        try:
            # LA-541: compile constants with the same plaintext modulus
            # the executor will use -- one shared params object threads
            # both sides (constructed before the loop)
            adapter = SSAToFHECircuit(params=_shared_fhe_params)
            circuit = adapter.convert_function(func)

            if circuit.num_ops() == 0:
                manifest['functions'][func_name] = {
                    'status': 'skipped_no_ops',
                }
                continue

            eq_result = verify_equivalence(func, circuit)
            is_equivalent = eq_result.get('equivalent', False)

            # Line audit LA-298: the pipeline used to execute every
            # circuit on the fixed input list [1, 2] regardless of the
            # function's arity or domain -- zero/one/many-input functions
            # were never validated against representative inputs, and the
            # pipeline result was never compared to the plain evaluation
            # at the same point, so a wrong-result encrypted path still
            # evidenced success.  Inputs now match the circuit's arity
            # with deterministic non-trivial values, and the decrypted
            # result must reproduce plain evaluation at that exact point.
            arity = len(circuit.input_gates)
            exec_inputs = [(i * 3 + 1) for i in range(arity)]
            executor = FHEExecutor(params=_shared_fhe_params)
            pipeline_result = executor.run_full_pipeline(circuit, exec_inputs)

            overhead_ms = sum(executor.get_timings().values()) * 1000

            # Honest status: a circuit that executes but does not reproduce
            # the source function's semantics is a miscompile, not a compile.
            # Counting those as 'compiled' inflated the evidence -- the old
            # memory-model defect produced wrong-result circuits that this
            # manifest still reported as successfully compiled.
            _plain_expected = None
            _result_matches = False
            if pipeline_result['success']:
                try:
                    from scripts.fhe_vm.circuit import CircuitEvaluator as _PlainEval
                    from scripts.fhe_vm.scheme import BGVParameters as _BGP, BGVScheme as _BGS
                    _plain_ev = _PlainEval(_BGS(_BGP()))
                    _plain_expected = _plain_ev.evaluate_plain(circuit, exec_inputs)
                    _result_matches = (pipeline_result['result'] == _plain_expected)
                except Exception:
                    # the plain oracle itself failed -- the encrypted
                    # result cannot be verified, so it is not evidence.
                    _plain_expected = None
            if not pipeline_result['success']:
                status = 'evaluation_failed'
            elif not _result_matches:
                # the encrypted path produced a result that does not
                # reproduce plain evaluation at the executed point --
                # that is a miscompile regardless of sampling evidence.
                status = 'miscompiled'
            elif is_equivalent:
                status = 'compiled'
            else:
                status = 'miscompiled'

            manifest['functions'][func_name] = {
                # LA-299: statuses here are compile-feasibility evidence
                # only -- no function body is replaced and nothing is
                # integrated into the artifact or runtime.
                'integrated': False,
                'status': status,
                'gates': circuit.gate_count(),
                'arithmetic_ops': circuit.num_ops(),
                'equivalent': is_equivalent,
                'overhead_ms': round(overhead_ms, 3),
                'circuit_str': str(circuit),
            }

            if pipeline_result['success'] and is_equivalent:
                manifest['summary']['compiled'] += 1
                manifest['summary']['verified'] += 1
                timings = pipeline_result.get('timings', {})
                manifest['summary']['total_keygen_ms'] += timings.get('keygen', 0) * 1000
                manifest['summary']['total_encrypt_ms'] += timings.get('encrypt', 0) * 1000
                manifest['summary']['total_evaluate_ms'] += timings.get('evaluate', 0) * 1000
                manifest['summary']['total_decrypt_ms'] += timings.get('decrypt', 0) * 1000
            elif pipeline_result['success']:
                manifest['summary']['miscompiled'] = manifest['summary'].get('miscompiled', 0) + 1
            else:
                manifest['summary']['failed'] += 1

        except Exception as e:
            log("FHE_VM", f"Failed to compile function {func_name}: {e}")
            manifest['functions'][func_name] = {
                'status': 'error',
                'error': str(e),
            }
            manifest['summary']['failed'] += 1

    manifest_path = os.path.join(BUILD_DIR, 'fhe_vm_manifest.json')
    try:
        with open(manifest_path, 'w', encoding='utf-8') as f:
            json.dump(manifest, f, indent=2, default=str)
        log("FHE_VM", f"Manifest written to {manifest_path}")
    except Exception as e:
        log("FHE_VM", f"Failed to write manifest: {e}")

    log("FHE_VM",
        f"compatible={manifest['summary']['compatible']} "
        f"compiled={manifest['summary']['compiled']} "
        f"verified={manifest['summary']['verified']} "
        f"failed={manifest['summary']['failed']}")

    return manifest
