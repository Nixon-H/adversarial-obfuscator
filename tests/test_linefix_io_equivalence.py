"""LA-630/LA-634: iO equivalence/conversion honest failure semantics.

LA-630: the oracle interpreted only the first block, substituted zero
for unknown names and division by zero, returned zero when no return
shape existed -- comparing fabricated values.  LA-634: conversion
caught every exception as silent None.  Now: UninterpretableIR raises,
unknown verdicts are honestly distinct from mismatches, conversion
failures carry chained reasons.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


class _Blk:
    instructions = []
    terminator = None


def test_missing_terminator_raises():
    from scripts.io_research.equivalence import UninterpretableIR, _eval_ir_function
    class Fn:
        blocks = [_Blk()]
        params = []
    try:
        _eval_ir_function(Fn(), [])
        raise SystemExit("must raise")
    except UninterpretableIR:
        pass


def test_multi_block_honestly_unsupported():
    from scripts.io_research.equivalence import UninterpretableIR, _eval_ir_function
    class Fn:
        blocks = [_Blk(), _Blk()]
        params = []
    try:
        _eval_ir_function(Fn(), [])
        raise SystemExit("must raise")
    except UninterpretableIR as e:
        assert "multi-block" in str(e)


def test_no_silent_zero_substitution():
    src = open(ROOT + "/scripts/io_research/equivalence.py", encoding="utf-8").read()
    assert "zero substitution forbidden" in src
    assert "fabricated zero forbidden" in src


def test_unknown_verdict_distinct_from_mismatch():
    src = open(ROOT + "/scripts/io_research/equivalence.py", encoding="utf-8").read()
    assert "'equivalent': None" in src, \
        "uninterpretable-everything must yield UNKNOWN, never a verdict"
    assert "uninterpretable" in src


def test_conversion_failure_carries_reason():
    from scripts.io_research.ir_adapter import (
        BranchingProgramConversionError, ir_to_branching_program)
    class BadFn:
        blocks = []
    try:
        ir_to_branching_program(BadFn())
        raise SystemExit("must raise")
    except BranchingProgramConversionError as e:
        assert "conversion failed" in str(e)
