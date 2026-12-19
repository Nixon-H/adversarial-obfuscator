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
    # Rotate all sixteen registers so every SSA index in range is renamed:
    # the exact numbering of the compiler frontend is not the contract --
    # how many temporaries precede the first arithmetic op changes as the
    # compiler evolves, and a hardcoded register index goes stale without
    # the permutation logic changing at all (measured 2026-12-10).
    perm = [(i + 1) % 16 for i in range(16)]

    def expect(name):
        idx = int(name.lstrip("%"))
        return "%" + str(perm[idx]) if idx < len(perm) else name

    before = (inst.result.name, [o.name for o in inst.operands])
    cs._remap_regs(inst, perm)
    after = (inst.result.name, [o.name for o in inst.operands])
    # the bijection must rename defs and uses alike
    assert after != before
    assert after == (expect(before[0]), [expect(n) for n in before[1]])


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


def test_clone_failure_fails_closed_instead_of_aliasing():
    # LA-012 regression pin: when deepcopy cannot clone the function the
    # fallback must not produce a shallow wrapper aliasing the original
    # blocks -- mutations would corrupt the source and every sibling
    # variant.  The failure surfaces loudly instead.
    import pytest

    class Uncopyable:
        def __init__(self):
            self.name = "uc"
            self.blocks = [object()]
        def __deepcopy__(self, memo):
            raise TypeError("no copy")

    with pytest.raises(ValueError, match="deep-clone"):
        cs._clone_function(Uncopyable())

    # positive control: ordinary functions clone independently
    class Fn:
        def __init__(self):
            self.name = "ok"
            self.blocks = [[1, 2, 3]]
    clone = cs._clone_function(Fn())
    assert clone.blocks is not None
    fn2 = Fn()
    clone2 = cs._clone_function(fn2)
    clone2.blocks[0].append(4)
    assert fn2.blocks[0] == [1, 2, 3]
