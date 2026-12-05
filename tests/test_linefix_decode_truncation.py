"""LA-103 regression pins: instruction decoding must fail closed on
truncated or malformed operand data, never clamp-and-decode."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO)


def test_no_clamping_in_fixed_mode():
    src = open(os.path.join(REPO, "vm", "ephemeral_isa.py")).read()
    code = re.sub(r"#[^\n]*", "", src)
    decode_idx = code.index("def decode_instruction_length")
    idx = code.index('if encoding_mode == "fixed":', decode_idx)
    block = code[idx:idx + 800]
    assert "min(end, len(bytecode))" not in block, "clamping is the original defect"
    assert "raise ValueError" in block


def test_no_clamping_in_variable_mode():
    src = open(os.path.join(REPO, "vm", "ephemeral_isa.py")).read()
    code = re.sub(r"#[^\n]*", "", src)
    decode_idx = code.index("def decode_instruction_length")
    idx = code.index('elif encoding_mode == "variable":', decode_idx)
    block = code[idx:idx + 1100]
    assert "cap_end" not in block
    assert "raise ValueError" in block


def test_truncation_behavioral():
    from vm.ephemeral_isa import encode_instruction, decode_instruction_length, OPCODE_OPERAND_BYTES
    op = next(o for o, n in OPCODE_OPERAND_BYTES.items() if n == 2)
    enc = encode_instruction(op, b"\x11\x22", "fixed")
    consumed, operands = decode_instruction_length(enc, 0, "fixed", op)
    assert operands == b"\x11\x22"  # valid input unaffected
    for mode in ("fixed", "variable", "field_shuffle"):
        enc2 = encode_instruction(op, b"\x11\x22", mode)
        try:
            decode_instruction_length(enc2[:2], 0, mode, op)
            raise AssertionError(f"{mode} truncation accepted")
        except ValueError:
            pass


def test_unknown_mode_fails_closed():
    from vm.ephemeral_isa import decode_instruction_length
    try:
        decode_instruction_length(b"\x00\x00\x00", 0, "bogus", 0)
        raise AssertionError("unknown mode accepted")
    except ValueError:
        pass
