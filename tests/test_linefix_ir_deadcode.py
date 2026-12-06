"""LA-377 regression pins: dead-code analysis must be CFG reachability,
not a count of ordinary branch terminators."""
import sys

sys.path.insert(0, ".")
from scripts.deobfuscation_agent import DeobfuscationAgent, _count_unreachable_blocks

IR_ONE_DEAD = """define i32 @f(i32 %x) {
entry:
  %c = icmp eq i32 %x, 0
  br i1 %c, label %then, label %else
then:
  br label %merge
else:
  br label %merge
merge:
  ret i32 %x
dead_block:
  br label %merge
}
"""


def test_one_dead_block_counts_one_not_three():
    # The audit reproduction: the old heuristic counted 3 for this IR.
    assert _count_unreachable_blocks(IR_ONE_DEAD) == 1


def test_well_formed_ir_counts_zero():
    clean = IR_ONE_DEAD.replace("dead_block:\n  br label %merge\n", "")
    assert _count_unreachable_blocks(clean) == 0


def test_multiple_dead_blocks_counted():
    ir = IR_ONE_DEAD.replace(
        "dead_block:\n  br label %merge\n",
        "dead_a:\n  br label %merge\ndead_b:\n  ret i32 0\n",
    )
    assert _count_unreachable_blocks(ir) == 2


def test_reachable_block_not_counted():
    ir = IR_ONE_DEAD.replace("dead_block:\n  br label %merge\n", "extra:\n  br label %merge\n")
    ir = ir.replace("br label %merge\nelse", "br label %extra\nelse")
    assert _count_unreachable_blocks(ir) == 0


def test_end_to_end_report_uses_reachability(tmp_path):
    p = tmp_path / "test.ll"
    p.write_text(IR_ONE_DEAD)
    report = DeobfuscationAgent({}).analyze_obfuscated_ir(str(p))
    assert report.dead_code_blocks == 1
