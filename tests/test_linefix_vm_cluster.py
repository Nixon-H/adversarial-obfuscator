"""LA-407/408 regression pins: strict full-word memory loads; identical
synchronization semantics across serial and multiprocess modes."""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.distributed.vm_cluster import (  # noqa: E402
    DistributedVMExecutor, VMPartitionedState, _vm_exec_memory)

PROG = [
    {"op": "loadi", "rd": "r0", "val": 7},
    {"op": "loadi", "rd": "r1", "val": 3},
    {"op": "add", "rd": "r2", "rs1": "r0", "rs2": "r1"},
    {"op": "mul", "rd": "r3", "rs1": "r2", "rs2": "r0"},
]


def _mem_state():
    st = VMPartitionedState(
        registers={"r0": 0}, memory=bytearray(1024), stack=[],
        program_counter=0, sync_counter=0)
    return st


# ---- LA-407 ----

def test_load_at_memory_end_reads_nothing():
    st = _mem_state()
    st.registers["r0"] = 12345
    # store a byte pattern at the end so a short read WOULD produce data
    st.memory[1022] = 0xFF
    st.memory[1023] = 0xFF
    st.registers["r0"] = 0
    _vm_exec_memory(st, {"op": "load", "addr": 1022, "rd": "r0"})
    assert st.registers["r0"] == 0, "short two-byte read produced a value"


def test_load_in_bounds_still_works():
    st = _mem_state()
    _vm_exec_memory(st, {"op": "store", "addr": 100, "rs": "r0"})
    st.registers["r0"] = 42
    _vm_exec_memory(st, {"op": "store", "addr": 100, "rs": "r0"})
    st.registers["r0"] = 0
    _vm_exec_memory(st, {"op": "load", "addr": 100, "rd": "r0"})
    assert st.registers["r0"] == 42


def test_load_exactly_at_last_full_word_ok():
    st = _mem_state()
    st.registers["r0"] = 7
    _vm_exec_memory(st, {"op": "store", "addr": 1020, "rs": "r0"})
    st.registers["r0"] = 0
    _vm_exec_memory(st, {"op": "load", "addr": 1020, "rd": "r0"})
    assert st.registers["r0"] == 7


def test_serial_executor_load_strict():
    vm = DistributedVMExecutor(mode="simulation")
    vm.state.registers["r0"] = 99
    vm._exec_memory({"op": "store", "addr": 1020, "rs": "r0"})
    vm.state.registers["r0"] = 0
    vm._exec_memory({"op": "load", "addr": 1022, "rd": "r0"})
    assert vm.state.registers["r0"] == 0


# ---- LA-408 ----

def test_serial_sync_semantics_even_pc_only():
    vm = DistributedVMExecutor(mode="simulation")
    vm.load_program(copy.deepcopy(PROG))
    state = vm.run()
    # 4 instructions at pc 0..3; sync fires when the ADVANCED pc is even:
    # after instr0 pc=1 (no), instr1 pc=2 (yes), instr2 pc=3 (no),
    # instr3 pc=4 (yes) -> exactly 2
    assert state.sync_counter == 2
    assert state.registers["r3"] == 70


def test_multiprocess_matches_serial_exactly():
    serial = DistributedVMExecutor(mode="simulation")
    serial.load_program(copy.deepcopy(PROG))
    s = serial.run()
    mp = DistributedVMExecutor(mode="multiprocess")
    mp.load_program(copy.deepcopy(PROG))
    m = mp.run()
    assert s.registers == m.registers
    assert s.sync_counter == m.sync_counter


def test_no_sync_event_theater_remains():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "distributed",
                            "vm_cluster.py")).read()
    assert "mp.Event" not in src
    assert "_sync_events" not in src
