"""LA-824/825: real-binary ROP gadget discovery correctness.

LA-824: the scanner covered the entire file including data sections,
mixed p_vaddr with file offsets, and a hand-written decoder mis-decoded
x86 (registers named r0-r7, broken ModRM).  LA-825: synthetic fallback
gadgets at invented addresses pretended to be binary-derived.
"""
import shutil
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_real_binary_capstone_decoded():
    from scripts.rop.rop_compiler import GadgetFinder
    binpath = shutil.which("true") or "/bin/true"
    f = GadgetFinder(binpath)
    cats = f.find_gadgets()
    gadgets = [g for v in cats.values() for g in v]
    assert gadgets, "real binary must yield gadgets"
    assert f.synthetic is False


def test_no_fake_register_names():
    from scripts.rop.rop_compiler import GadgetFinder
    binpath = shutil.which("true") or "/bin/true"
    f = GadgetFinder(binpath)
    f.find_gadgets()
    for g in f.all_gadgets[:200]:
        for insn in g.instructions:
            # r0-r7 are not x86-64 register names -- the hand-written
            # decoder's fabrication (LA-824)
            assert not insn.startswith(("pop r0", "pop r1 ", "mov r0")), \
                f"fake register decode survived: {insn}"


def test_scan_bounded_to_text_section():
    src = open(ROOT + "/scripts/rop/rop_compiler.py", encoding="utf-8").read()
    scan_fn = src[src.index("def _scan_binary"):src.index("def _find_text_segment")]
    assert "range(len(data))" not in scan_fn, \
        "scanning the whole file fabricates gadgets from data sections"


def test_synthetic_provenance_tagged():
    from scripts.rop.rop_compiler import GadgetFinder
    f = GadgetFinder()
    f.find_gadgets()
    assert f.synthetic is True, \
        "invented addresses must be distinguishable from binary-derived"


def test_positive_control_real_registers():
    """Genuine x86-64 mnemonics must appear in real scans."""
    from scripts.rop.rop_compiler import GadgetFinder
    binpath = shutil.which("true") or "/bin/true"
    f = GadgetFinder(binpath)
    f.find_gadgets()
    names = {i.split()[0] for g in f.all_gadgets[:200] for i in g.instructions}
    assert any(n in ("pop", "ret", "nop", "mov", "xor") for n in names)
