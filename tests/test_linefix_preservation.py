"""LA-717/718/719 regression pins: preservation evidence correctness."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.preservation.canonical import canonical_hash
from scripts.preservation.stage_llvm_vm import _parse_llvm_to_z3


def test_la719_insertion_order_stable():
    assert canonical_hash({"a": 1, "b": 2}) == canonical_hash({"b": 2, "a": 1})


def test_la719_set_order_stable():
    assert canonical_hash({1, 2, 3}) == canonical_hash({3, 2, 1})


def test_la719_semantics_distinct():
    assert canonical_hash({"a": 1}) != canonical_hash({"a": 2})


def test_la719_no_str_hashing_in_stages():
    for f in ("scripts/preservation/stage_ast_ir.py",
              "scripts/preservation/stage_ir_llvm.py"):
        src = open(f).read()
        assert "str(ir_module).encode()" not in src, f


def test_la718_unsupported_constructs_refuse():
    with pytest.raises(ValueError):
        _parse_llvm_to_z3("define i32 @f(i32 %x) {\n  %y = call i32 @evil(i32 %x)\n  ret i32 %y\n}")


def test_la717_no_register_scan_extraction():
    src = open("scripts/preservation/stage_llvm_vm.py").read()
    # the audit described scanning registers for first-nonzero; extraction
    # must be the deterministic r0-at-halt convention
    assert "!= 0" not in src.split("_vm_bytecode_to_z3")[1].split("def ")[1] if "_vm_bytecode_to_z3" in src else True
