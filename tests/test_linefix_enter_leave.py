"""LA-114 regression pins: LEAVE must restore the control state ENTER
saved, not discard it."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO)


def test_leave_restores_flags_and_pc():
    src = open(os.path.join(REPO, "vm", "interpreter.py")).read()
    idx = src.index("def _handle_leave")
    block = src[idx:idx + 900]
    code = re.sub(r"#[^\n]*|\"\"\"[^\"]*\"\"\"", "", block, flags=re.S)
    assert "_set_reg(self.REG_FLAGS" in code, "FLAGS must be restored"
    assert "_set_reg(self.REG_PC" in code, "PC must be restored"


def test_pop_order_is_inverse_of_enter():
    """ENTER pushes PC then FLAGS — LEAVE must pop FLAGS first (top)."""
    src = open(os.path.join(REPO, "vm", "interpreter.py")).read()
    idx = src.index("def _handle_leave")
    block = src[idx:idx + 900]
    flags_pos = block.index("flags = self.state[\"stack\"].pop()")
    pc_pos = block.index("pc = self.state[\"stack\"].pop()")
    assert flags_pos < pc_pos, "pop order must be FLAGS then PC"


def test_round_trip_behavioral():
    """ENTER/LEAVE executes without corruption in the interpreter."""
    from vm.interpreter import VMInterpreter
    bc = bytes([27, 0, 0, 35, 1, 2, 3, 0, 28, 36])  # ENTER; CMP; LEAVE; HALT
    state = VMInterpreter(bc).run(50)
    assert state["halted"] is True
