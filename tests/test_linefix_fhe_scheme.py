"""LA-541/545/546/547 regression pins: FHE scheme correctness cluster."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
from scripts.fhe_vm.scheme import BGVParameters, BGVScheme


def test_la541_adapter_threads_params():
    p = BGVParameters()
    assert SSAToFHECircuit(params=p)._get_t_modulus() == p.t
    assert SSAToFHECircuit()._get_t_modulus() == BGVParameters().t


def test_la545_discrete_gaussian_not_truncated():
    import ast as _ast
    src = open("scripts/fhe_vm/scheme.py").read()
    tree = _ast.parse(src)
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Call) and getattr(node.func, "id", "") == "random_poly":
            pass
    fn = src[src.index("def random_poly"):]
    fn = fn[:fn.index("\n    def ") if "\n    def " in fn else len(fn)]
    assert "round(" in fn, "discrete Gaussian must round-to-nearest, not truncate"


def test_la546_exhausted_budget_refuses():
    s = BGVScheme()
    s.keygen()
    s.error_tracker.noise_budget = -1.0
    ct = s.encrypt(2)
    with pytest.raises(ValueError):
        s.add(ct, ct)


def test_la546_positive_control_within_budget():
    s = BGVScheme()
    s.keygen()
    ct = s.encrypt(2)
    ct2 = s.add(ct, ct)
    assert s.decrypt(ct2) == 4 % s.params.t


def test_la547_out_of_range_rejected():
    s = BGVScheme()
    s.keygen()
    with pytest.raises(ValueError):
        s.encrypt(99)


def test_la547_positive_controls():
    s = BGVScheme()
    s.keygen()
    ct = s.encrypt(3)
    assert s.decrypt(ct) == 3
    ct2 = s.encrypt(99, strict_range=False)
    assert s.decrypt(ct2) == 99 % s.params.t
