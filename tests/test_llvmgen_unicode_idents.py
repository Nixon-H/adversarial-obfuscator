"""llvmgen must emit LLVM-legal identifiers for unicode-encoded input.

Regression for the 2026-12-09 native-build failure: the unicode identifier
encoder can feed non-ASCII names into the native pipeline, and llvmgen
emitted them verbatim -- ``@__nx_funcobj__nixon_<unicode>_unrolled`` --
which llc rejects with "expected '=' in global variable". The lowering
now sanitizes every @/% identifier once, before parsing, so definitions
and references rewrite identically.
"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from llvmgen.lower import _mangle_ident_token, _sanitize_ir_idents, lower_ir_to_llvm


def test_ascii_tokens_pass_through_unchanged():
    assert _mangle_ident_token("plain_name") == "plain_name"
    assert _mangle_ident_token("44") == "44"
    assert _mangle_ident_token("__nx_funcobj_abc") == "__nx_funcobj_abc"
    assert _mangle_ident_token(".str.3") == ".str.3"


def test_unicode_token_mangles_to_ascii():
    mangled = _mangle_ident_token("_nixon_э嗖_unrolled")
    assert mangled != "_nixon_э嗖_unrolled"
    assert all(ord(c) < 128 for c in mangled)
    assert "_x" in mangled


def test_mangling_is_deterministic():
    token = "_nixon_эӸΓϳЋѪӸ嗖Ϝう_unrolled"
    assert _mangle_ident_token(token) == _mangle_ident_token(token)


def test_string_literal_contents_never_mangled():
    line = '  call i32 @print (i32 @str)"э@inside %also_inside"'
    out = _sanitize_ir_idents(line)
    assert '"э@inside %also_inside"' in out


def test_comment_contents_never_mangled():
    line = '  ret i32 %1 ; comment with э and @unicode_э'
    out = _sanitize_ir_idents(line)
    assert "; comment with э and @unicode_э" in out


def test_definitions_and_references_rewrite_identically():
    ir = (
        "module @test\n"
        "  global i32 @__nx_unicode_э = 0\n"
        "  func @main() -> i32 {\n"
        "  entry:\n"
        "    store i32 3, i32* @__nx_unicode_э\n"
        "    %1 = load i32, i32* @__nx_unicode_э\n"
        "    ret i32 %1\n"
        "  }\n"
    )
    llvm = lower_ir_to_llvm(ir)
    mangled = "@" + _mangle_ident_token("__nx_unicode_э")
    # Every occurrence uses the same mangled spelling: no stale unicode
    # reference can dangle against a mangled definition.
    assert "э" not in llvm
    assert llvm.count(mangled) >= 3


def test_lowered_unicode_ir_assembles_with_llc():
    ir = (
        "module @test\n"
        "  global i32 @__nx_funcobj__nixon_эӸΓϳЋѪӸ嗖Ϝう_unrolled = 0\n"
        "  func @main() -> i32 {\n"
        "  entry:\n"
        "    store i32 3, i32* @__nx_funcobj__nixon_эӸΓϳЋѪӸ嗖Ϝう_unrolled\n"
        "    %1 = load i32, i32* @__nx_funcobj__nixon_эӸΓϳЋѪӸ嗖Ϝう_unrolled\n"
        "    ret i32 %1\n"
        "  }\n"
    )
    llvm = lower_ir_to_llvm(ir)
    with tempfile.NamedTemporaryFile("w", suffix=".ll", delete=False) as fh:
        fh.write(llvm)
        path = fh.name
    try:
        result = subprocess.run(
            ["llc", path, "-o", path + ".s"],
            capture_output=True, text=True, timeout=120,
        )
        assert result.returncode == 0, result.stderr
    finally:
        os.unlink(path)
        if os.path.exists(path + ".s"):
            os.unlink(path + ".s")
