"""LA-052 regression pins: slots receiving pointer-typed stores must be
pointer-sized and pointer-loaded — never i32 slots with pointer writes."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

IR = '''module @t
  func @f() -> ptr {
    entry:
      %0 = alloca i32
      store ptr "hello", ptr %0
      %2 = load i32, ptr %0
      ret ptr %2
  }
'''


def test_string_store_slot_promoted_to_ptr():
    """The pre-fix lowering emitted `alloca i32` + `store ptr` — an 8-byte
    write into a 4-byte slot corrupting adjacent stack."""
    from llvmgen.lower import lower_ir_to_llvm
    out = lower_ir_to_llvm(IR)
    assert "alloca ptr" in out
    assert "store ptr" in out
    assert "load ptr" in out


def test_no_narrow_slot_with_pointer_store():
    from llvmgen.lower import lower_ir_to_llvm
    out = lower_ir_to_llvm(IR)
    body = out.split("define", 1)[-1]
    # an i32 alloca must never coexist with a ptr store into the same slot
    lines = body.splitlines()
    alloca_i32_slots = set()
    for ln in lines:
        ln = ln.strip()
        if "= alloca i32" in ln:
            alloca_i32_slots.add(ln.split("=")[0].strip())
    for ln in lines:
        ln = ln.strip()
        if ln.startswith("store ptr"):
            slot = ln.rsplit("ptr ", 1)[-1].rstrip(",")
            assert slot not in alloca_i32_slots or slot not in ln, ln


def test_pure_i32_slots_unaffected():
    """Slots that never receive pointer stores keep their i32 type."""
    from llvmgen.lower import lower_ir_to_llvm
    ir = '''module @t
  func @g() -> i32 {
    entry:
      %0 = alloca i32
      store i32 7, ptr %0
      %2 = load i32, ptr %0
      ret i32 %2
  }
'''
    out = lower_ir_to_llvm(ir)
    assert "alloca i32" in out
    assert "load i32" in out
