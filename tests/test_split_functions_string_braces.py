"""Regression pin: _split_functions must not count braces inside string
constants or comments as function structure.

Before the fix, a constant like c"}\\00" decremented the brace depth and
truncated the function body mid-parse.  The trailing blocks fell out of
the function's block list while branch references to them survived,
producing modules where a conditional branch targets blocks no function
defines (the bb63/bb64 corrupt-module failure in the watermark lane).
"""
import re

from llvmgen.passes import _split_functions, apply_all


def _module_with_brace_strings():
    # Two functions: the first carries string constants with raw braces —
    # including a lone closing brace — and trailing blocks that a branch
    # references.  The shapes mirror the corrupt watermark-lane module:
    # forward references to the last blocks of the function.
    return '''define i32 @carrier(i32 %a) {
entry:
  %fmt1 = alloca ptr, align 8
  %fmt2 = alloca ptr, align 8
  store ptr c"{\\22status\\22:\\22ok\\22}\\00", ptr %fmt2, align 8
  %c = icmp sgt i32 %a, 86
  br i1 %c, label %bb_tail_a, label %bb_tail_b
bb_mid:
  store ptr c"}\\00", ptr %fmt1, align 8
  store ptr c"{\\00", ptr %fmt1, align 8
  ret i32 0
bb_tail_a:
  ret i32 1
bb_tail_b:
  ret i32 2
}

define i32 @second(i32 %x) {
entry:
  ret i32 %x
}
'''


def test_split_functions_preserves_trailing_blocks():
    header, functions = _split_functions(_module_with_brace_strings())
    assert len(functions) == 2, f"expected 2 functions, got {len(functions)}"
    carrier = functions[0]
    body = "\n".join(carrier[2])
    for label in ("bb_mid:", "bb_tail_a:", "bb_tail_b:"):
        assert label in body, f"{label} lost from carrier body — string braces counted as structure"


def test_pass_chain_emits_no_orphaned_branch_targets():
    llvm = _module_with_brace_strings()
    out = apply_all(llvm, ["bcf", "fla", "sub", "replay", "speculative"])
    for func in re.split(r"\ndefine ", out)[1:]:
        end = func.find("\n}")
        body = func[:end] if end > 0 else func
        defined = set(re.findall(r"^([A-Za-z0-9_.$]+):", body, re.M))
        refs = set(re.findall(r"label\s+%?([A-Za-z0-9_.$]+)", body))
        for m in re.finditer(r"\[\s*[^,\]]+?\s*,\s*%([A-Za-z0-9_.$]+)\s*\]", body):
            refs.add(m.group(1))
        missing = refs - defined
        assert not missing, f"orphaned branch targets after pass chain: {sorted(missing)[:4]}"


def test_comment_braces_are_not_structure():
    # semicolon comments may also carry braces; they end at newline.
    llvm = '''define i32 @cmt(i32 %a) {
entry:
  %x = add i32 %a, 1 ; a comment with } and { braces
  br i1 true, label %tail, label %tail
tail:
  ret i32 %x
}
'''
    header, functions = _split_functions(llvm)
    assert len(functions) == 1
    body = "\n".join(functions[0][2])
    assert "tail:" in body, "comment braces truncated the function body"
