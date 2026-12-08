"""Regression tests for adversarial bugs in proof/verification machinery."""

import z3

from scripts.certificates.certificate import CertificateChain, emit_certificate
from scripts.fhe_vm.executor import verify_equivalence
from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
from scripts.proof_coverage.aggregator import compute_overall_score
from scripts.proof_coverage.coverage import ProofCoverage
from scripts.proof_soundness.harness import ProofSoundnessHarness, SoundnessTest
from scripts.proofs.jit_reassembly import JITReassemblyProver
from scripts.proofs.mutation_safety import MutationSafetyProver
from scripts.proofs.proof_carrying import ProofCarryingObfuscator
from scripts.proofs.semantic_preservation import SemanticPreservationProver
from scripts.proofs.vm_correctness import VmProof, verify_certificate_dict
from scripts.proofs.watermark_survivability import (
    DEADCODE,
    IDENTITY,
    RENAME,
    Transformation,
    WatermarkSurvivabilityProver,
)
from scripts.verifier.standalone_verifier import StandaloneVerifier
from irgen.compile import compile_py_to_ir


def _embedded_chain_file(tmp_path, chain):
    path = tmp_path / "artifact.bin"
    path.write_bytes(b"binary-prefix")
    ProofCarryingObfuscator(timeout_ms=5000).embed_proof_section(str(path), chain)
    return path


def test_vm_certificate_verifier_rejects_authentic_negative_proof():
    proof = VmProof(
        pass_name="vm_correctness",
        opcode="ADD",
        equivalent=False,
        solver_time_ms=1.0,
        counterexample={"r1": 1},
    )
    cert = proof.to_certificate_dict()

    assert verify_certificate_dict(cert) is False


def test_vm_execution_trace_rejects_truncated_instruction_bytes():
    from scripts.proofs.vm_correctness import VM_OPCODES, VMCorrectnessProver

    proof = VMCorrectnessProver(timeout_ms=5000).prove_execution_trace(
        bytes([VM_OPCODES["ADD"]]), {}
    )

    assert proof.equivalent is False
    assert "truncated ADD" in proof.counterexample["error"]


def test_standalone_reverify_rejects_vacuous_assert_false_formula(tmp_path):
    x = z3.BitVec("x", 32)
    payload = {
        "solver_result": "unsat",
        "formulas": ["(assert false)"],
        "equivalent": True,
        "original_expr": x.sexpr(),
        "transformed_expr": (x + 1).sexpr(),
        "input_names": ["x"],
        "input_size": 32,
    }
    cert = emit_certificate("forged", "in", "out", payload, 1.0, validated=True)
    chain = CertificateChain([cert])
    chain.validate_chain()
    binary = _embedded_chain_file(tmp_path, chain)

    result = StandaloneVerifier(re_verify_proofs=True).verify(str(binary))

    assert result.passed is False
    assert any("expression-bound" in error for error in result.errors)


def test_standalone_verifier_rejects_pre_proof_binary_tampering(tmp_path):
    cert = emit_certificate(
        "identity",
        "in",
        "in",
        {"equivalent": True},
        1.0,
        validated=True,
    )
    chain = CertificateChain([cert])
    chain.validate_chain()
    binary = _embedded_chain_file(tmp_path, chain)
    tampered = bytearray(binary.read_bytes())
    tampered[0] ^= 1
    binary.write_bytes(bytes(tampered))

    result = StandaloneVerifier(re_verify_proofs=False).verify(str(binary))

    assert result.passed is False
    assert any("Binary hash" in error for error in result.errors)


def test_standalone_verifier_rejects_proof_without_binary_hash_binding(tmp_path):
    import base64

    cert = emit_certificate(
        "identity",
        "in",
        "in",
        {"equivalent": True},
        1.0,
        validated=True,
    )
    chain = CertificateChain([cert])
    chain.validate_chain()
    path = tmp_path / "unbound.bin"
    proof = base64.b64encode(chain.to_json().encode("utf-8")).decode("ascii")
    payload = f"\n# __NIXON_PROOF_BEGIN__:{proof}:__NIXON_PROOF_END__\n"
    path.write_bytes(b"binary-prefix" + payload.encode("ascii"))

    result = StandaloneVerifier(re_verify_proofs=False).verify(str(path))

    assert result.passed is False
    assert any("binary hash binding" in error for error in result.errors)


