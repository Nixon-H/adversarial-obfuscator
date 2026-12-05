"""LA-057 regression pins: instructions in an implicit entry block (before
the first label) must survive pass block splitting."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_implicit_entry_instructions_preserved():
    from llvmgen.passes import _get_blocks
    lines = [
        "  %a = add i32 1, 2",
        "  br label %next",
        "next:",
        "  ret i32 %a",
    ]
    blocks = _get_blocks(lines)
    assert blocks[0]["name"] == "entry"
    assert any("%a = add" in ln for ln in blocks[0]["lines"])


def test_explicit_entry_label_continues_implicit_block():
    """Implicit instructions followed by an explicit `entry:` label form
    ONE block — not two colliding entry blocks."""
    from llvmgen.passes import _get_blocks
    lines = [
        "  %a = add i32 1, 2",
        "entry:",
        "  br label %next",
        "next:",
        "  ret i32 %a",
    ]
    blocks = _get_blocks(lines)
    entry_blocks = [b for b in blocks if b["name"] == "entry"]
    assert len(entry_blocks) == 1, f"duplicate entry blocks: {len(entry_blocks)}"
    assert any("%a = add" in ln for ln in entry_blocks[0]["lines"])
    assert any("br label" in ln for ln in entry_blocks[0]["lines"])


def test_labeled_functions_unaffected():
    from llvmgen.passes import _get_blocks
    lines = [
        "entry:",
        "  %a = add i32 1, 2",
        "next:",
        "  ret i32 %a",
    ]
    blocks = _get_blocks(lines)
    assert [b["name"] for b in blocks] == ["entry", "next"]


def test_round_trip_through_join():
    from llvmgen.passes import _get_blocks, _join_blocks
    lines = [
        "  %a = add i32 1, 2",
        "  br label %next",
        "next:",
        "  ret i32 %a",
    ]
    out = _join_blocks(_get_blocks(lines))
    assert any("%a = add" in ln for ln in out)
    assert any("ret i32 %a" in ln for ln in out)
