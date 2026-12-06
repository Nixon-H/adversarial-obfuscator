"""Regression pins for irgen/class_specializer.py -- LA-011: register
permutation and operand reassociation must fire on real Nixon IR
instructions (SSA names in result/operands), not only on the integer
dst/src1/src2 attribute shape real instructions never carry."""

from irgen.compile import compile_py_to_ir
from irgen import class_specializer as cs

SRC = "def f(a, b):\n    x = a + b\n    y = x * a\n    return x + y\n"


def _arith_insts():
    mod = compile_py_to_ir(SRC, "f")
    fns = getattr(mod, "functions", None)
    fn = fns[0] if isinstance(fns, (list, tuple)) else list(fns.values())[0]
    insts = [i for b in fn.blocks for i in b.instructions]
    return [i for i in insts if getattr(i, "opcode", "") in ("add", "mul")]


def test_register_permutation_fires_on_real_ir_ssa_names():
    insts = _arith_insts()
    assert insts
    inst = insts[0]
    perm = list(range(16))
    perm[4], perm[5], perm[6] = 6, 4, 5
    before = (inst.result.name, [o.name for o in inst.operands])
    cs._remap_regs(inst, perm)
    after = (inst.result.name, [o.name for o in inst.operands])
    # the bijection must rename defs and uses alike
    assert after != before
    assert after == ("%5", ["%6", "%4"])


def test_operand_swap_fires_on_real_ir_operands_list():
    insts = _arith_insts()
    inst = insts[-1]
    before = [getattr(o, "name", None) for o in inst.operands]
    cs._swap_operands(inst)
    after = [getattr(o, "name", None) for o in inst.operands]
    assert len(before) >= 2
    assert after[0] == before[1] and after[1] == before[0]


def test_permutation_is_uniform_across_instructions():
    # SSA consistency: the same permutation applies to every instruction,
    # so a shared value index renames identically at its def and every use.
    insts = _arith_insts()
    perm = list(range(16))
    perm[4], perm[5], perm[6] = 6, 4, 5
    mapping = {}
    for inst in insts:
        names = [inst.result.name] + [getattr(o, "name", "") for o in inst.operands]
        cs._remap_regs(inst, perm)
        renamed = [inst.result.name] + [getattr(o, "name", "") for o in inst.operands]
        for old, new in zip(names, renamed):
            if old in mapping:
                assert mapping[old] == new, "inconsistent rename of %s" % old
            mapping[old] = new
