"""LA-050 regression pins: string literals in phi incoming values must be
rejected loudly — never silently substituted with zero/null."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest


def _phi_instr(value):
    return {
        "opcode": "phi", "type": "i32",
        "incoming": [{"value": value, "label": "bb0"},
                     {"value": "%x", "label": "bb1"}],
        "result": "%r",
    }


def test_string_phi_input_fails_closed():
    """The pre-fix behavior substituted 0 for the string — control-flow-
    dependent string values silently became integer zero."""
    from llvmgen.lower import _emit_instruction
    with pytest.raises(ValueError, match="string literal"):
        _emit_instruction(_phi_instr('"none"'))


def test_string_phi_never_emits_zero_substitution():
    """Regression-proof: even if rejection logic changes, the emission must
    never contain the [0, ...] substitution pattern for a string input."""
    from llvmgen.lower import _emit_instruction
    try:
        out = _emit_instruction(_phi_instr('"enterprise"'))
    except ValueError:
        return  # loud failure is the correct behavior
    pytest.fail(f"string phi did not fail closed, emitted: {out.strip()[:60]}")


def test_integer_phi_unaffected():
    from llvmgen.lower import _emit_instruction
    out = _emit_instruction(_phi_instr("7"))
    assert "phi i32" in out and "[7, %bb0]" in out


def test_ssa_value_phi_unaffected():
    from llvmgen.lower import _emit_instruction
    out = _emit_instruction(_phi_instr("%a"))
    assert "[%a, %bb0]" in out
