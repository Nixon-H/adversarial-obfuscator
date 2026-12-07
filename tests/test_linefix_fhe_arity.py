"""LA-533/534 regression pins: strict FHE arity, honest modular semantics."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.fhe_vm.circuit import FHECircuit, CircuitEvaluator
from scripts.fhe_vm.scheme import BGVScheme


def _circuit():
    c = FHECircuit()
    g1 = c.new_gate("input")
    g2 = c.new_gate("input")
    g3 = c.new_gate("add", [g1, g2])
    c.set_output(g3)
    return c


def test_la533_short_input_rejected_plain():
    ev = CircuitEvaluator(BGVScheme())
    with pytest.raises(ValueError):
        ev.evaluate_plain(_circuit(), [5])


def test_la533_short_input_rejected_encrypted():
    scheme = BGVScheme()
    scheme.keygen()
    ev = CircuitEvaluator(scheme)
    ct = scheme.encrypt(1)
    with pytest.raises(ValueError):
        ev.evaluate_encrypted(_circuit(), [ct])


def test_la533_correct_arity_positive_control():
    scheme = BGVScheme()
    ev = CircuitEvaluator(scheme)
    assert ev.evaluate_plain(_circuit(), [5, 7]) == 12 % scheme.params.t


def test_la534_modular_semantics_documented():
    src = open("scripts/fhe_vm/circuit.py").read()
    fn = src[src.index("def evaluate_plain"):]
    assert "modular" in fn.lower() or "modulus" in fn.lower(), \
        "the plaintext reference must honestly document mod-t semantics"
