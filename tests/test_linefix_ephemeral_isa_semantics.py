"""LA-1610/LA-1611: ephemeral-ISA diversity and semantics are universal.

The pre-fix tests accepted a nonempty diversity sample or returned after the
first passing seed.  These pins require real diversity and require every
sampled ISA instance to halt with the source computation's result.
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from test_vm_ephemeral_isa import (  # noqa: E402
    _build_semantic_test_bc,
    make_add_bytecode,
    make_jmp_bytecode,
    make_mov_bytecode,
)
from vm.ephemeral_isa import (  # noqa: E402
    DISPATCH_MODES,
    ENCODING_MODES,
    select_dispatch_mode,
    select_encoding_mode,
)
from vm.interpreter import (  # noqa: E402
    ENCODING_FIELD_SHUFFLE,
    ENCODING_VARIABLE,
    VMInterpreter,
)


def _seed(idx):
    return hashlib.sha256(f"seed{idx}".encode()).digest()


def test_mode_selection_actually_spans_every_mode():
    dispatch = {select_dispatch_mode(_seed(i), 0) for i in range(10)}
    encoding = {select_encoding_mode(_seed(60 + i), 0) for i in range(10)}
    assert dispatch == set(DISPATCH_MODES)
    assert encoding == set(ENCODING_MODES)


def test_instance_diversity_is_not_a_nonempty_set_tautology():
    dispatch = set()
    encoding = set()
    for i in range(10):
        vm = VMInterpreter(b"", dynamic_isa=True,
                           entropy_seed=_seed(500 + i))
        dispatch.add(vm.dispatch_mode)
    for i in range(10):
        vm = VMInterpreter(b"", dynamic_isa=True,
                           entropy_seed=_seed(400 + i))
        encoding.add(vm.encoding_mode)
    assert len(dispatch) > 1
    assert len(encoding) > 1


def test_every_add_instance_preserves_semantics():
    failures = []
    for i in range(20):
        seed = _seed(600 + i)
        template = VMInterpreter(b"", dynamic_isa=True, entropy_seed=seed)
        bc = _build_semantic_test_bc(template)
        vm = VMInterpreter(bc, dynamic_isa=True, entropy_seed=seed)
        state = vm.run(max_steps=100)
        if not state["halted"] or state["regs"][0] != 30:
            failures.append((i, state["regs"][0], state["halted"]))
    assert failures == []


def test_every_cross_instance_result_is_the_same():
    failures = []
    for i in range(15):
        seed = _seed(1700 + i)
        template = VMInterpreter(b"", dynamic_isa=True, entropy_seed=seed)
        bc = (make_mov_bytecode(template, 0, 42)
              + make_mov_bytecode(template, 1, 58)
              + make_add_bytecode(template, 0, 1)
              + make_jmp_bytecode(template, 99))
        vm = VMInterpreter(bc, dynamic_isa=True, entropy_seed=seed)
        state = vm.run(max_steps=100)
        if (not state["halted"] or state["regs"][0] != 100
                or state["regs"][1] != 58):
            failures.append((i, state["regs"][0], state["regs"][1],
                             state["halted"]))
    assert failures == []


def test_every_matching_encoding_instance_executes_correctly():
    for wanted, base in ((ENCODING_FIELD_SHUFFLE, 1500),
                         (ENCODING_VARIABLE, 1600)):
        matching = 0
        failures = []
        for i in range(30):
            seed = _seed(base + i)
            template = VMInterpreter(b"", dynamic_isa=True,
                                     entropy_seed=seed)
            if template.encoding_mode != wanted:
                continue
            matching += 1
            bc = (make_mov_bytecode(template, 0, 7)
                  + make_mov_bytecode(template, 1, 3)
                  + make_add_bytecode(template, 0, 1)
                  + make_jmp_bytecode(template, 99))
            vm = VMInterpreter(bc, dynamic_isa=True, entropy_seed=seed)
            state = vm.run(max_steps=100)
            if not state["halted"] or state["regs"][0] != 10:
                failures.append((i, state["regs"][0], state["halted"]))
        assert matching > 0
        assert failures == []
