"""F5 regression: shipped native blobs must not carry .symtab internals
(2026-12 assurance). visibility=hidden only prunes .dynsym; the internal
symbol table (WBC_/FHE_/ORAM_/CompileToMarshal taxonomy) shipped in every
blob until measured. Both producers now pass -s at link time."""

import os, subprocess, tempfile


def test_gcc_s_leaves_dynsym_exports_strips_symtab():
    """Behavioral pin on the mechanism itself: a shared object linked with
    -s keeps its dynamic exports (what dlopen needs) but has no .symtab."""
    with tempfile.TemporaryDirectory() as td:
        c = os.path.join(td, "t.c")
        open(c, "w").write(
            "int nx_internal_helper(void) { return 1; }\n"
            "__attribute__((visibility(\"default\")))\n"
            "int nx_apply_protections(void) { return nx_internal_helper(); }\n")
        so = os.path.join(td, "t.so")
        r = subprocess.run(
            ["gcc", "-shared", "-O2", "-flto", "-s", "-fvisibility=hidden",
             "-fPIC", "-o", so, c], capture_output=True, text=True)
        if r.returncode != 0:
            import pytest
            pytest.skip("gcc unavailable or rejects flag set: " + r.stderr[:200])
        nm = subprocess.run(["nm", so], capture_output=True, text=True)
        # stripped: nm reports no symbols at all
        assert "no symbols" in nm.stderr or nm.stdout.strip() == ""
        # but dynamic exports survive
        dyn = subprocess.run(["nm", "-D", so], capture_output=True, text=True)
        assert "nx_apply_protections" in dyn.stdout
        assert "nx_internal_helper" not in dyn.stdout


def test_both_producers_pass_strip_flag():
    src = open("obfuscator/core/pipeline.py", encoding="utf-8").read()
    # setuptools producer
    assert "extra_link_args=['-flto', '-s']" in src
    # direct-gcc producer, primary AND retry invocations. The strip pin
    # keys on the argv constructions, not on adjacency with -flto: -flto
    # was deliberately dropped from the payload-scale link on 2026-12-04
    # (link timeout, see the in-tree comment), so the "-flto", "-s"
    # adjacency this pin originally matched no longer exists. The
    # invariant is that BOTH argv carry "-s".
    for argv in ("_gcc_argv", "_gcc_retry"):
        start = src.index(argv + " = [")
        end = src.index("]", start)
        assert '"-s",' in src[start:end],             argv + " must pass -s at link time"


def test_visibility_comment_no_longer_misdescribes():
    """The original defect was a claim that visibility=hidden removes the
    internal symbol table. The strip comment must exist so the next reader
    is not misled."""
    src = open("obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "visibility=hidden only" in src or "only affects .dynsym" in src
