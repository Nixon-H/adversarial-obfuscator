"""nixon_core.so must ship stripped of static symbols.

Audit finding 2026-12-10: the extracted core carried the complete C++
symbol map -- FHE_new, CompileToMarshal, and the whitebox-crypto
internals (nixon_wb::WB_AES_SBOX as a named, locatable symbol) --
handing a reverse engineer the table locations the whitebox
construction exists to hide.  Stripping must remove .symtab while
preserving .dynsym, since ctypes/dlopen resolve through the dynamic
table alone.
"""
import ctypes
import subprocess

import pytest

from obfuscator.core.c_core_build import build_c_core


@pytest.fixture(scope="module")
def core_path(tmp_path_factory):
    out = tmp_path_factory.mktemp("corebuild")
    path = build_c_core(str(out))
    if not path:
        pytest.skip("no compiler available for the C core")
    return path


def test_static_symbol_table_absent(core_path):
    out = subprocess.run(["nm", core_path], capture_output=True, text=True)
    static_syms = [l for l in out.stdout.splitlines() if l.strip()]
    assert static_syms == [], (
        "core ships %d static symbols; first: %s" % (len(static_syms), static_syms[:1]))


def test_dynamic_exports_survive(core_path):
    out = subprocess.run(["nm", "-D", "--defined-only", core_path],
                         capture_output=True, text=True)
    exports = [l for l in out.stdout.splitlines() if " T " in l]
    assert len(exports) >= 10, "stripping removed dynamic exports"


def test_whitebox_internals_not_named(core_path):
    out = subprocess.run(["nm", "-D", core_path], capture_output=True, text=True).stdout
    assert "WB_AES" not in out and "nixon_wb" not in out


def test_stripped_core_still_loads(core_path):
    ctypes.CDLL(core_path)
