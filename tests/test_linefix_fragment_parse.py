"""LA-551 regression pins: strict encoding parse validation."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.fragment.fragment_compiler import FragmentAnalyzer


def test_la551_valid_stream_positive_control():
    a = FragmentAnalyzer(3, 8)
    frags = a.analyze(bytes([0] * 10))
    assert len(frags) >= 1


def test_la551_undefined_opcode_refused():
    a = FragmentAnalyzer(3, 8)
    with pytest.raises(ValueError):
        a.analyze(bytes([0, 99, 0, 0, 0, 0, 0, 0, 0, 0]))


def test_la551_trailing_partial_instruction_refused():
    a = FragmentAnalyzer(3, 8)
    # opcode 1 has length 3; only 2 bytes remain -- the parse cannot
    # consume the stream exactly, so fragmentation must refuse rather
    # than split inside the truncated instruction
    with pytest.raises(ValueError):
        a.analyze(bytes([0] * 7 + [1, 0]))


def test_la551_no_invented_default_length():
    a = FragmentAnalyzer(3, 8)
    assert a._instruction_length(bytes([200]), 0) == 0, \
        "undefined opcodes must be un-decodable, not length-invented"
    assert a._instruction_length(bytes([1]), 0) == 3, \
        "defined opcodes keep their encoded length"
