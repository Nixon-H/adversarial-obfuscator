import os
import struct
import threading
from dataclasses import dataclass
from enum import IntEnum
from typing import Dict, List, Optional


def _ctx():
    """The multiprocessing context this module spawns workers with.

    "spawn", not the platform default: forking a multi-threaded
    process is deprecated (Python 3.12+ warns) and may deadlock in the
    child, and Python 3.14 changes the default on Linux.
    """
    from .process_ctx import process_context
    return process_context()



class VMStatePartition(IntEnum):
    REGISTERS = 0
    MEMORY = 1
    STACK = 2


@dataclass
class VMPartitionedState:
    registers: Dict[str, int]
    memory: bytearray
    stack: List[int]
    program_counter: int
    sync_counter: int

    def serialize(self) -> bytes:
        buf = struct.pack(">I", self.program_counter)
        buf += struct.pack(">I", self.sync_counter)
        buf += struct.pack(">I", len(self.registers))
        for name, val in sorted(self.registers.items()):
            buf += struct.pack(">I", len(name)) + name.encode() + struct.pack(">q", val)
        buf += struct.pack(">I", len(self.memory))
        buf += bytes(self.memory)
        buf += struct.pack(">I", len(self.stack))
        for val in self.stack:
            buf += struct.pack(">q", val)
        return buf

    @classmethod
    def deserialize(cls, data: bytes) -> "VMPartitionedState":
        offset = 0
        pc, sc = struct.unpack(">II", data[offset:offset+8])
        offset += 8
        nregs = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        regs = {}
        for _ in range(nregs):
            nlen = struct.unpack(">I", data[offset:offset+4])[0]
            offset += 4
            name = data[offset:offset+nlen].decode()
            offset += nlen
            val = struct.unpack(">q", data[offset:offset+8])[0]
            offset += 8
            regs[name] = val
        mlen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        mem = bytearray(data[offset:offset+mlen])
        offset += mlen
        slen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        stack = []
        for _ in range(slen):
            val = struct.unpack(">q", data[offset:offset+8])[0]
            offset += 8
            stack.append(val)
        return cls(regs, mem, stack, pc, sc)


def _machine_word(v: int) -> int:
    """LA-406: registers and stack hold signed 64-bit machine words.

    Registers used to accept unbounded Python integers while serialize()
    required signed 64-bit and store required signed 32-bit, so ordinary
    arithmetic (a multiplication overflowing int64, loadi of 2**31) crashed
    the VM at a LATER operation instead of behaving like a machine.  Every
    register/stack write wraps to the 64-bit two's-complement machine word;
    32-bit memory stores truncate to the low word, as hardware does.
    """
    return ((int(v) + (1 << 63)) % (1 << 64)) - (1 << 63)



