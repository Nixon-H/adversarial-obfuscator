"""LA-540: FHE adapter ignored terminator returns.

The compiler represents returns as block.terminator, but the adapter
scanned block.instructions -- constant-return functions compiled to
empty zero-producing circuits.  The terminator's return value now
resolves through the real operand machinery.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_constant_return_produces_circuit():
    from irgen.compile import compile_py_to_ir
    from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
    ir = compile_py_to_ir("def f():\n    return 4\n")
    circuit = SSAToFHECircuit().convert_function(ir.functions[0])
    assert len(circuit.gates) > 0, \
        "constant-return function compiled to an empty circuit"
    assert circuit.output_gate is not None


def test_constant_return_verifies_encrypted():
    from irgen.compile import compile_py_to_ir
    from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
    from scripts.fhe_vm.executor import verify_equivalence
    ir = compile_py_to_ir("def f():\n    return 4\n")
    func = ir.functions[0]
    circuit = SSAToFHECircuit().convert_function(func)
    res = verify_equivalence(func, circuit)
    assert res["equivalent"] is True
    assert res["details"][0]["circuit_result"] == 4


def test_parametric_return_positive_control():
    """No regression: parametric functions still convert and verify."""
    from irgen.compile import compile_py_to_ir
    from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
    from scripts.fhe_vm.executor import verify_equivalence
    ir = compile_py_to_ir("def add(a, b):\n    return a + b\n")
    func = ir.functions[0]
    circuit = SSAToFHECircuit().convert_function(func)
    res = verify_equivalence(func, circuit)
    assert res["equivalent"] is True


def test_terminator_scanned():
    src = open(ROOT + "/scripts/fhe_vm/ir_adapter.py", encoding="utf-8").read()
    assert "block.terminator" in src or "getattr(block, 'terminator'" in src, \
        "the terminator return scan must never be lost again"
