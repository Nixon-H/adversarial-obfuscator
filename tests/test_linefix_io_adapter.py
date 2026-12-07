"""LA-635/636 regression pins: adapter semantic honesty."""
import sys

sys.path.insert(0, ".")
from scripts.io_research.ir_adapter import is_io_compatible


class _T:
    kind = "i32"


class _Inst:
    def __init__(self, opcode, **kw):
        self.opcode = opcode
        self.operands = kw.get("operands", [])
        self.result = kw.get("result")
        self.func_name = kw.get("func_name", "")


class _Block:
    def __init__(self, insts):
        self.instructions = insts
        self.terminator = None


class _Fn:
    def __init__(self, blocks, params):
        self.blocks = blocks
        self.params = params


class _N:
    def __init__(self, name):
        self.name = name


_PARAMS = [("%p0", _T())]


def test_la635_phi_rejected():
    fn = _Fn([_Block([_Inst("phi", operands=[], result=_N("%p"))])], _PARAMS)
    ok, reason = is_io_compatible(fn)
    assert not ok and "no matrix semantics" in reason


def test_la635_call_rejected():
    fn = _Fn([_Block([_Inst("call", func_name="__builtin_print", result=_N("%c"))])], _PARAMS)
    ok, _reason = is_io_compatible(fn)
    assert not ok


def test_la635_pure_arithmetic_still_compatible():
    add = _Inst("add", operands=[_N("%p0"), _N("%p0")], result=_N("%r0"))
    fn = _Fn([_Block([add])], _PARAMS)
    ok, _reason = is_io_compatible(fn)
    assert ok, "LA-635 must not break arithmetic conversion"


def test_la636_no_silent_index_fallback():
    src = open("scripts/io_research/ir_adapter.py").read()
    body = src[src.index("def _build_bp"):]
    assert "state_dim - 1" not in body or "unresolvable" in body
    assert "raise BranchingProgramConversionError" in body


def test_la636_no_default_output_zero():
    src = open("scripts/io_research/ir_adapter.py").read()
    body = src[src.index("def _build_bp"):]
    assert "output_index = 0" not in body, "silent index-0 output must be gone"
    assert "cannot fabricate output index 0" in body
