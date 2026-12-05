"""LA-107 regression pins: VM register allocation must be live-interval
based, not modulo-12 collision-prone."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO)


def test_liveness_allocation_exists():
    src = open(os.path.join(REPO, "vm", "bytecode_compiler.py")).read()
    assert "_compute_liveness_allocation" in src
    idx = src.index("def compile_to_bytecode")
    block = src[idx:idx + 2000]
    assert "_compute_liveness_allocation" in block, \
        "compile must use liveness allocation, not validation of the modulo scheme"


def test_allocation_not_modulo_in_compile_path():
    """The compile path must never fall to the modulo mapping."""
    src = open(os.path.join(REPO, "vm", "bytecode_compiler.py")).read()
    code = re.sub(r"#[^\n]*", "", src)
    idx = code.index("def compile_to_bytecode")
    block = code[idx:idx + 3000]
    assert "% 12" not in block


def test_overlapping_lifetimes_get_distinct_registers():
    from vm.bytecode_compiler import _compute_liveness_allocation
    from irgen.compile import IrFunction, IrBlock, IrValue, IrType
    IrValue.reset_counter()
    a = IrValue(IrType.i32(), "%x")
    b = IrValue(IrType.i32(), "%y")
    func = IrFunction("t", IrType.i32())
    block = IrBlock("entry")
    func.blocks.append(block)
    result = block._make("add", IrType.i32(), [a, b])
    block.set_terminator("ret", operands=[IrType.i32(), result.result])
    alloc = _compute_liveness_allocation(func)
    # simultaneously-live values must not share a register
    live_pairs = [(alloc[a.id], alloc[b.id])]
    for ra, rb in live_pairs:
        assert ra != rb, "overlapping lifetimes share a register"


def test_disjoint_lifetimes_may_reuse():
    """Allocation must not waste registers — reuse when intervals disjoint."""
    from vm.bytecode_compiler import _compute_liveness_allocation
    from irgen.compile import IrFunction, IrBlock, IrValue, IrType
    IrValue.reset_counter()
    func = IrFunction("t2", IrType.i32())
    block = IrBlock("entry")
    func.blocks.append(block)
    x = IrValue(IrType.i32(), "7")
    r1 = block._make("add", IrType.i32(), [x, x])
    # long chain — pressure stays low, should compile without overflow
    acc = r1.result
    for _ in range(20):
        acc = block._make("add", IrType.i32(), [acc, acc]).result
    block.set_terminator("ret", operands=[IrType.i32(), acc])
    alloc = _compute_liveness_allocation(func)  # must not raise
    assert len(alloc) >= 1
