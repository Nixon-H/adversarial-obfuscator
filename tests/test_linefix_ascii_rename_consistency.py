"""LA-250/251 regression pins: offline ASCII renaming must produce
runnable output -- class members rename consistently at all accesses,
and PEP 695 type-parameter declarations rename in step with uses."""
import sys
import pytest
import importlib.util
import os

spec = importlib.util.spec_from_file_location(
    "aio", os.path.join(os.path.dirname(__file__), "..", "ai-obfuscator.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_class_member_access_renamed_consistently():
    # the audit reproduction: proof-less receiver access must rename with
    # the member or the output raises AttributeError.
    src = "class C:\n    渋 = 1\ndef f(c: C):\n    return c.渋\nprint(f(C()))\n"
    out = mod.deobfuscate_offline_ascii(src)
    assert "渋" not in out  # no dangling original member anywhere
    ns = {}
    exec(out, ns)  # must not raise AttributeError


@pytest.mark.skipif(sys.version_info < (3, 12), reason="pep695 syntax requires python 3.12+")
def test_pep695_typevar_declaration_renamed():
    src = "def f[渋](x: 渋) -> 渋:\n    return x\nprint(f(1))\n"
    out = mod.deobfuscate_offline_ascii(src)
    assert "[渋]" not in out  # declaration renamed
    assert "渋" not in out
    ns = {}
    exec(out, ns)  # must not raise NameError for the type param


@pytest.mark.skipif(sys.version_info < (3, 12), reason="pep695 syntax requires python 3.12+")
def test_pep695_class_typevar_renamed():
    src = "class Box[渋]:\n    def get(self, x: 渋) -> 渋:\n        return x\nprint(Box().get(3))\n"
    out = mod.deobfuscate_offline_ascii(src)
    assert "渋" not in out
    ns = {}
    exec(out, ns)


def test_ascii_names_untouched():
    # feature preservation: plain ascii code passes through unchanged.
    src = "def compute(x):\n    return x + 1\nprint(compute(1))\n"
    out = mod.deobfuscate_offline_ascii(src)
    ns = {}
    exec(out, ns)
    assert "compute" in out