class DistributedVMExecutor:
    """Distributed-VM execution machinery.

    LA-404 integration boundary: this is a CENTRALIZED orchestration
    simulation, not partitioned distributed execution.  Host ids are
    chosen as ``pc % 3`` but every worker executes every opcode category
    regardless of the register/memory/stack partition map in ``_hosts``;
    the state is a single object synchronized in full, and
    ``get_host_state_snapshot`` returns all of it regardless of host id.
    What is genuinely demonstrated here is the dispatch/synchronization
    machinery (per-pc host selection, sync events, snapshot transfer).
    Enforcing the partition -- registers owned by one host, memory by
    another, cross-host access over RPC -- is a research integration and
    is NOT what this class provides.  Consumers must not cite this
    executor as evidence of partitioned execution.
    """

    def __init__(self, mode: str = "simulation"):
        self._worker_pids = set()
        self.mode = mode
        self._hosts: Dict[int, VMStatePartition] = {
            0: VMStatePartition.REGISTERS,
            1: VMStatePartition.MEMORY,
            2: VMStatePartition.STACK,
        }
        self.state = VMPartitionedState(
            registers={"r0": 0, "r1": 0, "r2": 0, "r3": 0, "acc": 0},
            memory=bytearray(1024),
            stack=[],
            program_counter=0,
            sync_counter=0,
        )
        self._instructions: List[Dict] = []
        self._host_failures: Dict[int, bool] = {0: False, 1: False, 2: False}
        self._lock = threading.Lock()

    def load_program(self, instructions: List[Dict]):
        self._instructions = instructions

    def _execute_on_host(self, host_id: int, instruction: Dict) -> Optional[bytes]:
        if self._host_failures.get(host_id, False):
            return None

        result = None

        with self._lock:
            op = instruction.get("op", "nop")
            if op in ("loadi", "add", "sub", "mul", "mov"):
                result = self._exec_registers(instruction)
            if op in ("load", "store"):
                result = self._exec_memory(instruction)
            if op in ("push", "pop", "call", "ret"):
                result = self._exec_stack(instruction)

        return result

    def _exec_registers(self, inst: Dict) -> Optional[bytes]:
        op = inst.get("op", "nop")
        if op == "loadi":
            reg = inst.get("rd", "r0")
            val = inst.get("val", 0)
            self.state.registers[reg] = _machine_word(val)
        elif op == "add":
            rd = inst.get("rd", "r0")
            rs1 = inst.get("rs1", "r0")
            rs2 = inst.get("rs2", "r0")
            self.state.registers[rd] = _machine_word(self.state.registers.get(rs1, 0) + self.state.registers.get(rs2, 0))
        elif op == "sub":
            rd = inst.get("rd", "r0")
            rs1 = inst.get("rs1", "r0")
            rs2 = inst.get("rs2", "r0")
            self.state.registers[rd] = _machine_word(self.state.registers.get(rs1, 0) - self.state.registers.get(rs2, 0))
        elif op == "mul":
            rd = inst.get("rd", "r0")
            rs1 = inst.get("rs1", "r0")
            rs2 = inst.get("rs2", "r0")
            self.state.registers[rd] = _machine_word(self.state.registers.get(rs1, 0) * self.state.registers.get(rs2, 0))
        elif op == "mov":
            rd = inst.get("rd", "r0")
            rs = inst.get("rs", "r0")
            self.state.registers[rd] = _machine_word(self.state.registers.get(rs, 0))
        return None

    def _exec_memory(self, inst: Dict) -> Optional[bytes]:
        op = inst.get("op", "nop")
        if op == "load":
            addr = inst.get("addr", 0)
            reg = inst.get("rd", "r0")
            # LA-407: the old check validated only addr < len(memory) and
            # then sliced four bytes, silently reading a short value near
            # the end of memory -- inconsistent with store, which
            # correctly requires the full word in range.
            if 0 <= addr and addr + 4 <= len(self.state.memory):
                val = int.from_bytes(self.state.memory[addr:addr+4], "little", signed=True)
                self.state.registers[reg] = _machine_word(val)
        elif op == "store":
            addr = inst.get("addr", 0)
            reg = inst.get("rs", "r0")
            if 0 <= addr + 4 <= len(self.state.memory):
                val = self.state.registers.get(reg, 0)
                self.state.memory[addr:addr+4] = (((val + (1 << 31)) % (1 << 32)) - (1 << 31)).to_bytes(4, "little", signed=True)
        return None

    def _exec_stack(self, inst: Dict) -> Optional[bytes]:
        op = inst.get("op", "nop")
        if op == "push":
            reg = inst.get("rs", "r0")
            self.state.stack.append(self.state.registers.get(reg, 0))
        elif op == "pop":
            reg = inst.get("rd", "r0")
            if self.state.stack:
                self.state.registers[reg] = _machine_word(self.state.stack.pop())
        elif op == "call":
            addr = inst.get("addr", 0)
            self.state.stack.append(self.state.program_counter + 1)
            self.state.program_counter = addr
        elif op == "ret":
            if self.state.stack:
                self.state.program_counter = self.state.stack.pop()
        return None

    def _synchronize(self):
        # The threading.Events this method used to set are gone: nothing
        # ever waited on them in any mode, so they were synchronization
        # theater (LA-408).  What remains is the meaningful part -- the
        # count of synchronization points, identical across modes.
        self.state.sync_counter += 1

    def step(self) -> bool:
        if self.state.program_counter >= len(self._instructions):
            return False

        inst = self._instructions[self.state.program_counter]
        host_id = self.state.program_counter % 3

        if self._host_failures.get(host_id, False):
            # LA-405: skipping the instruction and advancing the pc
            # fabricates a wrong final state indistinguishable from a
            # correct run (`loadi r0,42` ended with r0 == 0).  There is no
            # failover replication in this executor, so the only honest
            # outcomes are executing the instruction or failing closed.
            raise RuntimeError(
                f"host {host_id} failed: cannot execute instruction "
                f"{self.state.program_counter} ({inst.get('op', 'nop')}); "
                "execution aborted rather than silently skipped")

        op = inst.get("op", "nop")
        stack_len_before = len(self.state.stack)
        self._execute_on_host(host_id, inst)

        # Control-flow ops (call/ret) write the program counter
        # themselves: the pushed return address is the instruction after
        # the call, and ret pops exactly that address. Advancing the pc
        # unconditionally here resumed one instruction late after every
        # call/ret (the call target's first instruction was skipped).
        # Only the fall-through case advances sequentially — including
        # ret with an empty stack, which transfers no control. (A pure
        # pc-before/after equality check would misfire on the degenerate
        # `call` that targets its own address.)
        control_flow = op == "call" or (op == "ret" and stack_len_before > 0)
        if not control_flow:
            self.state.program_counter += 1
        if self.state.program_counter % 2 == 0:
            self._synchronize()

        return self.state.program_counter < len(self._instructions)

    def run(self) -> VMPartitionedState:
        if self.mode == "multiprocess":
            return self.run_multiprocess()
        while self.step():
            pass
        return self.state

    def run_multiprocess(self) -> VMPartitionedState:
        instructions = list(self._instructions)
        state = self.state
        num_hosts = 3

        in_queues = {hid: _ctx().Queue() for hid in range(num_hosts)}
        out_queues = {hid: _ctx().Queue() for hid in range(num_hosts)}
        processes = []

        for hid in range(num_hosts):
            p = _ctx().Process(
                target=_vm_worker,
                args=(hid, in_queues[hid], out_queues[hid]),
            )
            p.start()
            processes.append(p)

        # Drive execution by the program counter, exactly like step():
        # the previous loop enumerated instructions linearly and ignored
        # control flow entirely, so any program using call/ret executed
        # every instruction in layout order — a silently wrong result.
        try:
            step_idx = 0
            while state.program_counter < len(instructions):
                pc_before = state.program_counter
                inst = instructions[pc_before]
                hid = pc_before % num_hosts
                op = inst.get("op", "nop")
                stack_len_before = len(state.stack)
                in_queues[hid].put(("execute", inst, state.serialize()))
                try:
                    msg = out_queues[hid].get(timeout=5)
                except Exception as exc:
                    raise RuntimeError(
                        "distributed VM worker %d did not answer: execution "
                        "state is unrecoverable, refusing to fabricate "
                        "results" % hid) from exc
                if not msg or msg[0] != "result":
                    raise RuntimeError(
                        "distributed VM worker %d returned a malformed "
                        "reply" % hid)
                if len(msg) > 2:
                    self._worker_pids.add(msg[2])
                state = VMPartitionedState.deserialize(msg[1])
                # Same control-flow discipline as step(): only the
                # fall-through case advances the program counter.
                control_flow = op == "call" or (
                    op == "ret" and stack_len_before > 0)
                if not control_flow:
                    state.program_counter += 1
                # Identical rule to step(): synchronize at even program
                # counters, and ONLY there.  (The multiprocess events that
                # used to be set and immediately cleared here are gone --
                # no worker ever waited on them, so they were
                # synchronization theater, LA-408.)
                if state.program_counter % 2 == 0:
                    state.sync_counter += 1
                step_idx += 1
        finally:
            for hid in range(num_hosts):
                try:
                    in_queues[hid].put(None)
                except Exception:
                    pass

            for p in processes:
                p.join(timeout=2)
                if p.is_alive():
                    p.terminate()
                    p.join(timeout=1)

        self.state = state
        return self.state

    def run_multiprocess_partitioned(self) -> VMPartitionedState:
        """Architecturally incorrect — fails closed instead of fabricating.

        The design partitioned instructions round-robin across workers
        and had each worker execute its whole partition independently on
        a private state snapshot, once per barrier round, while the
        parent merged whichever full-state snapshots arrived last. Every
        cross-partition data dependency (registers written on one host,
        read on another — the common case) was violated, instructions
        were executed max-partition-length times rather than once, and
        the merge order was nondeterministic. No minimal repair exists:
        correct partitioned execution needs per-instruction dependency
        synchronization, which is exactly what run_multiprocess already
        provides by round-tripping the whole state through the parent
        on every step. Use run_multiprocess (mode="multiprocess"), which
        preserves the sequential semantics including control flow.
        """
        raise NotImplementedError(
            "run_multiprocess_partitioned cannot execute correctly: "
            "partitions have cross-host data dependencies this design "
            "cannot synchronize. Use run_multiprocess (mode="
            "'multiprocess'), which is dependency-correct.")

    def simulate_host_failure(self, host_id: int):
        self._host_failures[host_id] = True

    def recover_host(self, host_id: int):
        self._host_failures[host_id] = False

    def get_host_state_snapshot(self, host_id: int) -> bytes:
        # LA-404: the host_id argument is advisory only -- there is no
        # partition to slice, so the honest snapshot is the full
        # synchronized state, same as migration consumers already use.
        return self.state.serialize()

    def load_host_state_snapshot(self, host_id: int, data: bytes):
        restored = VMPartitionedState.deserialize(data)
        with self._lock:
            self.state = restored


