"""LA-298 regression pins: FHE validation must use arity-matched inputs
and verify the decrypted result against plain evaluation at that point."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_fhe_vm.py")


def test_no_fixed_inputs():
    src = open(STAGE).read()
    assert "run_full_pipeline(circuit, [1, 2])" not in src


def test_arity_matched_inputs():
    src = open(STAGE).read()
    assert "arity = len(circuit.input_gates)" in src
    assert "exec_inputs" in src


def test_result_compared_to_plain():
    src = open(STAGE).read()
    assert "evaluate_plain(circuit, exec_inputs)" in src
    assert "_result_matches" in src


def test_plain_oracle_behavioral():
    # the exact property the stage now validates: the encrypted pipeline
    # must reproduce plain evaluation at the executed inputs.
    from scripts.fhe_vm.circuit import FHECircuit, CircuitEvaluator
    from scripts.fhe_vm.scheme import BGVParameters, BGVScheme
    from scripts.fhe_vm.executor import FHEExecutor
    c = FHECircuit()
    a = c.new_gate('input')
    b = c.new_gate('input')
    c.input_gates = [a, b]
    s = c.new_gate('add', [a, b])
    o = c.new_gate('output', [s])
    c.set_output(o)
    inputs = [(i * 3 + 1) for i in range(len(c.input_gates))]
    plain = CircuitEvaluator(BGVScheme(BGVParameters())).evaluate_plain(c, inputs)
    r = FHEExecutor().run_full_pipeline(c, inputs)
    assert r['success'] and r['result'] == plain
