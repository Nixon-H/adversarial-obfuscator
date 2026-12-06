"""LA-404/405/406 regression pins: distributed-VM honesty, fail-closed
host failure, machine-word arithmetic."""
import sys

sys.path.insert(0, ".")
from scripts.distributed.vm_cluster import DistributedVMExecutor, _machine_word


def test_la405_host_failure_fails_closed():
    # audit reproduction: host 0 failed, loadi r0,42 must NOT silently skip
    vm = DistributedVMExecutor(mode="simulation")
    vm.load_program([{"op": "loadi", "rd": "r0", "val": 42}])
    vm._host_failures[0] = True
    try:
        vm.run()
        raise AssertionError("host failure must not silently skip instructions")
    except RuntimeError as e:
        assert "host 0 failed" in str(e)


def test_la406_wide_loadi_store_no_crash():
    # audit reproduction: loadi 2**31 then store crashed with OverflowError
    vm = DistributedVMExecutor(mode="simulation")
    vm.load_program([
        {"op": "loadi", "rd": "r0", "val": 2**31},
        {"op": "store", "addr": 0, "rs": "r0"},
    ])
    vm.run()
    assert vm.state.registers["r0"] == 2**31


def test_la406_huge_values_serialize():
    # audit reproduction: 1<<80 in a register made serialize() raise
    vm = DistributedVMExecutor(mode="simulation")
    vm.load_program([{"op": "loadi", "rd": "r0", "val": 1 << 80}])
    vm.run()
    data = vm.state.serialize()
    assert len(data) > 0
    # machine-word semantics: value wrapped, not crashed
    assert vm.state.registers["r0"] == _machine_word(1 << 80)


def test_la406_arithmetic_positive_control():
    vm = DistributedVMExecutor(mode="simulation")
    vm.load_program([
        {"op": "loadi", "rd": "r0", "val": 20},
        {"op": "loadi", "rd": "r1", "val": 22},
        {"op": "add", "rd": "r2", "rs1": "r0", "rs2": "r1"},
    ])
    vm.run()
    assert vm.state.registers["r2"] == 42


def test_la404_centralized_simulation_documented():
    src = open("scripts/distributed/vm_cluster.py").read()
    assert "CENTRALIZED orchestration" in src
    assert "not partitioned distributed execution" in src


def test_la404_snapshot_advisory_documented():
    src = open("scripts/distributed/vm_cluster.py").read()
    assert "advisory only" in src