def _vm_worker(host_id: int, in_queue, out_queue):
    while True:
        try:
            msg = in_queue.get(timeout=5)
        except Exception:
            break
        if msg is None:
            break
        cmd = msg[0]
        if cmd == "execute":
            inst = msg[1]
            state = VMPartitionedState.deserialize(msg[2])
            op = inst.get("op", "nop")
            if op in ("loadi", "add", "sub", "mul", "mov"):
                _vm_exec_registers(state, inst)
            elif op in ("load", "store"):
                _vm_exec_memory(state, inst)
            elif op in ("push", "pop", "call", "ret"):
                _vm_exec_stack(state, inst)
            # LA-408: the worker used to increment sync_counter on EVERY
            # instruction while serial mode increments it only at even
            # program counters, so the same program reported different
            # synchronization state depending on execution mode.  The
            # counter now advances in exactly one place -- the parent
            # driving loop, under the serial mode's own rule.
            out_queue.put(("result", state.serialize(), os.getpid()))


def _vm_exec_registers(state: VMPartitionedState, inst: Dict):
    op = inst.get("op", "nop")
    if op == "loadi":
        reg = inst.get("rd", "r0")
        val = inst.get("val", 0)
        state.registers[reg] = _machine_word(val)
    elif op == "add":
        rd = inst.get("rd", "r0")
        rs1 = inst.get("rs1", "r0")
        rs2 = inst.get("rs2", "r0")
        state.registers[rd] = _machine_word(state.registers.get(rs1, 0) + state.registers.get(rs2, 0))
    elif op == "sub":
        rd = inst.get("rd", "r0")
        rs1 = inst.get("rs1", "r0")
        rs2 = inst.get("rs2", "r0")
        state.registers[rd] = _machine_word(state.registers.get(rs1, 0) - state.registers.get(rs2, 0))
    elif op == "mul":
        rd = inst.get("rd", "r0")
        rs1 = inst.get("rs1", "r0")
        rs2 = inst.get("rs2", "r0")
        state.registers[rd] = _machine_word(state.registers.get(rs1, 0) * state.registers.get(rs2, 0))
    elif op == "mov":
        rd = inst.get("rd", "r0")
        rs = inst.get("rs", "r0")
        state.registers[rd] = _machine_word(state.registers.get(rs, 0))