def test_standalone_verifier_rejects_certificate_marked_unvalidated(tmp_path):
    cert = emit_certificate(
        "failed-pass",
        "in",
        "out",
        {"equivalent": False},
        1.0,
        validated=False,
    )
    chain = CertificateChain([cert])
    chain.validate_chain()
    binary = _embedded_chain_file(tmp_path, chain)

    result = StandaloneVerifier(re_verify_proofs=False).verify(str(binary))

    assert result.passed is False
    assert any("validated=False" in error for error in result.errors)


def test_standalone_reverify_accepts_expression_bound_identity_certificate(tmp_path):
    x = z3.BitVec("x", 32)
    prover = ProofCarryingObfuscator(timeout_ms=5000)
    proof = prover.prove_equivalence("identity", x, x, [x])
    cert = emit_certificate(
        "identity",
        "x",
        "x",
        proof.to_dict(),
        proof.solver_time_ms,
        validated=proof.equivalent,
    )
    chain = CertificateChain([cert])
    chain.validate_chain()
    binary = _embedded_chain_file(tmp_path, chain)

    result = StandaloneVerifier(re_verify_proofs=True).verify(str(binary))

    assert result.passed is True, result.errors


def test_standalone_reverify_fails_closed_for_malformed_proof_payload(tmp_path):
    cert = emit_certificate(
        "malformed",
        "in",
        "out",
        {"equivalent": True},
        1.0,
        validated=True,
    )
    cert.equivalence_proof = ["not", "a", "dict"]
    chain = CertificateChain([cert])
    chain.validate_chain()
    binary = _embedded_chain_file(tmp_path, chain)

    result = StandaloneVerifier(re_verify_proofs=True).verify(str(binary))

    assert result.passed is False
    assert any("no proof data" in error for error in result.errors)


def test_ir_transformation_identity_smoke_proof_is_not_marked_validated():
    prover = ProofCarryingObfuscator(timeout_ms=5000)

    chain = prover.prove_ir_transformations("def f(): pass", ["arbitrary_mutation"])

    assert len(chain.certificates) == 1
    assert chain.certificates[0].validated is False
    assert chain.certificates[0].equivalence_proof["equivalent"] is False
    assert "does not establish" in chain.certificates[0].equivalence_proof["error"]


def test_watermark_checker_rejects_transformation_that_drops_all_keys():
    prover = WatermarkSurvivabilityProver(timeout_ms=5000)

    proof = prover.prove_survives_pass("wm", Transformation("drop", lambda state: {}))

    assert proof.survived is False
    assert "missing_keys" in proof.counterexample


def test_watermark_checker_requires_invariance_not_one_lucky_input():
    def one_way_symbolic_xor(state):
        mutated = dict(state)
        free = z3.BitVec("watermark_test_free_state", 64)
        for key in list(mutated):
            if key.startswith("wm_") and isinstance(mutated[key], z3.BitVecRef):
                mutated[key] = mutated[key] ^ free
        return mutated

    prover = WatermarkSurvivabilityProver(timeout_ms=5000)

    proof = prover.prove_survives_pass("wm", Transformation("one-way-xor", one_way_symbolic_xor))

    assert proof.survived is False


def test_watermark_checker_detects_in_place_mutation():
    def mutate_in_place(state):
        for key in list(state):
            if key.startswith("wm_") and isinstance(state[key], z3.BitVecRef):
                state[key] = z3.BitVecVal(0, 64)
        return state

    prover = WatermarkSurvivabilityProver(timeout_ms=5000)

    proof = prover.prove_survives_pass("wm", Transformation("in-place-zero", mutate_in_place))

    assert proof.survived is False


def test_watermark_pipeline_still_accepts_value_preserving_renames():
    prover = WatermarkSurvivabilityProver(timeout_ms=5000)

    proof = prover.prove_survives_pipeline("wm", [RENAME, DEADCODE, IDENTITY])

    assert proof.survived is True


def test_mutation_prover_rejects_independently_alpha_renamed_subtraction():
    original = "%r = %a - %b\nret %r"
    mutated = "%r = %b - %a\nret %r"

    proof = MutationSafetyProver(timeout_ms=5000).prove_mutation(original, mutated)

    assert proof.equivalent is False


def test_mutation_prover_uses_operator_precedence():
    original = "%r = 1 + 2 * %a\nret %r"
    mutated = "%r = 3 * %a\nret %r"

    proof = MutationSafetyProver(timeout_ms=5000).prove_mutation(original, mutated)

    assert proof.equivalent is False


