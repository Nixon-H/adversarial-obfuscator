"""LA-378/379/380 regression pins: the deobfuscation simulator must
recognize MBA across instructions, remove dead blocks as regions without
corrupting surviving terminators, and never count regressions as success."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.deobfuscation_agent import (  # noqa: E402
    DeobfuscationAgent, _count_mba_cross_instruction)


def _agent():
    return DeobfuscationAgent({})


# ---- LA-378 ----

def test_split_mba_detected_cross_instruction():
    ir = ("define i32 @f(i32 %a, i32 %b) {\n"
          "entry:\n"
          "  %x1 = xor i32 %a, %b\n"
          "  %x2 = and i32 %a, %b\n"
          "  %x3 = shl i32 %x2, 1\n"
          "  %x4 = add i32 %x1, %x3\n"
          "  ret i32 %x4\n"
          "}\n")
    assert _count_mba_cross_instruction(ir) >= 1


def test_plain_arithmetic_not_flagged():
    ir = ("define i32 @g(i32 %a, i32 %b) {\n"
          "entry:\n"
          "  %y1 = add i32 %a, %b\n"
          "  %y2 = mul i32 %y1, 3\n"
          "  ret i32 %y2\n"
          "}\n")
    assert _count_mba_cross_instruction(ir) == 0


def test_analyze_ir_counts_split_mba(tmp_path):
    ir = ("define i32 @f(i32 %a, i32 %b) {\n"
          "entry:\n"
          "  %x1 = xor i32 %a, %b\n"
          "  %x2 = and i32 %a, %b\n"
          "  %x3 = shl i32 %x2, 1\n"
          "  %x4 = add i32 %x1, %x3\n"
          "  ret i32 %x4\n"
          "}\n")
    p = tmp_path / "in.ll"
    p.write_text(ir)
    report = _agent().analyze_obfuscated_ir(str(p))
    assert report.mba_patterns_detectable >= 1


# ---- LA-379 ----

def test_dead_block_region_removed_whole(tmp_path):
    # a truly dead block: nothing branches into it
    ir2 = ("define i32 @f(i32 %a) {\n"
           "entry:\n"
           "  %live = add i32 %a, 1\n"
           "  ret i32 %live\n"
           "dead_x:\n"
           "  %d1 = add i32 3, 4\n"
           "  %d2 = xor i32 %d1, 9\n"
           "  ret i32 %d2\n"
           "}\n")
    p = tmp_path / "in.ll"
    p.write_text(ir2)
    success, cleaned = _agent().simulate_deobfuscation(str(p))
    assert "dead_x" not in cleaned
    assert "%d1" not in cleaned and "%d2" not in cleaned
    # the surviving block's return terminator is intact
    assert "ret i32 %live" in cleaned


def test_live_branch_into_named_block_keeps_it(tmp_path):
    """A live edge into a dead-NAMED block means the name lied — removing
    it would corrupt real control flow."""
    ir = ("define i32 @f(i32 %a) {\n"
          "entry:\n"
          "  %live = add i32 %a, 1\n"
          "  br label %dead_x\n"
          "dead_x:\n"
          "  %d1 = add i32 3, 4\n"
          "  ret i32 %d1\n"
          "}\n")
    p = tmp_path / "in.ll"
    p.write_text(ir)
    success, cleaned = _agent().simulate_deobfuscation(str(p))
    assert "dead_x" in cleaned  # kept: it is reachable


def test_surviving_terminators_never_dropped(tmp_path):
    ir = ("define i32 @f(i32 %a) {\n"
          "entry:\n"
          "  %live = add i32 %a, 1\n"
          "  br label %more\n"
          "more:\n"
          "  ret i32 %live\n"
          "junk_0:\n"
          "  %j = add i32 5, 5\n"
          "  ret i32 %j\n"
          "}\n")
    p = tmp_path / "in.ll"
    p.write_text(ir)
    success, cleaned = _agent().simulate_deobfuscation(str(p))
    assert "br label %more" in cleaned
    assert "ret i32 %live" in cleaned
    assert "junk_0" not in cleaned


# ---- LA-380 ----

def test_regression_is_not_success(tmp_path):
    """If cleaning INCREASES the operation count the outcome is a
    regression — never success."""
    # constant-folding rewrite turns `add i32 3, 4` into `add i32 7, 0`
    # (same count); input with no foldable constants and only dead code
    # produces reduction >= 0. A pure negative-reduction shape is when
    # the foldable constants are ABSENT and nothing is removed: reduction
    # == 0.0, which must not count as success either.
    ir = ("define i32 @f(i32 %a) {\n"
          "entry:\n"
          "  %x = add i32 %a, 1\n"
          "  ret i32 %x\n"
          "}\n")
    p = tmp_path / "in.ll"
    p.write_text(ir)
    success, cleaned = _agent().simulate_deobfuscation(str(p))
    assert success is False, "zero reduction counted as success"


def test_real_reduction_is_success(tmp_path):
    ir = ("define i32 @f(i32 %a) {\n"
          "entry:\n"
          "  %x = add i32 3, 4\n"
          "  %y = xor i32 %a, 1\n"
          "  ret i32 %y\n"
          "dead_q:\n"
          "  %d = add i32 8, 8\n"
          "  ret i32 %d\n"
          "}\n")
    p = tmp_path / "in.ll"
    p.write_text(ir)
    success, cleaned = _agent().simulate_deobfuscation(str(p))
    assert success is True
    assert "dead_q" not in cleaned


def test_no_negative_reduction_success_in_source():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "deobfuscation_agent.py")).read()
    # the success expression itself must not admit negative reductions
    assert "success = reduction > 0.1 or reduction < 0" not in src
    assert "success = reduction > 0.1\n" in src