def _vm_exec_memory(state: VMPartitionedState, inst: Dict):
    op = inst.get("op", "nop")
    if op == "load":
        addr = inst.get("addr", 0)
        reg = inst.get("rd", "r0")
        # LA-407: same strict full-word bound as the in-process executor.
        if 0 <= addr and addr + 4 <= len(state.memory):
            val = int.from_bytes(state.memory[addr:addr+4], "little", signed=True)
            state.registers[reg] = _machine_word(val)
    elif op == "store":
        addr = inst.get("addr", 0)
        reg = inst.get("rs", "r0")
        if 0 <= addr + 4 <= len(state.memory):
            val = state.registers.get(reg, 0)
            state.memory[addr:addr+4] = (((val + (1 << 31)) % (1 << 32)) - (1 << 31)).to_bytes(4, "little", signed=True)


def _vm_exec_stack(state: VMPartitionedState, inst: Dict):
    op = inst.get("op", "nop")
    if op == "push":
        reg = inst.get("rs", "r0")
        state.stack.append(state.registers.get(reg, 0))
    elif op == "pop":
        reg = inst.get("rd", "r0")
        if state.stack:
            state.registers[reg] = _machine_word(state.stack.pop())
    elif op == "call":
        addr = inst.get("addr", 0)
        state.stack.append(state.program_counter + 1)
        state.program_counter = addr
    elif op == "ret":
        if state.stack:
            state.program_counter = state.stack.pop()
