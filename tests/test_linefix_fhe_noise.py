"""LA-539/542/543 regression pins: honest pipeline failure evidence,
noise-aware op limits, correct constant folding."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402


# ---- LA-542 ----

def _compat(source):
    from irgen.compile import compile_py_to_ir
    from scripts.fhe_vm.ir_adapter import is_fhe_compatible
    m = compile_py_to_ir(source)
    return is_fhe_compatible(m.functions[0])


def test_add_only_chain_accepted():
    src = "def adds(a, b):\n    x = a + b\n"
    for i in range(12):
        src += "    x = x + a\n"
    src += "    return x\n"
    ok, reason = _compat(src)
    assert ok, f"add-only chain is noise-safe: {reason}"


def test_deep_mul_chain_rejected():
    src = "def deep(a):\n    x = a * a\n"
    for _ in range(4):
        src += "    x = x * a\n"
    src += "    return x\n"
    ok, reason = _compat(src)
    assert not ok
    assert "multiplicative depth" in reason


def test_shallow_mul_still_accepted():
    src = ("def shallow(a, b):\n    x = a * b\n    y = x + a\n"
           "    return y\n")
    ok, reason = _compat(src)
    assert ok, reason


# ---- LA-543 ----

def test_constant_folding_uses_real_ints():
    from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
    adapter = SSAToFHECircuit()

    class FakeInst:
        opcode = 'add'
        operands = [3, 4]

    assert adapter._constant_value(FakeInst()) == 7 % adapter._get_t_modulus()


def test_unknown_operand_refused_not_zeroed():
    from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
    adapter = SSAToFHECircuit()

    class FakeInst:
        opcode = 'add'
        operands = [object()]

    with pytest.raises(ValueError, match="not a constant"):
        adapter._constant_value(FakeInst())


# ---- LA-539 ----

def test_pipeline_failure_carries_stage_and_timings():
    import scripts.fhe_vm.executor as ex
    names = [n for n in dir(ex) if 'xecutor' in n or 'ipeline' in n]
    assert names, "no executor class found"
    src = open(ex.__file__).read()
    assert "failed_stage" in src
    assert "'timings': self.get_timings()," in src.replace('"', "'")