def test_mutation_prover_compares_returned_output_not_only_temporaries():
    original = "%r = %a + 1\nret %r"
    mutated = "%r = %a + 1\nret %a"

    proof = MutationSafetyProver(timeout_ms=5000).prove_mutation(original, mutated)

    assert proof.equivalent is False


def test_mutation_prover_accepts_sound_ssa_temp_renaming():
    original = "%x = %y + 1\n%z = %x * 2\nret %z"
    mutated = "%a = %y + 1\n%z = %a * 2\nret %z"

    proof = MutationSafetyProver(timeout_ms=5000).prove_mutation(original, mutated)

    assert proof.equivalent is True


def test_jit_prover_rejects_independently_alpha_renamed_subtraction():
    original = "%r = %a - %b\nret %r"
    jit = "%r = %b - %a\nret %r"

    proof = JITReassemblyProver(timeout_ms=5000).prove_fragment(original, jit)

    assert proof.equivalent is False


def test_jit_prover_uses_operator_precedence():
    original = "%r = 1 + 2 * %a\nret %r"
    jit = "%r = 3 * %a\nret %r"

    proof = JITReassemblyProver(timeout_ms=5000).prove_fragment(original, jit)

    assert proof.equivalent is False


def test_jit_prover_compares_returned_output_not_only_temporaries():
    original = "%r = %a + 1\nret %r"
    jit = "%r = %a + 1\nret %a"

    proof = JITReassemblyProver(timeout_ms=5000).prove_fragment(original, jit)

    assert proof.equivalent is False


def test_semantic_prover_uses_function_parameter_order_for_renaming():
    before = "def f(x, y):\n    return x - y\n"
    after = "def f(z, a):\n    return a - z\n"

    proof = SemanticPreservationProver(timeout_ms=5000).prove_equivalence(before, after)

    assert proof.equivalent is False


def test_semantic_prover_still_accepts_positional_parameter_renaming():
    before = "def f(x):\n    y = x + 1\n    return y\n"
    after = "def f(a):\n    b = a + 1\n    return b\n"

    proof = SemanticPreservationProver(timeout_ms=5000).prove_variable_renaming(before, after)

    assert proof.equivalent is True


def test_semantic_prover_rejects_reassignment_instead_of_vacuous_equivalence():
    before = "def f():\n    x = 1\n    x = 2\n    return x\n"
    after = "def f():\n    x = 1\n    x = 3\n    return x\n"

    proof = SemanticPreservationProver(timeout_ms=5000).prove_equivalence(before, after)

    assert proof.equivalent is False
    assert "reassignment" in proof.error


def test_semantic_prover_prevents_local_variable_capture_of_free_input():
    before = "def f(x):\n    return y\n"
    after = "def f(x):\n    y = x + 1\n    return y\n"

    proof = SemanticPreservationProver(timeout_ms=5000).prove_equivalence(before, after)

    assert proof.equivalent is False


def test_semantic_prover_does_not_capture_same_named_locals_across_programs():
    before = "def f(x):\n    y = x + 1\n    return y\n"
    after = "def f(x):\n    y = x + 2\n    return y\n"

    proof = SemanticPreservationProver(timeout_ms=5000).prove_equivalence(before, after)

    assert proof.equivalent is False


def test_semantic_prover_rejects_identical_invalid_python_source():
    invalid = "def broken(:\n"

    proof = SemanticPreservationProver(timeout_ms=5000).prove_equivalence(invalid, invalid)

    assert proof.equivalent is False
    assert proof.error is not None


def test_safe_prime_generation_skips_composite_q():
    """Pin the hardened safe-prime contract for standardised parameters.

    This regression originally exercised the incremental runtime search and
    mocked a composite-q rejection branch.  That search was computationally
    infeasible at security-relevant sizes; covered sizes now use the public
    RFC 3526 safe-prime groups.  The composite-q protection therefore lives
    in verification of those embedded constants: both group constants must
    have their exact standardized sizes, satisfy p = 2q + 1, have prime p
    and q, and use a generator whose order-q subgroup contract verifies.
    """
    import scripts.zk_state.sigma_protocol as sigma

    assert sigma._RFC3526_GROUP14_P.bit_length() == 2048
    assert sigma._RFC3526_GROUP15_P.bit_length() == 3072

    for bits, expected_bits in ((2048, 2048), (3072, 3072)):
        params = sigma.generate_parameters(bits)

        assert params.p.bit_length() == expected_bits
        assert params.q.bit_length() == expected_bits - 1
        assert params.p == 2 * params.q + 1
        assert sigma._is_probable_prime(params.p)
        assert sigma._is_probable_prime(params.q)
        assert params.g == 4
        assert pow(params.g, params.q, params.p) == 1
        assert pow(params.g, 2, params.p) != 1, "generator must not be low-order"


