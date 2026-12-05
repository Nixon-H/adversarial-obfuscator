"""LA-116 regression pins: encrypted memory accesses must halt on
out-of-range addresses, consistent with plain LOAD/STORE."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO)


def test_enc_load_halts_out_of_range():
    src = open(os.path.join(REPO, "vm", "interpreter.py")).read()
    idx = src.index("def _handle_enc_load")
    end = src.index("def _handle_enc_store")
    block = re.sub(r"#[^\n]*", "", src[idx:end])
    assert 'self.state["halted"] = True' in block


def test_enc_store_halts_out_of_range():
    src = open(os.path.join(REPO, "vm", "interpreter.py")).read()
    idx = src.index("def _handle_enc_store")
    end = src.index("def _handle_enc_add")
    block = re.sub(r"#[^\n]*", "", src[idx:end])
    assert 'self.state["halted"] = True' in block


def test_violation_stops_execution_behavioral():
    """Witness test: execution must stop AT the violation — a following
    instruction's effects must never appear."""
    from vm.interpreter import VMInterpreter
    # MOV r1=0xFFFF; ADD r1+=r1 (131070 out of range); ENC_LOAD; MOV r5=77; HALT
    bc = bytes([14, 1, 0xFF, 0xFF, 1, 1, 1, 29, 0, 1, 2, 14, 5, 77, 0, 36])
    state = VMInterpreter(bc).run(40)
    assert state["regs"][5] == 0, "witness executed after violation"


def test_valid_access_unaffected_behavioral():
    from vm.interpreter import VMInterpreter
    bc = bytes([14, 1, 5, 0, 29, 0, 1, 2, 14, 5, 77, 0, 36])
    state = VMInterpreter(bc).run(40)
    assert state["regs"][5] == 77, "valid encrypted access regressed"
