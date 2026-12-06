"""LA-762: VM correctness proof binds to the real interpreter.

The symbolic proof compared two copies of the same handwritten model --
vacuously equal by construction.  Verdicts now additionally require
concrete agreement with the real VMInterpreter over random states.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_concrete_validation_in_verdict():
    from scripts.proofs.vm_correctness import VMCorrectnessProver
    p = VMCorrectnessProver(timeout_ms=5000)
    proof = p.prove_instruction("ADD")
    assert proof.counterexample and "concrete_validation" in str(proof.counterexample), \
        "verdicts must carry concrete interpreter evidence -- model-vs-model was LA-762"


def test_real_interpreter_agrees_on_arithmetic():
    from scripts.proofs.vm_correctness import VMCorrectnessProver
    p = VMCorrectnessProver(timeout_ms=5000)
    for op in ("ADD", "SUB", "XOR", "AND", "OR"):
        ok, detail = p._concrete_differential_check(op, trials=4)
        assert ok is True, f"{op}: real interpreter diverges from model: {detail}"


def test_differential_uses_real_interpreter():
    src = open(ROOT + "/scripts/proofs/vm_correctness.py", encoding="utf-8").read()
    assert "from vm.interpreter import VMInterpreter" in src
    assert "_concrete_differential_check" in src


def test_positive_control_proofs_still_pass():
    """Genuine ops must still prove end-to-end."""
    from scripts.proofs.vm_correctness import VMCorrectnessProver
    p = VMCorrectnessProver(timeout_ms=5000)
    assert p.prove_instruction("XOR").equivalent is True
