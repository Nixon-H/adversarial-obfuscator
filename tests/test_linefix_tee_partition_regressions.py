"""LA-032/033 regression pins: TEE partitioning must never emit
silently-broken modules or memory-unsafe stubs."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest


def _mod_with_cross_call():
    from irgen.compile import IrModule, IrFunction, IrType
    mod = IrModule("t")
    crit = IrFunction("critical_key", IrType.i32())
    crit.new_block("entry")
    caller = IrFunction("caller", IrType.void())
    caller.new_block("entry").call("critical_key", [], IrType.i32())
    mod.functions.extend([crit, caller])
    return mod


def test_partition_with_cross_boundary_call_fails_closed():
    """LA-033: a host module calling a critical function would dangle —
    the partition must refuse."""
    from irgen.tee_partition import partition_program
    with pytest.raises(NotImplementedError, match="LA-033"):
        partition_program(_mod_with_cross_call(), ["critical_key"])


def test_clean_partition_preserved():
    """Feature preservation: modules without cross-boundary calls still
    partition correctly."""
    from irgen.compile import IrModule, IrFunction, IrType
    from irgen.tee_partition import partition_program
    mod = IrModule("t")
    crit = IrFunction("critical_key", IrType.i32())
    crit.new_block("entry")
    helper = IrFunction("helper", IrType.void())
    helper.new_block("entry")
    mod.functions.extend([crit, helper])
    host, enclave = partition_program(mod, ["critical_key"])
    assert len(enclave.functions) == 1
    assert len(host.functions) == 1
    assert enclave.functions[0].name == "critical_key"


def test_stub_generation_fails_closed():
    """LA-032: the argc/void*-argv interface cannot serialize correctly —
    generation must refuse rather than emit memory-unsafe C."""
    from irgen.tee_partition import generate_enclave_entry_stubs
    with pytest.raises(NotImplementedError, match="LA-032"):
        generate_enclave_entry_stubs(["derive_key"])


def test_failure_messages_name_the_defects():
    from irgen.tee_partition import partition_program, generate_enclave_entry_stubs
    try:
        generate_enclave_entry_stubs(["f"])
        raise AssertionError("did not fail closed")
    except NotImplementedError as e:
        assert "uninitialized memory" in str(e) or "memory-unsafe" in str(e)
    try:
        partition_program(_mod_with_cross_call(), ["critical_key"])
        raise AssertionError("did not fail closed")
    except NotImplementedError as e:
        assert "silently-broken" in str(e)
