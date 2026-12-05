"""LA-223 regression pins: the custom VM compiler and executor share one
operand-width contract — bytecode produced by the VM's own compiler executes
with the intended semantics, and malformed instructions fail closed."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest


def _vm_class():
    import obfuscator.core.sources as S
    src = S.CUSTOM_VM_SOURCE
    for k, v in {
        "{CUSTOM_VM_CLS}": "CVM",
        "{METHOD_VM_COMPILE}": "vm_compile",
        "{METHOD_VM_EXECUTE}": "vm_execute",
        "{METHOD_VM_RESET}": "vm_reset",
    }.items():
        src = src.replace(k, v)
    src = src.replace("_nixon_ランダム랜덤", "random")
    src = "import random\n" + src
    ns = {}
    exec(compile(src, "<v>", "exec"), ns)
    return ns["CVM"]


def test_compile_execute_roundtrip():
    CVM = _vm_class()
    vm = CVM()
    bc = vm.vm_compile([(0, 0, 42), (0, 1, 8), (1, 0, 1), (15,)])
    vm.halted = False
    assert vm.vm_execute(bc) == 50


def test_wide_immediate_width():
    CVM = _vm_class()
    vm = CVM()
    bc = vm.vm_compile([(0, 2, 1000), (15,)])
    vm.halted = False
    vm.vm_execute(bc)
    assert vm.registers[2] == 1000


def test_xor_semantics():
    CVM = _vm_class()
    vm = CVM()
    bc = vm.vm_compile([(0, 0, 255), (0, 1, 255), (2, 0, 1), (15,)])
    vm.halted = False
    assert vm.vm_execute(bc) == 0


def test_arity_mismatch_fails_closed():
    CVM = _vm_class()
    with pytest.raises(ValueError):
        CVM().vm_compile([(0, 0)])


def test_operand_overflow_fails_closed():
    CVM = _vm_class()
    with pytest.raises(ValueError):
        CVM().vm_compile([(0, 0, 70000)])


def test_width_contract_table_present():
    CVM = _vm_class()
    assert CVM._OPERAND_WIDTHS[0] == (1, 2)
    assert CVM._OPERAND_WIDTHS[10] == (2, 1)
    assert CVM._OPERAND_WIDTHS[15] == ()
