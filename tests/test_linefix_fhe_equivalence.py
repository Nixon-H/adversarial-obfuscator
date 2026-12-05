"""LA-536: FHE equivalence verification never evaluated the encrypted circuit.

verify_equivalence() generated keys but compared only plaintext circuit
evaluation against the plaintext IR interpreter -- keys discarded
unused, no encryption, no encrypted gate evaluation, no decryption, no
noise/ciphertext correctness checking.  A positive verdict said nothing
about the FHE execution path.  Verification now runs the real pipeline:
encrypt -> evaluate_encrypted -> decrypt -> compare, for every input.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _add_circuit():
    from irgen.compile import compile_py_to_ir
    from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
    ir_module = compile_py_to_ir("def add(a, b):\n    return a + b\n")
    func = ir_module.functions[0]
    circuit = SSAToFHECircuit().convert_function(func)
    return func, circuit


def test_encrypted_path_actually_exercised():
    from scripts.fhe_vm.executor import verify_equivalence
    func, circuit = _add_circuit()
    res = verify_equivalence(func, circuit)
    assert res["fhe_path_tested"] > 0, \
        "verification must exercise the encrypted path"
    assert res["fhe_path_tested"] == res["total"]


def test_correct_circuit_verifies_positive_control():
    """No feature removal: correct circuits still verify equivalent."""
    from scripts.fhe_vm.executor import verify_equivalence
    func, circuit = _add_circuit()
    res = verify_equivalence(func, circuit)
    assert res["equivalent"] is True
    assert res["failures"] == 0


def test_sabotaged_circuit_caught():
    """A broken encrypted path must produce a negative verdict."""
    from scripts.fhe_vm.executor import verify_equivalence
    func, circuit = _add_circuit()
    for gate in circuit.gates.values():
        if gate.gate_type == "add":
            gate.gate_type = "mul"
            break
    res = verify_equivalence(func, circuit)
    assert res["equivalent"] is False, \
        "sabotaged circuit must not verify as equivalent"
    assert res["failures"] > 0


def test_no_plaintext_only_verification():
    src = open(ROOT + "/scripts/fhe_vm/executor.py", encoding="utf-8").read()
    i = src.index("def verify_equivalence")
    body = src[i:i+4200]
    assert "evaluate_encrypted" in body, \
        "the encrypted evaluation path must be the verification path"
    assert "encrypt_array" in body and "decrypt" in body
