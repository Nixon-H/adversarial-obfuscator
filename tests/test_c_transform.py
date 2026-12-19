"""C transformation layer: each transform must be correct, safe, polymorphic.

The transforms run on Cython-generated C.  A wrong transform here means the
native build produces a binary that crashes or misbehaves, so every test
checks both correctness (the transformed code is still valid C with the same
semantics) and the security property.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.c_transform import (  # noqa: E402
    encrypt_strings, transform_c, insert_opaque_predicates,
    _unescape_c, _c_escape,
)

# A minimal Cython-generated C file (the patterns this layer targets).
CYX_C = r'''
#include "Python.h"
typedef int __pyx_t_3;
static char __pyx_k_hello[] = "hello_world_secret_function";
static char __pyx_k_route[] = "/api/v2/decrypt";
static char __pyx_k_empty[] = "";
static char __pyx_k_msg[] = "Authorization: Bearer ";
static char __pyx_k_build[] = "b1a2c3d4e5";

static int __pyx_f_1f(__pyx_t_3 _x) {
  int locals_1 = 0;
  int __pyx_t_3 = (int)_x;
  if (__pyx_t_3) {
    locals_1 = 1;
  }
  return locals_1;
}

static void __Pyx_InitStrings(void) {
  /* ... */
}
'''

SEED = b"test-seed-1234"


# Self-contained Cython-shaped executable fixture.  It keeps the exact
# `__pyx_k_*` and `__Pyx_InitStrings` shapes the transform looks for, but does
# not require Python.h or a Python extension runtime, so the transformed output
# can be linked and executed directly.
EXEC_C = r'''
#include <stdio.h>
#include <string.h>
static char __pyx_k_msg[] = "hello_world_secret_function";
static char __pyx_k_route[] = "/api/v2/decrypt";

static int __pyx_f_1f(int x) {
  int result = 0;
  int limit = 40;
  if (x > 0) {
    result = limit + 7;
  } else {
    result = 2;
  }
  return result;
}

static void __Pyx_InitStrings(void) {
}

int main(void) {
  __Pyx_InitStrings();
  if (strcmp(__pyx_k_msg, "hello_world_secret_function") != 0) {
    return 11;
  }
  if (strcmp(__pyx_k_route, "/api/v2/decrypt") != 0) {
    return 12;
  }
  if (__pyx_f_1f(1) != 47) {
    return 13;
  }
  if (__pyx_f_1f(0) != 2) {
    return 14;
  }
  puts("exec-ok");
  return 0;
}
'''


def _compile_and_run_executable_c(source, tmp_path, stem, optimize):
    """Compile a self-contained C program and return its completed run."""
    import subprocess
    c_path = tmp_path / (stem + ".c")
    exe_path = tmp_path / stem
    c_path.write_text(source, encoding="utf-8")
    compile_proc = subprocess.run(
        ["gcc", optimize, "-std=c99", str(c_path), "-o", str(exe_path)],
        capture_output=True, text=True, timeout=60)
    assert compile_proc.returncode == 0, (
        "executable C probe failed to compile at %s:\n%s\n---\n%s"
        % (optimize, compile_proc.stderr[-1200:], source[:1200]))
    return subprocess.run(
        [str(exe_path)], capture_output=True, text=True, timeout=10)


def test_unescape_c_round_trips_octal_and_hex():
    for data in (b"hello\x00\x01\xff", b'quote " and backslash \\'):
        literal = _c_escape(data)
        # The unescaper receives the body BETWEEN the quotes.
        assert _unescape_c(literal[1:-1]) == data


def test_c_escape_cannot_emit_a_trigraph(tmp_path):
    """Random sealed wire bytes can contain ``??/`` etc.; under -std=c99 gcc
    substitutes trigraphs before string parsing, so the compiled literal no
    longer matched the sealed wire and the AEAD tag check failed at module
    init ("string KEK unavailable" on a flaky 3.14 lane, 2026-12-12)."""
    data = bytes(range(256)) + b"??/ ??( ??' ??= ??) ??! ??< ??> ??- ???"
    literal = _c_escape(data)
    assert "??" not in literal, "a trigraph lead pair survived _c_escape"
    assert _unescape_c(literal[1:-1]) == data
    expect = "{" + ",".join(str(b) for b in data) + "}"
    source = (
        "#include <string.h>\n"
        "static const unsigned char expect[] = %s;\n"
        "static const char wire[] = %s;\n"
        "int main(void){return (sizeof(wire)-1==sizeof(expect)"
        " && memcmp(wire,expect,sizeof(expect))==0) ? 0 : 1;}\n"
    ) % (expect, literal)
    proc = _compile_and_run_executable_c(
        source, tmp_path, "nx_trigraph", "-O0")
    assert proc.returncode == 0, (
        "compiled literal diverged from emitted bytes under -std=c99")


def test_string_encryption_hides_all_literals():
    """After encryption, no plaintext string literal survives."""
    new, count = encrypt_strings(CYX_C, SEED, __import__("random").Random(42))
    assert count >= 4, "expected at least 4 strings encrypted, got %d" % count
    for plaintext in ("hello_world_secret_function", "/api/v2/decrypt",
                      "Authorization: Bearer ", "b1a2c3d4e5"):
        assert plaintext not in new, (
            "plaintext %r survived encryption" % plaintext)


def test_string_encryption_preserves_array_names():
    new, _ = encrypt_strings(CYX_C, SEED, __import__("random").Random(42))
    for name in ("__pyx_k_hello", "__pyx_k_route", "__pyx_k_empty",
                 "__pyx_k_msg", "__pyx_k_build"):
        assert ("static char %s[]" % name) in new, (
            "array definition for %s missing after encryption" % name)


def test_string_encryption_adds_decrypt_function():
    new, _ = encrypt_strings(CYX_C, SEED, __import__("random").Random(42))
    assert "__nx_decrypt_strings" in new
    assert "__nx_decrypt_strings();" in new, "decrypt call not emitted"
    # The call must be INSIDE __Pyx_InitStrings' body (at file scope it
    # would be parsed as a declaration, not a call).
    call_pos = new.find("__nx_decrypt_strings();")
    init_pos = new.find("__Pyx_InitStrings")
    assert call_pos > init_pos, (
        "the decrypt call is at file scope, where gcc parses it as a "
        "declaration instead of a call")


def test_string_encryption_is_polymorphic():
    """Different seeds produce different ciphertexts for the same input."""
    a, _ = encrypt_strings(CYX_C, b"seed-one", __import__("random").Random(1))
    b, _ = encrypt_strings(CYX_C, b"seed-two", __import__("random").Random(2))
    assert a != b, "different seeds produced the same encrypted output"


def test_empty_string_is_skipped():
    """The empty string has nothing to encrypt; it must not be corrupted."""
    new, _ = encrypt_strings(CYX_C, SEED, __import__("random").Random(42))
    # The array definition is still present.
    assert "static char __pyx_k_empty[]" in new


def test_non_cython_source_is_skipped():
    """A file without __pyx_k_* definitions is returned unchanged."""
    plain = 'int main() { return 0; }\n'
    new, count = encrypt_strings(plain, SEED, __import__("random").Random(42))
    assert count == 0
    assert new == plain


def test_full_transform_produces_valid_c(tmp_path):
    """The transformed source must be valid C (syntax-only check)."""
    result = transform_c(CYX_C, SEED)
    assert result.strings_encrypted > 0
    # Use the real Python include path so gcc can resolve Python.h.
    import sysconfig
    py_inc = sysconfig.get_paths().get("include", "")
    out = tmp_path / "test.c"
    out.write_text(result.source, encoding="utf-8")
    import subprocess
    proc = subprocess.run(
        ["gcc", "-fsyntax-only", "-std=c99", "-I", py_inc, str(out)],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, (
        "transformed C does not pass syntax check:\n%s\n---\n%s"
        % (proc.stderr[:800], result.source[:600]))


def test_full_transformed_c_executes_with_preserved_runtime_semantics(tmp_path):
    """Compile and run transformed C, not merely `gcc -fsyntax-only` it.

    The probes hard-code independently derived behaviour: encrypted string
    tables must decrypt before `strcmp`, the positive/negative branch results
    must remain 47/2, injected opaque predicates must not skip real code, and
    MBA-rewritten initializers must still produce their original values.  A
    negative control deletes the emitted decrypt call and must fail at runtime,
    proving the positive executions are discriminating rather than vacuous.
    """
    baseline = _compile_and_run_executable_c(
        EXEC_C, tmp_path, "baseline-c", "-O2")
    assert baseline.returncode == 0
    assert baseline.stdout == "exec-ok\n"

    transformed_sources = []
    for seed, opt in ((b"exec-seed-a", "-O0"), (b"exec-seed-b", "-O3")):
        forced, opaque_count = insert_opaque_predicates(
            EXEC_C, seed + b"opaque", __import__("random").Random(7), rate=1.0)
        assert opaque_count >= 2
        result = transform_c(forced, seed, do_opaque_predicates=False)
        assert result.strings_encrypted == 2
        assert result.mba_substituted > 0
        assert "static volatile unsigned int __nx_opa" in result.source
        proc = _compile_and_run_executable_c(
            result.source, tmp_path,
            "transformed-" + seed.decode() + opt.replace("-", ""), opt)
        assert proc.returncode == 0, (
            "transformed executable diverged at %s: rc=%d stdout=%r stderr=%r"
            % (opt, proc.returncode, proc.stdout, proc.stderr[-400:]))
        assert proc.stdout == baseline.stdout
        transformed_sources.append(result.source)

    corrupted = transformed_sources[0].replace(
        "    __nx_decrypt_strings();\n", "", 1)
    assert corrupted != transformed_sources[0]
    bad = _compile_and_run_executable_c(
        corrupted, tmp_path, "transformed-no-decrypt", "-O2")
    assert bad.returncode != 0, (
        "removing runtime string decryption did not change execution; the "
        "positive probe is not measuring decrypted string-table contents")


def test_transform_is_polymorphic():
    """Same input, different seed -> different output."""
    a = transform_c(CYX_C, b"seed-a")
    b = transform_c(CYX_C, b"seed-b")
    assert a.source != b.source
    # LA-1470: the old second clause was tautological because both outputs
    # encrypt the same strings.  These seeds are pinned because they select a
    # measurably different transform set; output bytes must differ as well.
    assert set(a.transforms_applied) != set(b.transforms_applied)
    assert a.source != b.source


def test_transform_correctness_all_transforms():
    """All transforms together must not break the C structure."""
    result = transform_c(CYX_C, b"all-on")
    assert result.strings_encrypted > 0
    assert result.junk_injected > 0
    # The transformed source must still contain the function definition.
    assert "__pyx_f_1f" in result.source or "static int" in result.source


def test_transform_valid_c_across_seeded_fuzz(tmp_path):
    """Regression for the 2026-11-28 malformed-C class: the dead-block pass
    spliced blocks into Cython's metadata header comment because the line
    scan had no comment/string/initialiser awareness -- 34/60 seeds failed
    on real payload output.  This fuzz uses the same comment-heavy shapes:
    a header comment with bracey JSON-ish lines, bracey string literals,
    and a multi-line initialiser.  Every seed must yield valid C."""
    import subprocess, sysconfig
    bracey = (
        "/* BEGIN: metadata\n"
        "{\n"
        "    \"pkg\": {\n"
        "        \"src\": [\"x.py\"]\n"
        "    },\n"
        "}\n"
        "END: metadata */\n"
        "static const char *msg = \"brace } inside string {\";\n"
        "static int arr[3] = {\n"
        "    1,\n"
        "    2,\n"
        "    3,\n"
        "};\n"
    )
    src = bracey + CYX_C
    py_inc = sysconfig.get_paths().get("include", "")
    bad = []
    for i in range(12):
        seed = ("regression-%d" % i).encode()
        result = transform_c(src, seed)
        out = tmp_path / ("fuzz%d.c" % i)
        out.write_text(result.source, encoding="utf-8")
        proc = subprocess.run(
            ["gcc", "-fsyntax-only", "-std=c99", "-I", py_inc, str(out)],
            capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            bad.append((i, proc.stderr[:200]))
    assert not bad, "malformed C on seeds: %s" % bad


def test_scan_c_structure_ignores_comment_braces():
    """The metadata comment must yield no injectable positions even though
    it is full of lines ending in `{`."""
    from scripts.c_transform import scan_c_structure
    comment = (
        "/* BEGIN\n"
        "{\n"
        "    \"distutils\": {\n"
        "}\n"
        "END */\n"
    )
    recs = scan_c_structure(comment)
    assert not any(r["injectable"] for r in recs)


def test_scan_c_structure_ignores_string_braces():
    """A `}` inside a string literal must not desync depth."""
    from scripts.c_transform import scan_c_structure
    src = (
        "static int f(void) {\n"
        "    const char *s = \"}\";\n"
        "    if (1) {\n"
        "        return 1;\n"
        "    }\n"
        "    return 0;\n"
        "}\n"
    )
    recs = scan_c_structure(src)
    # line 2 (`if (1) {`) must be seen at depth 2, injectable -- if the
    # string's `}` desynced depth it would read depth 1 or negative.
    assert recs[2]["injectable"] is True
    assert recs[2]["depth"] == 2


def test_syntax_probe_defines_ms_win64_on_win32_x64(monkeypatch, tmp_path):
    """mingw gcc cannot derive MS_WIN64 itself (measured 2026-11-29).

    CPython's Windows pyconfig.h activates MS_WIN64 -- and SIZEOF_VOID_P 8
    with it -- only inside the _MSC_VER block, and MinGW gcc never defines
    _MSC_VER.  Without the probe-side -DMS_WIN64, Cython's compile-time
    sizeof assertion divides by zero for EVERY x64 translation unit, so
    the gate rejected even untransformed Cython output on windows-latest.
    """
    import scripts.c_transform as ct

    seen = {}

    def _run(cmd, **kw):
        seen["cmd"] = list(cmd)

        class _P:
            returncode = 0
            stdout = b""
            stderr = b""
        return _P()

    monkeypatch.setattr(ct, "_gcc_target_64bit", lambda _gcc: True)
    import shutil, subprocess
    monkeypatch.setattr(shutil, "which", lambda _n: "/usr/bin/gcc")
    monkeypatch.setattr(subprocess, "run", _run)
    # sys is imported locally inside _syntax_ok; it is the same module
    # object, so patching platform here is what the probe sees.
    import sys as real_sys
    monkeypatch.setattr(real_sys, "platform", "win32")

    probe = tmp_path / "x.c"
    probe.write_text("int x;\n")
    assert ct._syntax_ok(str(probe)) is True
    assert "-DMS_WIN64" in seen["cmd"], (
        "the win32/x64 probe must define MS_WIN64: %s" % seen["cmd"])


def test_syntax_probe_omits_ms_win64_off_windows(monkeypatch, tmp_path):
    """The define is a Windows-header correction only; Linux/gcc must
    probe the translation unit exactly as before."""
    import scripts.c_transform as ct

    seen = {}

    def _run(cmd, **kw):
        seen["cmd"] = list(cmd)

        class _P:
            returncode = 0
            stdout = b""
            stderr = b""
        return _P()

    import shutil, subprocess
    monkeypatch.setattr(shutil, "which", lambda _n: "/usr/bin/gcc")
    monkeypatch.setattr(subprocess, "run", _run)
    import sys as real_sys
    monkeypatch.setattr(real_sys, "platform", "linux")

    probe = tmp_path / "x.c"
    probe.write_text("int x;\n")
    assert ct._syntax_ok(str(probe)) is True
    assert "-DMS_WIN64" not in seen["cmd"]


def test_syntax_probe_captures_gcc_stderr_on_failure(monkeypatch, tmp_path):
    """A rejection without the compiler's own words is undiagnosable:
    validator/environment mismatches read exactly like transform bugs
    (the Windows farm failure class)."""
    import scripts.c_transform as ct

    def _run(cmd, **kw):
        class _P:
            returncode = 1
            stdout = b""
            stderr = b"x.c:1:5: error: some specific gcc complaint\n"
        return _P()

    import shutil, subprocess
    monkeypatch.setattr(shutil, "which", lambda _n: "/usr/bin/gcc")
    monkeypatch.setattr(subprocess, "run", _run)

    probe = tmp_path / "x.c"
    probe.write_text("int x;\n")
    capture = []
    assert ct._syntax_ok(str(probe), stderr_capture=capture) is False
    assert capture and "some specific gcc complaint" in capture[0]
