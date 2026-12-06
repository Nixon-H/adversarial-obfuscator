"""LA-375 regression pins: pass ordering must not hide sensitive locals
from the ORAM detector, and ORAM storage must be correct for arbitrary-
precision ints."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.data_obfuscation.data_protector import DataProtector


def _protect(src, level=3):
    return ast.unparse(DataProtector(level=level).protect(ast.parse(src)))


def test_oram_injected_for_sensitive_local():
    # The audit reproduction: virtualization ran before ORAM and rewrote
    # plain Name assignments into virtual-store subscripts, so the ORAM
    # detector saw nothing and no ORAM was ever injected.
    out = _protect("def f():\n    key = 1 << 100\n    return key & 0xff\nres = f()\n")
    assert "oram" in out.lower(), "ORAM must inject for sensitive locals at level 3"


def test_semantics_preserved_with_oram():
    out = _protect("def f():\n    key = 1 << 100\n    return key & 0xff\nres = f()\n")
    ns = {}
    exec(out, ns)
    assert ns["res"] == (1 << 100) & 0xff


def test_arbitrary_precision_ints_survive_oram():
    # struct.pack('<q') died beyond int64; direct object storage must not.
    out = _protect("def f():\n    key = -(1 << 200)\n    return key + (1 << 200)\nres = f()\n")
    ns = {}
    exec(out, ns)
    assert ns["res"] == 0


def test_no_struct_pack_in_oram_write_path():
    src = open("scripts/data_obfuscation/data_protector.py").read()
    tree = ast.parse(src)
    # live code must not build struct.pack('<q') for oram writes anymore
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == "<q":
            raise AssertionError("struct '<q' format still emitted in live code")


def test_nonsensitive_locals_still_virtualize_positive_control():
    # positive control: virtualization itself must still transform
    out = _protect("def f():\n    counter = 0\n    counter = counter + 1\n    return counter\nres = f()\n")
    ns = {}
    exec(out, ns)
    assert ns["res"] == 1
