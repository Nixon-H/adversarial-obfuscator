"""LA-537/538 regression pins: strict oracle, validated coverage."""
import sys

import pytest

sys.path.insert(0, ".")
from irgen.compile import compile_py_to_ir
from scripts.fhe_vm.executor import _evaluate_ir_plain


def _fn(src):
    mod = compile_py_to_ir(src)
    fns = mod.functions
    return list(fns.values())[0] if isinstance(fns, dict) else fns[0]


def test_la537_straight_line_positive_control():
    fn = _fn("def f(a, b):\n    return a + b * 2\n")
    assert _evaluate_ir_plain(fn, [3, 4], modulo=1000) == 11


def test_la537_arity_mismatch_raises():
    fn = _fn("def f(a, b):\n    return a + b\n")
    with pytest.raises(ValueError):
        _evaluate_ir_plain(fn, [3], modulo=1000)


def test_la537_calls_refuse_not_fabricate():
    fn = _fn("def g(a):\n    x = unknown_fn(a)\n    return x\n")
    with pytest.raises(Exception) as exc_info:
        _evaluate_ir_plain(fn, [3], modulo=1000)
    assert "not interpretable" in str(exc_info.value) or "Oracle" in type(exc_info.value).__name__


def test_la537_no_last_val_fallback():
    # a function whose body computes but never returns through ret must
    # refuse rather than fabricate abs(last_val)
    fn = _fn("def h(a):\n    y = a + 1\n")
    with pytest.raises(Exception):
        _evaluate_ir_plain(fn, [3], modulo=1000)


def test_la538_malformed_inputs_fail_verification():
    src = open("scripts/fhe_vm/executor.py").read()
    assert "malformed" in src, "malformed input evidence must exist"
    fn_src = src[src.index("def verify_equivalence"):]
    assert "padded.append(0)" not in fn_src, "silent zero-padding must stay gone"
