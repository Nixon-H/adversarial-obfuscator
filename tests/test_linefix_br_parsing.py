"""LA-053 regression pins: the ordinary `br label %target` spelling must
parse — it used to fall through and the branch was silently dropped."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

IR_LABEL = '''module @t
  func @f() -> i32 {
    entry:
      br label %done
    done:
      ret i32 1
  }
'''

IR_BARE = '''module @t
  func @f() -> i32 {
    entry:
      br %done
    done:
      ret i32 1
  }
'''


def test_br_label_spelling_parses():
    from llvmgen.lower import lower_ir_to_llvm
    out = lower_ir_to_llvm(IR_LABEL)
    assert any("br" in ln and "done" in ln for ln in out.splitlines()), \
        "unconditional br label dropped — control flow corrupted"


def test_br_bare_spelling_still_parses():
    from llvmgen.lower import lower_ir_to_llvm
    out = lower_ir_to_llvm(IR_BARE)
    assert any("br" in ln and "done" in ln for ln in out.splitlines())


def test_conditional_br_unaffected():
    from llvmgen.lower import lower_ir_to_llvm
    ir = '''module @t
  func @f() -> i32 {
    entry:
      br i1 1, label %aa, label %bb
    aa:
      ret i32 1
    bb:
      ret i32 2
  }
'''
    out = lower_ir_to_llvm(ir)
    assert any("br i1" in ln for ln in out.splitlines())