def test_overall_proof_coverage_scales_with_covered_function_fraction():
    partial = ProofCoverage(
        stage="ast_ir",
        has_proof=True,
        proof_validated=True,
        functions_covered=1,
        functions_total=100,
    )

    assert compute_overall_score({"ast_ir": partial}) == 1.0


def test_soundness_harness_does_not_fabricate_vm_rejection():
    harness = ProofSoundnessHarness()
    test = SoundnessTest(
        test_id="vm-negative-control",
        target_proof="vm_correctness",
        test_type="identity",
        original_source="def f(x):\n    return x\n",
        modified_source="def f(x):\n    return x\n",
        expected_to_reject=True,
    )

    result = harness.run_test(test)

    assert result.actual_rejected is False
    assert result.passed is False
    assert "does not support" in result.error_message


def test_proof_coverage_requires_the_named_prover_entrypoint(monkeypatch):
    import sys
    import types

    from scripts.proof_coverage.inspector import check_proof_validity
    from scripts.proof_coverage.scanner import ProofCoverageScanner

    module = types.ModuleType("fake_missing_entrypoint")

    class MissingEntrypointProver:
        def __init__(self, timeout_ms=5000):
            self.timeout_ms = timeout_ms

    module.MissingEntrypointProver = MissingEntrypointProver
    monkeypatch.setitem(sys.modules, "fake_missing_entrypoint", module)

    assert check_proof_validity(
        "fake_missing_entrypoint",
        class_name="MissingEntrypointProver",
        method_name="prove_missing",
    ) is False

    scanner = ProofCoverageScanner()
    scanner.z3_ok = True
    coverage = scanner._probe_stage_proof(
        "fake",
        "fake_missing_entrypoint",
        "MissingEntrypointProver",
        "prove_missing",
        functions_total=7,
    )

    assert coverage.has_proof is False
    assert coverage.proof_validated is False
    assert coverage.functions_covered == 0


def test_fhe_adapter_preserves_parameter_order_when_first_use_is_reversed():
    source = "def f(a, b):\n    return b - a\n"
    function = compile_py_to_ir(source).functions[0]
    circuit = SSAToFHECircuit().convert_function(function)

    result = verify_equivalence(function, circuit, [[5, 2]])

    assert result["details"][0]["circuit_result"] == result["details"][0]["expected"]


def test_fhe_topological_sort_handles_duplicate_operands():
    source = "def f(a):\n    return a + a\n"
    function = compile_py_to_ir(source).functions[0]
    circuit = SSAToFHECircuit().convert_function(function)

    result = verify_equivalence(function, circuit, [[3]])

    assert result["details"][0]["circuit_result"] == 6


def test_fhe_evaluator_supports_explicit_output_gates():
    from scripts.fhe_vm.circuit import CircuitEvaluator, FHECircuit
    from scripts.fhe_vm.scheme import BGVParameters, BGVScheme

    circuit = FHECircuit()
    input_gate = circuit.new_gate("input")
    doubled = circuit.new_gate("add", [input_gate, input_gate])
    output_gate = circuit.new_gate("output", [doubled])
    circuit.set_output(output_gate)
    scheme = BGVScheme(BGVParameters())
    scheme.keygen()
    evaluator = CircuitEvaluator(scheme)

    assert evaluator.evaluate_plain(circuit, [3]) == 6
    encrypted = evaluator.evaluate_encrypted(circuit, [scheme.encrypt(3)])
    assert scheme.decrypt(encrypted) == 6


def test_fhe_default_equivalence_check_is_exhaustive_for_small_input_space():
    source = "def f(a, b):\n    return a + b\n"
    function = compile_py_to_ir(source).functions[0]
    circuit = SSAToFHECircuit().convert_function(function)

    result = verify_equivalence(function, circuit)

    assert result["total"] == 49
    assert result["coverage_complete"] is True
    assert result["equivalent"] is True


def test_fhe_single_sample_agreement_is_not_a_proof_of_equivalence():
    source = "def f(a, b):\n    return a + b\n"
    function = compile_py_to_ir(source).functions[0]
    circuit = SSAToFHECircuit().convert_function(function)

    result = verify_equivalence(function, circuit, [[0, 0]])

    assert result["sample_equivalent"] is True
    assert result["coverage_complete"] is False
    assert result["equivalent"] is False
